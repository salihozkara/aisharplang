using System.Text.Json;

namespace AISharp;

static class Demo
{
    public static void Run(TextWriter output)
    {
        using var sample = typeof(Demo).Assembly.GetManifestResourceStream("Refunds.ais")
            ?? throw new LanguageError("missing embedded Refunds module");
        using var bytes = new MemoryStream();
        sample.CopyTo(bytes);
        var file = new SourceFile(bytes.ToArray());
        output.WriteLine($"AISharp / {file.Compiler.Module.Name}");
        foreach (var (label, path) in file.Compiler.Effects["Refund"])
            output.WriteLine($"  {string.Join(" -> ", path)}  [{label}]");

        object Preview(string value) =>
            EditSession.Preview(file, "Refund", "http.send:Payments", "timeout", "30", value);
        var change = JsonSerializer.SerializeToElement(Preview("45"));
        var count = change.GetProperty("would_update").GetInt32();
        if (count != 1) throw new LanguageError($"expected one payment call, found {count}");
        output.WriteLine($"Preview  timeout 30 -> 45 at {count} call site");
        try
        {
            Preview("true");
        }
        catch (LanguageError ex)
        {
            output.WriteLine($"Rejected timeout 30 -> true  ({ex.Message})");
            output.WriteLine("In-memory demo complete. No files changed.");
            return;
        }
        throw new LanguageError("unexpectedly accepted a boolean timeout");
    }
}
