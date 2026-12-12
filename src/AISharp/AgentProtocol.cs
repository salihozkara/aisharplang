using System.Text.Json;

namespace AISharp;

// Named actions for a single inspection or edit. Keep the individual AST handles in the tool.
sealed class AgentProtocol(Func<JsonElement, object> execute)
{
    const string Guide = """
        Choose one JSON action per turn.
        - Trace a call: method_effects(method), then copy witnesses["unknown"] into done.witness for an unknown external call.
        - Protect a module: method_effects(method), then allow_effects with its effects array.
        - Edit an argument: find_argument(effect,parameter), then apply(group,current_value,new_value) to change only the specified old value.
        Finish edits with done.
        """;
    const string MethodGuide = """
        Choose one JSON action per turn.
        - Change an argument under a starting method: slice_argument(method,effect,parameter) inspects the matches. Then apply(group,current_value,new_value) and done.
        - Given only a method name: method_effects(method) discovers labels. Continue with slice_argument for edits or done.witness for a call path.
        Use exact names. Shared values are blocked.
        """;

    string? group;
    readonly Dictionary<string, string[]> selections = new(StringComparer.Ordinal);
    long sequence;
    string[]? effects;
    string? inspectedMethod;
    string[][] paths = [];
    bool edited;

    static readonly object TextField = new { type = "string" };
    static readonly object ListField = new { type = "array", items = TextField };

    static object Operation(string op, params (string Name, object Type)[] args)
    {
        var properties = new Dictionary<string, object> { ["op"] = new { @const = op } };
        foreach (var (name, type) in args) properties.Add(name, type);
        return new { type = "object", properties, required = properties.Keys, additionalProperties = false };
    }

    static object SliceOperation(object method, object label) =>
        Operation("slice_argument", ("method", method), ("effect", label), ("parameter", TextField));

    object Schema(bool local)
    {
        var options = new List<object>();
        if (group != null)
            options.Add(Operation("apply", ("group", new { @const = group }),
                ("current_value", new { type = "string", @enum = selections.Keys }), ("new_value", TextField)));
        else if (effects != null)
        {
            string[] resources = effects.Where(EffectTools.IsResource).ToArray();
            if (local && resources.Length > 0)
                options.Add(SliceOperation(new { @const = inspectedMethod }, new { type = "string", @enum = resources }));
            if (!local && !effects.Contains("unknown")) options.Add(Operation("allow_effects", ("effects", ListField)));
            if (paths.Length > 0)
            {
                var methods = paths.SelectMany(p => p).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal);
                options.Add(Operation("done", ("witness", new { type = "array", minItems = 1,
                    items = new { type = "string", @enum = methods } })));
            }
        }
        if (options.Count > 0) options.Add(Operation("back"));
        else if (edited) options.Add(Operation("done"));
        else if (local)
        {
            var catalog = JsonSerializer.SerializeToElement(Call("catalog"));
            var labels = ReadList(catalog, "effects");
            var resources = labels.Where(EffectTools.IsResource).ToArray();
            if (resources.Length > 0 || labels.Length == EffectTools.CatalogLimit)
            {
                object label = labels.Length == EffectTools.CatalogLimit
                    ? new { type = "string", pattern = "^" + EffectTools.ResourcePattern + "$" }
                    : new { type = "string", @enum = resources };
                options.Add(SliceOperation(TextField, label));
            }
            options.Add(Operation("method_effects", ("method", TextField)));
            options.Add(Operation("catalog"));
            return new { guide = MethodGuide + "\n" + catalog.GetRawText(), schema = new { oneOf = options } };
        }
        else
        {
            var catalog = JsonSerializer.SerializeToElement(Call("catalog"));
            var names = ReadList(catalog, "methods");
            var labels = ReadList(catalog, "effects").Where(label => label is not ("pure" or "unknown")).ToArray();
            bool truncated = catalog.GetProperty("truncated").GetBoolean();
            if (truncated || names.Length > 0)
                options.Add(Operation("method_effects", ("method", truncated ? TextField : new { type = "string", @enum = names })));
            if (truncated || labels.Length > 0)
            {
                object label = truncated ? new { type = "string", pattern = "^" + EffectTools.ResourcePattern + "$" }
                    : new { type = "string", @enum = labels };
                options.Add(Operation("find_argument", ("effect", label), ("parameter", TextField)));
            }
            options.Add(Operation("catalog"));
            return new { guide = Guide + "\n" + catalog.GetRawText(), schema = new { oneOf = options },
                scopes = new[] { "module", "method" } };
        }
        return new { guide = local ? MethodGuide : Guide, schema = new { oneOf = options } };
    }

    object Call(params object[] args) => execute(JsonSerializer.SerializeToElement(args));

    void ClearSelection()
    {
        group = null;
        selections.Clear();
        effects = null;
        inspectedMethod = null;
        paths = [];
    }

    public object Dispatch(JsonElement request)
    {
        if (request.ValueKind == JsonValueKind.Object) return Execute(request);
        // Array commands can refresh the underlying file and invalidate a named selection.
        ClearSelection();
        edited = false;
        return execute(request);
    }

    object Select(string effect, string parameter, string? method = null)
    {
        if (!EffectTools.IsResource(effect))
            throw new ArgumentException("expected a full effect label including :Resource");
        var found = JsonSerializer.SerializeToElement(method == null
            ? Call("find_argument", effect, parameter)
            : Call("slice_argument", method, effect, parameter));
        if (found.TryGetProperty("error", out _)) return found;
        var matches = found.GetProperty("matches");
        var uncertain = found.GetProperty("uncertain");
        int count = matches.GetArrayLength();
        if (count == 0 && method == null)
            return new { count, uncertain, hint = "For a call path or permissions use method_effects. For edits check the parameter." };

        var values = new List<object>();
        foreach (var set in matches.EnumerateArray().GroupBy(m => ReadText(m, "value"), StringComparer.Ordinal))
        {
            var ids = set.Select(m => ReadText(m, "id")).ToArray();
            selections.Add(set.Key, ids);
            var sites = set.Take(8).Select(m => method == null
                ? new[] { ReadText(m, "caller"), ReadText(m, "callee") } : ReadList(m, "path"));
            values.Add(new { value = set.Key, count = ids.Length, sites });
        }
        if (count > 0) group = $"g{++sequence}";
        if (method != null) return new { group, values, shared = found.GetProperty("shared"), uncertain };
        return new { group, values, uncertain };
    }

    static string ReadText(JsonElement command, string name)
    {
        if (!command.TryGetProperty(name, out var field) || field.ValueKind != JsonValueKind.String)
            throw new ArgumentException($"expected a string for '{name}'");
        return field.GetString()!;
    }

    static void CheckFields(JsonElement command, params string[] fields)
    {
        // A misspelled filter must never silently expand the scope of a write.
        var allowed = new HashSet<string>(fields, StringComparer.Ordinal) { "op" };
        foreach (var property in command.EnumerateObject())
            if (!allowed.Remove(property.Name))
                throw new ArgumentException($"unexpected or duplicate field '{property.Name}'");
    }

    static string[] ReadList(JsonElement command, string name)
    {
        if (!command.TryGetProperty(name, out var field) || field.ValueKind != JsonValueKind.Array ||
            field.EnumerateArray().Any(e => e.ValueKind != JsonValueKind.String))
            throw new ArgumentException($"expected a string array for '{name}'");
        return field.EnumerateArray().Select(e => e.GetString()!).ToArray();
    }

    object Execute(JsonElement command)
    {
        var op = ReadText(command, "op");
        switch (op)
        {
            case "schema":
                CheckFields(command, "scope");
                if (!command.TryGetProperty("scope", out _)) return Schema(false);
                return ReadText(command, "scope") switch
                {
                    "module" => Schema(false),
                    "method" => Schema(true),
                    _ => throw new ArgumentException("expected scope module or method")
                };
            case "back":
                CheckFields(command);
                ClearSelection();
                edited = false;
                return new { ready = true };
            case "catalog":
                CheckFields(command);
                ClearSelection();
                edited = false;
                return Call("catalog");
            case "find_argument":
                ClearSelection();
                edited = false;
                CheckFields(command, "effect", "parameter");
                return Select(ReadText(command, "effect"), ReadText(command, "parameter"));
            case "slice_argument":
                ClearSelection();
                edited = false;
                CheckFields(command, "method", "effect", "parameter");
                return Select(ReadText(command, "effect"), ReadText(command, "parameter"), ReadText(command, "method"));
            case "method_effects":
                ClearSelection();
                edited = false;
                CheckFields(command, "method");
                var info = JsonSerializer.SerializeToElement(Call("method_effects", ReadText(command, "method")));
                inspectedMethod = ReadText(info, "method");
                effects = ReadList(info, "effects");
                var witnesses = info.GetProperty("witnesses");
                paths = effects.Select(label => ReadList(witnesses, label)).ToArray();
                return new { effects, witnesses };
            case "apply":
                CheckFields(command, "group", "current_value", "new_value");
                if (group == null || ReadText(command, "group") != group)
                    throw new ArgumentException("stale group; select again");
                if (!selections.TryGetValue(ReadText(command, "current_value"), out var ids))
                    throw new ArgumentException("choose one exact current_value from this group");
                var result = Call("set", ids, ReadText(command, "new_value"));
                ClearSelection();
                edited = true;
                return result;
            case "allow_effects" when effects != null:
                CheckFields(command, "effects");
                var labels = ReadList(command, "effects");
                if (effects.Contains("unknown") || labels.Except(effects).Any())
                    throw new ArgumentException("only verified effects of the inspected method can be allowed");
                var policy = Call("allow_effects", (object)labels);
                ClearSelection();
                edited = true;
                return policy;
            case "done" when paths.Length > 0:
                CheckFields(command, "witness");
                var path = ReadList(command, "witness");
                if (!paths.Any(p => p.SequenceEqual(path)))
                    throw new ArgumentException("copy one complete array of method names from witnesses");
                return new { path };
            case "done" when edited:
                CheckFields(command);
                return new { done = true };
            default: throw new ArgumentException("action unavailable; check schema");
        }
    }
}
