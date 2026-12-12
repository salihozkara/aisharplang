using System.Reflection;
using System.Text;
using System.Text.Json;
using AISharp;

const string usage = """
    aisharp --version
    aisharp demo
    aisharp check   FILE
    aisharp emit    FILE [OUTPUT.cs]
    aisharp effects FILE [EFFECT]
    aisharp context FILE FUNCTION
    aisharp ast     FILE FUNCTION [PATH]
    aisharp edit    FILE FUNCTION PATH REVISION EXPRESSION
    aisharp preview FILE METHOD EFFECT PARAMETER CURRENT NEW   (read-only)
    aisharp session FILE   (JSON commands on stdin, one reply per line)

    Session commands:
      {"op":"schema"}                         Get the guide and JSON schema of available named actions.
      {"op":"schema","scope":"method"}        Get actions for method-scoped queries.
      {"op":"slice_argument","method":"Refund","effect":"http.send:Payments","parameter":"timeout"}
      {"op":"method_effects","method":"Refund"} Get labels and the path for each effect.
      {"op":"find_argument","effect":"http.send:Payments","parameter":"timeout"}
      {"op":"apply","group":"g1","current_value":"30","new_value":"45"}  Replace all exact matches.
      ["tools"]                               Discover available editing operations for this session.
      ["catalog"]                             Discover module method names and effect labels.
      ["method_effects",method]               Read labels and call paths reachable from a method.
      ["allow_effects",[label,...]]           Replace the module policy using explicit labels.
      ["find_argument",effect,param,value]    Locate arguments by effect, parameter and optional current expression.
      ["slice_argument",method,effect,param]  Locate reachable sites and report shared helpers.
      ["set",[handle,...],expression]         Apply a validated edit to the selected arguments.
    """;

static void Json(object value) => Console.WriteLine(JsonSerializer.Serialize(value,
    new JsonSerializerOptions { MaxDepth = 300 }));
if (args is ["--help"] or ["-h"]) { Console.WriteLine(usage); return 0; }
if (args is ["--version"])
{
    Console.WriteLine(typeof(Compiler).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()!
        .InformationalVersion.Split('+')[0]);
    return 0;
}
try
{
    if (args is ["demo"])
    {
        Demo.Run(Console.Out);
        return 0;
    }
    if (args.Length < 2) { Console.Error.WriteLine(usage); return 2; }
    if (args is ["session", var sessionFile])
    {
        new EditSession(Path.GetFullPath(sessionFile)).Run(Console.In, Console.Out);
        return 0;
    }
    if (args is ["edit", var path, var function, var pointer, var revision, var replacement])
    {
        Json(new { revision = SourceFile.Edit(path, function, pointer, revision, replacement) });
        return 0;
    }
    var file = new SourceFile(File.ReadAllBytes(args[1]));
    var compiler = file.Compiler;
    switch (args)
    {
        case ["preview", _, var method, var effect, var parameter, var current, var proposed]:
            Json(EditSession.Preview(file, method, effect, parameter, current, proposed));
            break;
        case ["check", _]:
            Json(new { module = compiler.Module.Name, functions = compiler.Module.Functions.Count, records = compiler.Module.Records.Count });
            break;
        case ["emit", _]:
            Console.Write(compiler.Emit());
            break;
        case ["emit", _, var output]:
            if (!Path.GetExtension(output).Equals(".cs", StringComparison.OrdinalIgnoreCase)
                || Path.GetFullPath(args[1]).Equals(Path.GetFullPath(output), OperatingSystem.IsWindows()
                    ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal))
                throw new LanguageError("choose a separate .cs output file");
            SourceFile.WriteAtomically(output, Encoding.UTF8.GetBytes(compiler.Emit()));
            break;
        case ["effects", _] or ["effects", _, _]:
            var functions = compiler.Module.Functions.Values
                .Where(f => args.Length == 2 || (args[2] == "pure"
                    ? compiler.Effects[f.Name].Count == 0 : compiler.Effects[f.Name].ContainsKey(args[2])))
                .Select(f => new { name = f.Name, external = f.Body is null, effects = compiler.Effects[f.Name] });
            // Unknown imports may perform the requested effect even without a matching declaration.
            var uncertain = args.Length == 3 && args[2] is not ("unknown" or "pure")
                ? compiler.Effects.Where(p => p.Value.ContainsKey("unknown") && !p.Value.ContainsKey(args[2]))
                    .Select(p => p.Key).ToArray()
                : [];
            Json(new { module = compiler.Module.Name, functions, uncertain });
            break;
        case ["context", _, var name]:
            if (!compiler.Module.Functions.TryGetValue(name, out var f)) throw new LanguageError($"unknown function '{name}'");
            Json(new { name, result = f.Result, parameters = f.Parameters.Select(p => new { name = p.Name, type = p.Type }),
                calls = f.Calls.Order(StringComparer.Ordinal), effects = compiler.Effects[name] });
            break;
        case ["ast", _, _] or ["ast", _, _, _]:
            var selected = args.Length == 4 ? args[3] : "";
            var node = file.Select(args[2], selected);
            Json(new { revision = file.Revision, path = selected == "." ? "" : selected, ast = SourceFile.Describe(node) });
            break;
        default:
            Console.Error.WriteLine(usage);
            return 2;
    }
    return 0;
}
catch (Exception ex) when (ex is LanguageError or IOException or UnauthorizedAccessException or ArgumentException)
{
    Console.Error.WriteLine($"aisharp: {ex.Message}");
    return 1;
}
