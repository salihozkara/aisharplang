using System.Text.RegularExpressions;

namespace AISharp;

sealed class LanguageError(string message) : Exception(message);

sealed record Token(string Text, int Start)
{
    public int End => Start + Text.Length;
}

sealed record Expr(Token Head, List<Expr>? Args, int Start, int End)
{
    public string Type { get; set; } = "";
}

sealed record Field(string Name, string Type);
sealed record DataType(string Name, List<Field> Fields);
sealed record Function(string Name, string Result, List<Field> Parameters,
    HashSet<string>? Contract, Expr? Body, int Line)
{
    public HashSet<string> Calls { get; } = new(StringComparer.Ordinal);
}

sealed class Module
{
    public required string Name { get; init; }
    public Dictionary<string, DataType> Records { get; } = new(StringComparer.Ordinal);
    public Dictionary<string, Function> Functions { get; } = new(StringComparer.Ordinal);
    public HashSet<string>? Allowed { get; set; }
    public int HeaderEnd { get; init; }
    public (int Start, int End)? PolicySpan { get; set; }
}

sealed class LineReader(List<Token> tokens, int line)
{
    int position;
    public bool Done => position == tokens.Count;
    public string? Next => Done ? null : tokens[position].Text;
    public LanguageError Error(string message) => new($"line {line}: {message}");
    public Token Read() => Done ? throw Error("unexpected end of line") : tokens[position++];

    public string Name()
    {
        var name = Read().Text;
        if (!Regex.IsMatch(name, @"\A[A-Za-z][A-Za-z0-9_]*\z"))
            throw Error($"expected identifier, got '{name}'");
        return name;
    }

    public List<Field> Fields()
    {
        var fields = new List<Field>();
        var names = new HashSet<string>(StringComparer.Ordinal);
        while (Next is not (null or "!" or "="))
        {
            var type = Name();
            var name = Name();
            if (!names.Add(name)) throw Error($"duplicate field or parameter '{name}'");
            fields.Add(new(name, type));
        }
        return fields;
    }

    public HashSet<string> Effects()
    {
        var result = new HashSet<string>(StringComparer.Ordinal);
        while (Next is not (null or "="))
        {
            var effect = Read().Text;
            if (!EffectTools.IsLabel(effect))
                throw Error($"invalid effect '{effect}'");
            if (!result.Add(effect)) throw Error($"duplicate effect '{effect}'");
        }
        if (result.Count == 0) throw Error("expected an effect or 'pure'");
        if (result.Remove("pure") && result.Count > 0) throw Error("'pure' must appear alone");
        return result;
    }

    public Expr Expression(int depth = 0)
    {
        if (depth > 128) throw Error("expression nesting exceeds 128");
        var first = Read();
        if (first.Text == ")") throw Error("unexpected ')'");
        if (first.Text != "(") return new(first, null, first.Start, first.End);
        var head = Read();
        if (head.Text is "(" or ")") throw Error("expected an operator or callable name");
        var args = new List<Expr>();
        while (Next != ")") args.Add(Expression(depth + 1));
        return new(head, args, first.Start, Read().End);
    }

    public void Finish()
    {
        if (!Done) throw Error($"unexpected trailing token '{Next}'");
    }
}

static class Parser
{
    static readonly Regex Lexemes = new(
        """\G(?:[ \t\r]+|(?<comment>\#.*)|(?<token>"(?:\\.|[^"\\])*"|[()]|[^\s()"\#]+))""");

    static List<Token> Tokenize(string line, int start, int number)
    {
        var tokens = new List<Token>();
        int pos = 0;
        foreach (Match match in Lexemes.Matches(line))
        {
            pos = match.Index + match.Length;
            if (match.Groups["token"].Success) tokens.Add(new(match.Value, start + match.Index));
        }
        if (pos != line.Length) throw new LanguageError($"line {number}: invalid character or unterminated string");
        return tokens;
    }

    public static void CheckReplacement(string source)
    {
        if (source.Contains('\n') || source.Contains('\r')) throw new LanguageError("replacement must fit on one line");
        var reader = new LineReader(Tokenize(source, 0, 1), 1);
        var expr = reader.Expression();
        reader.Finish();
        if (expr.Start != 0 || expr.End != source.Length) throw new LanguageError("expected exactly one expression");
    }

    public static Module Parse(string source)
    {
        Module? module = null;
        int start = 0, number = 0;
        foreach (var line in source.Split('\n'))
        {
            number++;
            var tokens = Tokenize(line, start, number);
            start += line.Length + 1;
            if (tokens.Count == 0) continue;
            var input = new LineReader(tokens, number);
            var tag = input.Read().Text;
            if (module is null)
            {
                if (tag != "M") throw input.Error("expected 'M ModuleName' first");
                module = new() { Name = input.Name(), HeaderEnd = tokens[^1].End };
            }
            else if (tag == "allow")
            {
                if (module.Allowed != null) throw input.Error("duplicate allow declaration");
                module.Allowed = input.Effects();
                module.PolicySpan = (tokens[0].Start, tokens[^1].End);
            }
            else if (tag is "R" or "X" or "F")
            {
                var name = input.Name();
                if (module.Records.ContainsKey(name) || module.Functions.ContainsKey(name))
                    throw input.Error($"duplicate declaration '{name}'");
                if (tag == "R") module.Records.Add(name, new(name, input.Fields()));
                else
                {
                    var result = input.Name();
                    var parameters = input.Fields();
                    HashSet<string>? contract = null;
                    if (input.Next == "!")
                    {
                        input.Read();
                        contract = input.Effects();
                    }
                    Expr? body = null;
                    if (tag == "F")
                    {
                        if (input.Read().Text != "=") throw input.Error("expected '=' before function body");
                        body = input.Expression();
                    }
                    module.Functions.Add(name, new(name, result, parameters, contract, body, number));
                }
            }
            else throw input.Error($"unknown declaration '{tag}'");
            input.Finish();
        }
        return module ?? throw new LanguageError("empty module");
    }
}
