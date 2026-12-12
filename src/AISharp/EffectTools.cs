using System.Text.RegularExpressions;

namespace AISharp;

static class EffectTools
{
    public const int CatalogLimit = 24;
    public const string ResourcePattern = @"[a-z][a-z0-9_]*[.][a-z][a-z0-9_]*:[A-Za-z][A-Za-z0-9_]*";
    public static bool IsResource(string effect) => Regex.IsMatch(effect, @"\A" + ResourcePattern + @"\z");
    public static bool IsLabel(string effect) => effect is "unknown" or "pure" || IsResource(effect);

    public static string[] PolicyLabels(IEnumerable<string> input)
    {
        var labels = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var label in input)
        {
            if (!IsLabel(label)) throw new ArgumentException($"'{label}' is not an effect label; use method_effects with the method name");
            if (!labels.Add(label)) throw new ArgumentException($"duplicate effect '{label}'");
        }
        if (labels.Remove("pure") && labels.Count > 0) throw new ArgumentException("'pure' must appear alone");
        return labels.ToArray();
    }

    public static object Catalog(IEnumerable<string> methods, IEnumerable<string> labels)
    {
        const int limit = CatalogLimit;
        var names = methods.Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).Take(limit + 1).ToArray();
        var effects = labels.Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).Take(limit + 1).ToArray();
        return new { methods = names.Take(limit), effects = effects.Take(limit),
            truncated = names.Length > limit || effects.Length > limit };
    }

    public static object Describe(string method, IReadOnlyDictionary<string, string[]> paths) =>
        new { method, effects = paths.Keys.Order(StringComparer.Ordinal), witnesses = paths.OrderBy(p => p.Key, StringComparer.Ordinal)
            .ToDictionary(p => p.Key, p => p.Value, StringComparer.Ordinal) };

    public static object InvalidArgumentSearch(string effect, object catalog) => new {
        error = $"'{effect}' is not an effect label. For a method's effects or a call path use method_effects(method). For an argument edit use a complete effect label.",
        catalog
    };
}
