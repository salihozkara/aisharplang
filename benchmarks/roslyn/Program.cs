using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using AISharp;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.Operations;
using Microsoft.CodeAnalysis.Text;

if (args is not [var file]) return 2;
var session = new BenchSession(file);
var agent = new AgentProtocol(session.Execute);
while (Console.ReadLine() is { } line)
{
    try
    {
        using var doc = JsonDocument.Parse(line);
        Console.WriteLine(JsonSerializer.Serialize(agent.Dispatch(doc.RootElement)));
    }
    catch (Exception ex) { Console.WriteLine(JsonSerializer.Serialize(new { error = ex.Message })); }
}
return 0;

// Benchmark adapter for the closed fixture vocabulary: static local dispatch and an imported
// host interface. The trusted Effect/Allow metadata gives C# the same information as AISharp.
sealed class Analysis
{
    const string Definitions = """
        [System.AttributeUsage(System.AttributeTargets.Method)]
        public sealed class EffectAttribute(params string[] effects) : System.Attribute {}
        [System.AttributeUsage(System.AttributeTargets.Assembly)]
        public sealed class AllowAttribute(params string[] effects) : System.Attribute {}
        """;
    static readonly MetadataReference[] References = ((string)AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES")!)
        .Split(Path.PathSeparator).Select(p => MetadataReference.CreateFromFile(p)).ToArray();
    static readonly SyntaxTree Attributes = CSharpSyntaxTree.ParseText(Definitions);
    readonly Dictionary<IMethodSymbol, List<IInvocationOperation>> calls = new(SymbolEqualityComparer.Default);
    readonly Dictionary<IMethodSymbol, string[]> boundaries = new(SymbolEqualityComparer.Default);
    public readonly SourceText Source;
    readonly CompilationUnitSyntax root;
    readonly AttributeSyntax? policy;
    public Analysis(string text)
    {
        var tree = CSharpSyntaxTree.ParseText(text);
        root = tree.GetCompilationUnitRoot();
        Source = tree.GetText();
        var compilation = CSharpCompilation.Create("Fixture", [tree, Attributes], References,
            new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
        var error = compilation.GetDiagnostics().FirstOrDefault(d => d.Severity == DiagnosticSeverity.Error);
        if (error != null) throw new InvalidDataException(error.ToString());
        var model = compilation.GetSemanticModel(tree);
        foreach (var decl in tree.GetRoot().DescendantNodes().OfType<MethodDeclarationSyntax>())
        {
            var method = model.GetDeclaredSymbol(decl)!;
            var invocations = decl.DescendantNodes().OfType<InvocationExpressionSyntax>()
                .Select(n => model.GetOperation(n) as IInvocationOperation
                    ?? throw new InvalidDataException("unsupported call in fixture")).ToList();
            calls.Add(method, invocations);
            if (method.ContainingType.TypeKind == TypeKind.Interface)
                boundaries.Add(method, Tags(method, "EffectAttribute") ?? ["unknown"]);
        }
        var allow = Tags(compilation.Assembly, "AllowAttribute");
        if (allow == null) return;
        policy = (AttributeSyntax?)compilation.Assembly.GetAttributes().Single(a =>
            a.AttributeClass?.ToDisplayString() == "AllowAttribute").ApplicationSyntaxReference?.GetSyntax();
        foreach (var method in calls.Keys.Where(m => !boundaries.ContainsKey(m)))
            foreach (var (effect, path) in Effects(method))
                if (!allow.Contains(effect)) throw new InvalidDataException($"module forbids {effect} via {string.Join(" -> ", path)}");
    }

    static string[]? Tags(ISymbol symbol, string name) => symbol.GetAttributes()
        .SingleOrDefault(a => a.AttributeClass?.ToDisplayString() == name)?
        .ConstructorArguments[0].Values.Select(x => (string)x.Value!).ToArray();

    Dictionary<string, string[]> Effects(IMethodSymbol root)
    {
        var queue = new Queue<(IMethodSymbol Method, string[] Path)>();
        var seen = new HashSet<IMethodSymbol>(SymbolEqualityComparer.Default);
        var effects = new Dictionary<string, string[]>(StringComparer.Ordinal);
        queue.Enqueue((root, [root.Name]));
        while (queue.TryDequeue(out var item))
        {
            if (!seen.Add(item.Method)) continue;
            if (boundaries.TryGetValue(item.Method, out var tags) || !calls.ContainsKey(item.Method))
            {
                foreach (var tag in tags ?? ["unknown"]) effects.TryAdd(tag, item.Path);
                continue;
            }
            foreach (var op in calls[item.Method].OrderBy(c => c.TargetMethod.Name, StringComparer.Ordinal))
                queue.Enqueue((op.TargetMethod, [.. item.Path, op.TargetMethod.Name]));
        }
        return effects;
    }

    public object Context(string name)
    {
        var m = calls.Keys.Single(x => x.Name == name);
        return new { name, result = m.ReturnType.ToDisplayString(),
            parameters = m.Parameters.Select(p => new { name = p.Name, type = p.Type.ToDisplayString() }),
            calls = calls[m].Select(c => c.TargetMethod.Name).Distinct().Order(StringComparer.Ordinal), effects = Effects(m) };
    }

    public object Catalog() => EffectTools.Catalog(calls.Keys.Select(m => m.Name), boundaries.Values.SelectMany(tags => tags));

    public object MethodEffects(string name)
    {
        var method = calls.Keys.SingleOrDefault(x => x.Name == name)
            ?? throw new InvalidDataException($"unknown method '{name}'; use catalog");
        return EffectTools.Describe(name, Effects(method));
    }

    public string WithPolicy(string[] labels)
    {
        var attribute = "Allow(" + string.Join(", ", labels.Select(s => JsonSerializer.Serialize(s))) + ")";
        if (policy != null) return Source.WithChanges(new TextChange(policy.Span, attribute)).ToString();
        var declaration = CSharpSyntaxTree.ParseText($"[assembly: {attribute}]\n").GetCompilationUnitRoot().AttributeLists.Single();
        return root.AddAttributeLists(declaration).ToFullString();
    }

    public object Find(string effect, string parameter, Func<TextSpan,string> acquire, string? currentValue,
        string? entry = null)
    {
        if (entry != null && !EffectTools.IsResource(effect)) throw new InvalidDataException("expected a resource effect");
        var scope = entry == null ? null : new CallScope(entry, calls
            .Where(p => !boundaries.ContainsKey(p.Key))
            .Select(p => (p.Key.Name, p.Value.Where(op => calls.ContainsKey(op.TargetMethod)
                && !boundaries.ContainsKey(op.TargetMethod)).Select(op => op.TargetMethod.Name))));
        var matches = new List<object>();
        var uncertain = new List<object>();
        foreach (var (method, sites) in calls)
        {
            if (scope != null && !scope.Contains(method.Name)) continue;
            foreach (var op in sites)
            {
                if (!boundaries.TryGetValue(op.TargetMethod, out var tags)) continue;
                var arg = op.Arguments.SingleOrDefault(a => a.Parameter?.Name == parameter);
                if (arg == null) continue;
                var span = arg.Value.Syntax.Span;
                var value = Source.ToString(span);
                if (currentValue != null && value != currentValue) continue;
                if (tags.Contains(effect))
                {
                    var type = arg.Parameter!.Type.ToDisplayString();
                    if (scope != null) scope.Add(method.Name, op.TargetMethod.Name, value, type, () => acquire(span));
                    else matches.Add(new { id = acquire(span), caller = method.Name, callee = op.TargetMethod.Name, type, value });
                }
                else if (tags.Contains("unknown"))
                    uncertain.Add(new { caller = method.Name, callee = op.TargetMethod.Name, value });
            }
        }
        return scope?.Result(uncertain) ?? new { matches, uncertain };
    }
}

sealed class BenchSession(string file)
{
    readonly Dictionary<string, TextSpan> handles = [];
    string? revision;
    long number;
    Analysis? analysis;
    string Acquire(TextSpan span)
    {
        var id = $"h{++number}";
        handles.Add(id, span);
        return id;
    }

    public object Execute(JsonElement cmd)
    {
        var bytes = File.ReadAllBytes(file);
        var current = Convert.ToHexString(SHA256.HashData(bytes));
        if (cmd[0].GetString() == "allow_effects" && revision != null && current != revision)
            throw new InvalidDataException("stale revision; inspect the module again");
        if (current != revision)
        {
            handles.Clear();
            analysis = new Analysis(Encoding.UTF8.GetString(bytes));
            revision = current;
        }
        var a = analysis!;
        switch (cmd[0].GetString())
        {
            case "catalog": return a.Catalog();
            case "method_effects": return a.MethodEffects(cmd[1].GetString()!);
            case "allow_effects":
                if (cmd[1].ValueKind != JsonValueKind.Array) throw new InvalidDataException("expected an array of effect labels");
                var labels = EffectTools.PolicyLabels(cmd[1].EnumerateArray().Select(e => e.GetString()!));
                var source = a.WithPolicy(labels);
                _ = new Analysis(source);
                File.WriteAllText(file, source);
                revision = null;
                return new { allowed = labels };
            case "context": return a.Context(cmd[1].GetString()!);
            case "check": return new { ok = true };
            case "slice_argument":
                return a.Find(cmd[2].GetString()!, cmd[3].GetString()!, Acquire, null, cmd[1].GetString()!);
            case "find_argument" when !EffectTools.IsLabel(cmd[1].GetString()!):
                return EffectTools.InvalidArgumentSearch(cmd[1].GetString()!, a.Catalog());
            case "find_argument":
            case "find": return a.Find(cmd[1].GetString()!, cmd[2].GetString()!, Acquire,
                cmd[0].GetString() == "find_argument" && cmd.GetArrayLength() == 4 ? cmd[3].GetString() : null);
            case "set":
                var ids = cmd[1].ValueKind == JsonValueKind.Array ? cmd[1].EnumerateArray().ToArray() : [cmd[1]];
                if (ids.Length == 0) throw new InvalidDataException("empty handle list");
                var replacement = cmd[2].GetString()!;
                var expression = SyntaxFactory.ParseExpression(replacement, consumeFullText: true);
                if (expression.ContainsDiagnostics) throw new InvalidDataException("expected one expression");
                var changes = ids.Select(id => new TextChange(handles[id.GetString()!], replacement)).ToArray();
                var updated = a.Source.WithChanges(changes).ToString();
                _ = new Analysis(updated);
                File.WriteAllText(file, updated);
                revision = null;
                return new { updated = ids.Length };
            default: throw new InvalidDataException("unknown command");
        }
    }
}
