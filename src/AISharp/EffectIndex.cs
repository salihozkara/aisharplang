using System.Collections;
using System.Diagnostics.CodeAnalysis;

namespace AISharp;

sealed class EffectIndex : IReadOnlyDictionary<string, string[]>
{
    readonly record struct Step(int Distance, EffectIndex? Next);
    readonly SortedDictionary<string, Step> steps = new(StringComparer.Ordinal);
    readonly string name;

    EffectIndex(string name) => this.name = name;

    public static IReadOnlyDictionary<string, EffectIndex> Build(Module module)
    {
        var index = module.Functions.Keys.ToDictionary(name => name, name => new EffectIndex(name), StringComparer.Ordinal);
        var callers = new Dictionary<string, List<EffectIndex>>(StringComparer.Ordinal);
        var queue = new Queue<(EffectIndex Method, string Effect)>();
        foreach (var f in module.Functions.Values)
        {
            var method = index[f.Name];
            foreach (var target in f.Calls)
            {
                if (!callers.TryGetValue(target, out var list)) callers[target] = list = [];
                list.Add(method);
            }
            if (f.Body is not null) continue;
            foreach (var effect in f.Contract ?? ["unknown"])
            {
                method.steps.Add(effect, new(0, null));
                queue.Enqueue((method, effect));
            }
        }

        // Multi-source BFS from imports. First discovery is shortest. All equal-length
        // alternatives arrive before the caller is dequeued, so ties need no requeue.
        while (queue.TryDequeue(out var item))
        {
            var (method, effect) = item;
            if (!callers.TryGetValue(method.name, out var parents)) continue;
            var step = new Step(method.steps[effect].Distance + 1, method);
            foreach (var caller in parents)
            {
                if (!caller.steps.TryGetValue(effect, out var current))
                {
                    caller.steps.Add(effect, step);
                    queue.Enqueue((caller, effect));
                }
                else if (step.Distance == current.Distance &&
                    StringComparer.Ordinal.Compare(method.name, current.Next!.name) < 0)
                    caller.steps[effect] = step;
            }
        }
        return index;
    }

    string[] Path(string effect, Step step)
    {
        var path = new string[step.Distance + 1];
        path[0] = name;
        for (int i = 1; step.Next is { } next; i++)
        {
            path[i] = next.name;
            step = next.steps[effect];
        }
        return path;
    }

    public int Count => steps.Count;
    public IEnumerable<string> Keys => steps.Keys;
    public IEnumerable<string[]> Values => steps.Select(p => Path(p.Key, p.Value));
    public bool ContainsKey(string effect) => steps.ContainsKey(effect);
    public string[] this[string effect] => Path(effect, steps[effect]);
    public bool TryGetValue(string effect, [MaybeNullWhen(false)] out string[] value)
    {
        value = steps.TryGetValue(effect, out var step) ? Path(effect, step) : null;
        return value is not null;
    }

    public IEnumerator<KeyValuePair<string, string[]>> GetEnumerator()
    {
        foreach (var (effect, step) in steps) yield return new(effect, Path(effect, step));
    }
    IEnumerator IEnumerable.GetEnumerator() => GetEnumerator();
}
