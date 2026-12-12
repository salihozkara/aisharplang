using System.Globalization;
using System.Text;
using System.Text.Json;

namespace AISharp;

sealed class Compiler
{
    static readonly HashSet<string> Primitives = ["int", "decimal", "bool", "string"];
    static readonly HashSet<string> Reserved = ["Api", "IHost", "if", "true", "false"];
    static readonly HashSet<string> RecordMembers =
        ["Clone", "EqualityContract", "Equals", "ToString", "GetHashCode", "PrintMembers",
         "Deconstruct", "GetType", "MemberwiseClone", "Finalize", "ReferenceEquals",
         "op_Equality", "op_Inequality"];

    public Module Module { get; }
    readonly Dictionary<string, string> bodies = new(StringComparer.Ordinal);
    public IReadOnlyDictionary<string, EffectIndex> Effects { get; }

    public Compiler(string source)
    {
        Module = Parser.Parse(source);
        foreach (var name in Module.Records.Keys.Concat(Module.Functions.Keys))
            if (Primitives.Contains(name) || Reserved.Contains(name))
                throw new LanguageError($"reserved declaration name '{name}'");
        foreach (var record in Module.Records.Values)
        {
            if (RecordMembers.Contains(record.Name) || record.Fields is [{ Type: var only }] && only == record.Name)
                throw new LanguageError($"'{record.Name}' conflicts with a generated record member");
            foreach (var field in record.Fields)
            {
                TypeName(field.Type);
                if (field.Name == record.Name || RecordMembers.Contains(field.Name) ||
                    record.Fields.Any(other => field.Name == "get_" + other.Name || field.Name == "set_" + other.Name))
                    throw new LanguageError($"reserved field name '{record.Name}.{field.Name}'");
            }
        }
        foreach (var f in Module.Functions.Values)
        {
            TypeName(f.Result);
            foreach (var p in f.Parameters)
            {
                TypeName(p.Type);
                if (p.Name is "true" or "false") throw Error(f, $"reserved parameter '{p.Name}'");
            }
            if (f.Body is null) continue;
            bodies.Add(f.Name, Bind(f, f.Body));
            Require(f, f.Body.Type, f.Result);
        }
        Effects = EffectIndex.Build(Module);
        foreach (var f in Module.Functions.Values)
        {
            if (f.Body is null) continue;
            var effects = Effects[f.Name];
            CheckLimit(f, effects, f.Contract, "function");
            CheckLimit(f, effects, Module.Allowed, "module");
        }
    }

    string TypeName(string type)
    {
        if (Primitives.Contains(type)) return type;
        if (!Module.Records.ContainsKey(type)) throw new LanguageError($"unknown type '{type}'");
        return $"global::AISharp.Generated.@{Module.Name}.@{type}";
    }

    static LanguageError Error(Function f, string text) => new($"line {f.Line} ({f.Name}): {text}");

    static void Require(Function f, string actual, string expected)
    {
        if (actual != expected) throw Error(f, $"expected {expected}, got {actual}");
    }

    static void Arity(Function f, Expr e, int expected)
    {
        if (e.Args!.Count != expected)
            throw Error(f, $"'{e.Head.Text}' expects {expected} arguments, got {e.Args.Count}");
    }

    string Bind(Function f, Expr e)
    {
        var op = e.Head.Text;
        if (e.Args is null) return BindAtom(f, e);
        var args = e.Args;
        var code = args.Select(a => Bind(f, a)).ToArray();
        if (op == "if")
        {
            Arity(f, e, 3);
            Require(f, args[0].Type, "bool");
            Require(f, args[2].Type, args[1].Type);
            e.Type = args[1].Type;
            return $"({code[0]} ? {code[1]} : {code[2]})";
        }
        if (op is "+" or "-" or "*" or "/" or "<" or ">" or "<=" or ">=" or "==" or "!=" or "&&" or "||")
        {
            Arity(f, e, 2);
            var type = args[0].Type;
            Require(f, args[1].Type, type);
            if (op is "&&" or "||") Require(f, type, "bool");
            else if (op is not ("==" or "!=") && type is not ("int" or "decimal"))
                throw Error(f, $"'{op}' requires int or decimal");
            e.Type = op is "+" or "-" or "*" or "/" ? type : "bool";
            // The numeric operation must run with .NET runtime semantics even for two literals.
            if (e.Type is "int" or "decimal") return $"checked({type}.CreateChecked({code[0]}) {op} {code[1]})";
            return $"({code[0]} {op} {code[1]})";
        }
        if (op.StartsWith('.'))
        {
            Arity(f, e, 1);
            var field = Module.Records.GetValueOrDefault(args[0].Type)?.Fields.Find(p => p.Name == op[1..]);
            if (field is null) throw Error(f, $"unknown field '{args[0].Type}{op}'");
            e.Type = field.Type;
            return $"({code[0]}).@{field.Name}";
        }
        var callArgs = string.Join(", ", code);
        if (Module.Records.TryGetValue(op, out var record))
        {
            CheckArgs(f, e, record.Fields);
            e.Type = op;
            return $"new {TypeName(op)}({callArgs})";
        }
        if (!Module.Functions.TryGetValue(op, out var target)) throw Error(f, $"unknown call '{op}'");
        CheckArgs(f, e, target.Parameters);
        f.Calls.Add(op);
        e.Type = target.Result;
        var receiver = target.Body is null ? "this.__host" : "this";
        return $"{receiver}.@{op}({callArgs})";
    }

    static void CheckArgs(Function f, Expr e, List<Field> parameters)
    {
        Arity(f, e, parameters.Count);
        for (int i = 0; i < parameters.Count; i++) Require(f, e.Args![i].Type, parameters[i].Type);
    }

    static string BindAtom(Function f, Expr e)
    {
        var text = e.Head.Text;
        if (text is "true" or "false") { e.Type = "bool"; return text; }
        if (text.StartsWith('"'))
        {
            try
            {
                var value = JsonSerializer.Deserialize<string>(text);
                e.Type = "string";
                return JsonSerializer.Serialize(value);
            }
            catch (JsonException) { throw Error(f, "invalid JSON string literal"); }
        }
        const NumberStyles signed = NumberStyles.AllowLeadingSign;
        var culture = CultureInfo.InvariantCulture;
        if (int.TryParse(text, signed, culture, out var intValue))
        {
            e.Type = "int";
            return intValue.ToString(culture);
        }
        if (text.EndsWith('m') && decimal.TryParse(text[..^1], signed | NumberStyles.AllowDecimalPoint, culture, out var dec))
        {
            e.Type = "decimal";
            return dec.ToString(culture) + "m";
        }
        var p = f.Parameters.Find(p => p.Name == text) ?? throw Error(f, $"unknown value '{text}'");
        e.Type = p.Type;
        return "@" + p.Name;
    }

    static void CheckLimit(Function f, EffectIndex effects, HashSet<string>? limit, string scope)
    {
        if (limit is null) return;
        foreach (var effect in effects.Keys)
            if (!limit.Contains(effect))
                throw Error(f, $"{scope} forbids {effect} via {string.Join(" -> ", effects[effect])}");
    }

    public string Emit()
    {
        string Fields(List<Field> fields) => string.Join(", ", fields.Select(p => $"{TypeName(p.Type)} @{p.Name}"));
        var code = new StringBuilder();
        code.AppendLine("// <auto-generated/>").AppendLine("#nullable enable")
            .AppendLine($"namespace AISharp.Generated.@{Module.Name};");
        foreach (var r in Module.Records.Values)
            code.AppendLine($"public sealed record @{r.Name}({Fields(r.Fields)});");
        var imports = Module.Functions.Values.Where(f => f.Body is null).ToArray();
        if (imports.Length > 0)
        {
            code.AppendLine("public interface IHost").AppendLine("{");
            foreach (var f in imports)
                code.AppendLine($"    {TypeName(f.Result)} @{f.Name}({Fields(f.Parameters)});");
            code.AppendLine("}");
        }
        code.AppendLine("public sealed class Api").AppendLine("{");
        if (imports.Length > 0)
            code.AppendLine("    private readonly IHost __host;")
                .AppendLine("    public Api(IHost host) => __host = host ?? throw new global::System.ArgumentNullException(nameof(host));");
        foreach (var f in Module.Functions.Values.Where(f => f.Body != null))
            code.AppendLine($"    public {TypeName(f.Result)} @{f.Name}({Fields(f.Parameters)}) => {bodies[f.Name]};");
        return code.AppendLine("}").ToString();
    }
}
