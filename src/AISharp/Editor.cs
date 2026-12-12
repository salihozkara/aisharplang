using System.Globalization;
using System.Security.Cryptography;
using System.Text;

namespace AISharp;

sealed class SourceFile
{
    static readonly UTF8Encoding Utf8 = new(false, true);
    public string Text { get; }
    public string Revision { get; }
    public Compiler Compiler { get; }
    readonly bool bom;

    public SourceFile(byte[] bytes)
    {
        bom = bytes.AsSpan().StartsWith(Encoding.UTF8.Preamble);
        Text = Utf8.GetString(bom ? bytes.AsSpan(3) : bytes);
        Revision = Convert.ToHexStringLower(SHA256.HashData(bytes));
        Compiler = new(Text);
    }

    public Expr Select(string function, string pointer)
    {
        if (!Compiler.Module.Functions.TryGetValue(function, out var f) || f.Body is null)
            throw new LanguageError($"no function body for '{function}'");
        var node = f.Body;
        if (pointer is "" or ".") return node;
        var parts = pointer.Split('/');
        if (parts[0] != "" || parts.Length % 2 != 1) throw new LanguageError($"invalid AST path '{pointer}'");
        for (int i = 1; i < parts.Length; i += 2)
        {
            var part = parts[i + 1];
            if (parts[i] != "args" || !int.TryParse(part, NumberStyles.None, CultureInfo.InvariantCulture, out int n)
                || part != n.ToString(CultureInfo.InvariantCulture) || node.Args is null || n >= node.Args.Count)
                throw new LanguageError($"no node at '{pointer}'");
            node = node.Args[n];
        }
        return node;
    }

    public static object Describe(Expr e) => e.Args is null
        ? new { atom = e.Head.Text, type = e.Type }
        : new { op = e.Head.Text, type = e.Type, args = e.Args.Select(Describe) };

    public static string Edit(string path, string function, string pointer, string revision, string replacement)
        => Edit(path, [(function, pointer)], revision, replacement);

    public static string Edit(string path, IReadOnlyList<(string Function, string Pointer)> targets,
        string revision, string replacement)
        => Update(path, revision, source => source.Replace(targets, replacement));

    public string Replace(IReadOnlyList<(string Function, string Pointer)> targets, string replacement)
    {
        Parser.CheckReplacement(replacement);
        var nodes = targets.Select(t => Select(t.Function, t.Pointer)).OrderBy(n => n.Start);
        var updated = new StringBuilder();
        int cursor = 0;
        foreach (var node in nodes)
        {
            if (node.Start < cursor) throw new LanguageError("overlapping edit targets");
            updated.Append(Text, cursor, node.Start - cursor).Append(replacement);
            cursor = node.End;
        }
        return updated.Append(Text, cursor, Text.Length - cursor).ToString();
    }

    public static string SetPolicy(string path, string revision, string[] labels) => Update(path, revision, source =>
    {
        var declaration = labels.Length == 0 ? "allow pure" : "allow " + string.Join(' ', labels);
        var module = source.Compiler.Module;
        if (module.PolicySpan is { } span)
            return source.Text[..span.Start] + declaration + source.Text[span.End..];
        int lf = source.Text.IndexOf('\n', module.HeaderEnd);
        if (lf < 0) return source.Text + "\n" + declaration;
        var newline = source.Text[lf - 1] == '\r' ? "\r\n" : "\n";
        return source.Text.Insert(lf + 1, declaration + newline);
    });

    static string Update(string path, string revision, Func<SourceFile,string> transform)
    {
        path = Path.GetFullPath(path);
        var key = OperatingSystem.IsWindows() ? path.ToUpperInvariant() : path;
        var lockId = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(key)));
        using var mutex = new Mutex(false, "AISharpEdit-" + lockId);
        try
        {
            if (!mutex.WaitOne(TimeSpan.FromSeconds(10))) throw new LanguageError("module is busy");
        }
        catch (AbandonedMutexException) { /* The current thread owns the mutex. */ }
        try
        {
            var source = new SourceFile(File.ReadAllBytes(path));
            if (revision != source.Revision) throw new LanguageError("stale revision; read the AST again");
            var bytes = Utf8.GetBytes(transform(source));
            if (source.bom) bytes = [.. Encoding.UTF8.Preamble, .. bytes];
            var validated = new SourceFile(bytes);
            WriteAtomically(path, bytes);
            return validated.Revision;
        }
        finally { mutex.ReleaseMutex(); }
    }

    public static void WriteAtomically(string path, byte[] bytes)
    {
        path = Path.GetFullPath(path);
        var temp = Path.Combine(Path.GetDirectoryName(path)!, $".aisharp-{Guid.NewGuid():N}.tmp");
        try
        {
            File.WriteAllBytes(temp, bytes);
            File.Move(temp, path, true);
        }
        finally { File.Delete(temp); }
    }
}
