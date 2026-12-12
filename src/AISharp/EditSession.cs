using System.Text.Json;

namespace AISharp;

// A session binds handles to one file, one revision and exact typed argument nodes.
sealed class EditSession(string path)
{
    readonly Dictionary<string, (string Function, string Pointer)> targets = new(StringComparer.Ordinal);
    readonly Dictionary<(string Function, string Pointer), string> handles = [];
    (byte[] Bytes, SourceFile Source)? snapshot;
    string? revision;
    long sequence;

    public void Run(TextReader input, TextWriter output)
    {
        var agent = new AgentProtocol(Execute);
        while (input.ReadLine() is { } line)
        {
            object result;
            try
            {
                using var doc = JsonDocument.Parse(line);
                result = agent.Dispatch(doc.RootElement);
            }
            catch (Exception ex) when (ex is LanguageError or JsonException or IOException or UnauthorizedAccessException or ArgumentException)
            {
                result = new { error = ex.Message };
            }
            output.WriteLine(JsonSerializer.Serialize(result));
            output.Flush();
        }
    }

    object Execute(JsonElement request)
    {
        if (request.ValueKind != JsonValueKind.Array || request.GetArrayLength() < 1)
            throw new LanguageError("expected a JSON command");
        int size = request.GetArrayLength();
        return Text(request[0]) switch
        {
            "tools" when size == 1 => Tools(),
            "catalog" when size == 1 => Catalog(),
            "method_effects" when size == 2 => MethodEffects(Text(request[1])),
            "allow_effects" when size == 2 => AllowEffects(request[1]),
            "slice_argument" when size == 4 => Find(Text(request[2]), Text(request[3]), false, root: Text(request[1])),
            "find_argument" when size is 3 or 4 => EffectTools.IsLabel(Text(request[1]))
                ? Find(Text(request[1]), Text(request[2]), false, size == 4 ? Text(request[3]) : null)
                : EffectTools.InvalidArgumentSearch(Text(request[1]), Catalog()),
            "find" when size == 3 => Find(Text(request[1]), Text(request[2]), false),
            "find" when size == 4 && Text(request[3]) == "transitive" => Find(Text(request[1]), Text(request[2]), true),
            "set" when size == 3 => Set(request[1], Text(request[2])),
            _ => throw new LanguageError("commands: catalog, method_effects METHOD, allow_effects LABELS, slice_argument METHOD EFFECT PARAM, find_argument EFFECT PARAM, find EFFECT PARAM [transitive], set HANDLE(S) EXPR")
        };
    }

    static string Text(JsonElement e) => e.ValueKind == JsonValueKind.String ? e.GetString()!
        : throw new LanguageError("expected a string");

    SourceFile Read()
    {
        var bytes = File.ReadAllBytes(path);
        if (snapshot is { } prior && prior.Bytes.AsSpan().SequenceEqual(bytes)) return prior.Source;
        var file = new SourceFile(bytes);
        snapshot = (bytes, file);
        if (file.Revision != revision) ResetHandles(file.Revision);
        return file;
    }

    object Tools()
    {
        Read();
        var operations = new List<string> { "catalog", "method_effects", "allow_effects", "find_argument", "slice_argument" };
        if (targets.Count != 0) operations.Add("set");
        return new { operations };
    }

    object Catalog()
    {
        var c = Read().Compiler;
        return EffectTools.Catalog(c.Module.Functions.Keys, c.Effects.Values.SelectMany(e => e.Keys));
    }

    object MethodEffects(string name)
    {
        var c = Read().Compiler;
        if (!c.Effects.TryGetValue(name, out var paths)) throw new LanguageError($"unknown method '{name}'; use catalog");
        return EffectTools.Describe(name, paths);
    }

    object AllowEffects(JsonElement input)
    {
        if (input.ValueKind != JsonValueKind.Array) throw new LanguageError("expected an array of effect labels from method_effects");
        var labels = EffectTools.PolicyLabels(input.EnumerateArray().Select(Text));
        var expected = revision ?? Read().Revision;
        ResetHandles(SourceFile.SetPolicy(path, expected, labels));
        return new { allowed = labels };
    }

    void ResetHandles(string current)
    {
        if (snapshot?.Source.Revision != current) snapshot = null;
        targets.Clear();
        handles.Clear();
        revision = current;
    }

    string Handle(string function, string pointer)
    {
        var target = (function, pointer);
        if (handles.TryGetValue(target, out var existing)) return existing;
        var handle = $"h{++sequence}";
        targets.Add(handle, target);
        handles.Add(target, handle);
        return handle;
    }

    static IEnumerable<(Expr Call, string Path)> Calls(Expr node, string pointer)
    {
        if (node.Args is null) yield break;
        yield return (node, pointer);
        for (int i = 0; i < node.Args.Count; i++)
            foreach (var child in Calls(node.Args[i], $"{pointer}/args/{i}")) yield return child;
    }

    object Find(string effect, string parameter, bool transitive, string? currentValue = null, string? root = null)
        => FindIn(Read(), Handle, effect, parameter, transitive, currentValue, root);

    static object FindIn(SourceFile file, Func<string, string, string> acquire, string effect, string parameter,
        bool transitive, string? currentValue, string? root)
    {
        var compiler = file.Compiler;
        if (root != null && !EffectTools.IsResource(effect)) throw new LanguageError("expected a resource effect");
        var scope = root == null ? null : new CallScope(root, compiler.Module.Functions.Values
            .Where(f => f.Body != null).Select(f => (f.Name, f.Calls.AsEnumerable())));
        var matches = new List<object>();
        var uncertain = new List<object>();
        foreach (var caller in compiler.Module.Functions.Values)
        {
            if (caller.Body is null || scope != null && !scope.Contains(caller.Name)) continue;
            foreach (var (call, pointer) in Calls(caller.Body, ""))
            {
                if (!compiler.Module.Functions.TryGetValue(call.Head.Text, out var target) ||
                    (!transitive && target.Body != null)) continue;
                var index = target.Parameters.FindIndex(p => p.Name == parameter);
                if (index < 0) continue;
                var effects = compiler.Effects[target.Name];
                var arg = call.Args![index];
                var value = file.Text[arg.Start..arg.End];
                if (currentValue != null && value != currentValue) continue;
                if (effect == "pure" ? effects.Count == 0 : effects.ContainsKey(effect))
                {
                    string Acquire() => acquire(caller.Name, $"{pointer}/args/{index}");
                    if (scope != null) scope.Add(caller.Name, target.Name, value, arg.Type, Acquire);
                    else matches.Add(new { id = Acquire(), caller = caller.Name, callee = target.Name, type = arg.Type, value });
                }
                else if (effects.ContainsKey("unknown") && effect != "pure")
                    uncertain.Add(new { caller = caller.Name, callee = target.Name, value });
            }
        }
        return scope?.Result(uncertain) ?? new { matches, uncertain };
    }

    public static object Preview(SourceFile file, string method, string effect, string parameter,
        string current, string replacement)
    {
        // CallScope acquires handles only after checking all paths for shared helpers.
        var edits = new List<(string Function, string Pointer)>();
        string Collect(string function, string pointer)
        {
            edits.Add((function, pointer));
            return $"h{edits.Count}";
        }
        var selection = JsonSerializer.SerializeToElement(
            FindIn(file, Collect, effect, parameter, false, current, method));
        var proposed = edits.Count == 0 ? file.Compiler : new Compiler(file.Replace(edits, replacement));
        var before = file.Compiler.Effects[method].Keys;
        var after = proposed.Effects[method].Keys;
        return new
        {
            revision = file.Revision, method, effect, parameter, current_value = current, new_value = replacement,
            would_update = edits.Count,
            sites = selection.GetProperty("matches").EnumerateArray().Take(8).Select(m => m.GetProperty("path")),
            shared = selection.GetProperty("shared"), uncertain = selection.GetProperty("uncertain"),
            added_effects = after.Except(before, StringComparer.Ordinal),
            removed_effects = before.Except(after, StringComparer.Ordinal)
        };
    }

    object Set(JsonElement ids, string expression)
    {
        string[] names = ids.ValueKind == JsonValueKind.Array
            ? ids.EnumerateArray().Select(Text).ToArray() : [Text(ids)];
        if (names.Length == 0) throw new LanguageError("empty handle list");
        var edits = names.Select(id => targets.TryGetValue(id, out var t) ? t
            : throw new LanguageError($"unknown or stale handle '{id}'; run find again")).ToArray();
        ResetHandles(SourceFile.Edit(path, edits, revision!, expression));
        return new { updated = edits.Length };
    }
}
