namespace AISharp;

// Static local call graph. Calls into the root are intended to observe the change.
// A path into a helper that bypasses the root makes that helper shared.
sealed class CallScope
{
    readonly string entry;
    readonly Dictionary<string, string?> parent = new(StringComparer.Ordinal);
    readonly Dictionary<string, string> sharedFrom = new(StringComparer.Ordinal);
    readonly List<(string Caller, string Callee, string Value, string Type, Func<string> Handle)> candidates = [];

    public CallScope(string root, IEnumerable<(string Name, IEnumerable<string> Calls)> locals)
    {
        entry = root;
        var graph = locals.ToDictionary(m => m.Name, m => m.Calls.Order(StringComparer.Ordinal).ToArray(),
            StringComparer.Ordinal);
        if (!graph.ContainsKey(root)) throw new ArgumentException($"unknown local method '{root}'");

        // First BFS gives a deterministic shortest path to each reachable caller.
        var queue = new Queue<string>();
        parent.Add(root, null);
        queue.Enqueue(root);
        while (queue.TryDequeue(out var caller))
            foreach (var next in graph[caller])
                if (graph.ContainsKey(next) && parent.TryAdd(next, caller)) queue.Enqueue(next);

        // Propagate outside entry points through the slice, stopping at the chosen root.
        foreach (var (outside, calls) in graph)
            if (!Contains(outside))
                foreach (var next in calls)
                    if (next != root && Contains(next) && sharedFrom.TryAdd(next, outside)) queue.Enqueue(next);
        while (queue.TryDequeue(out var shared))
            foreach (var next in graph[shared])
                if (next != root && Contains(next) && sharedFrom.TryAdd(next, sharedFrom[shared])) queue.Enqueue(next);
    }

    public bool Contains(string method) => parent.ContainsKey(method);

    public void Add(string caller, string callee, string value, string type, Func<string> handle)
        => candidates.Add((caller, callee, value, type, handle));

    string[] Preview(string caller, string callee)
    {
        var path = new Stack<string>();
        path.Push(callee);
        for (string? name = caller; name != null; name = parent[name])
        {
            // Keep the root and the call site. "..." cannot be a method identifier.
            if (path.Count == 6 && name != entry && parent[name] != entry)
            {
                path.Push("...");
                path.Push(entry);
                break;
            }
            path.Push(name);
        }
        return path.ToArray();
    }

    public object Result(List<object> uncertain)
    {
        var matches = new List<object>();
        var shared = new List<object>();
        foreach (var group in candidates.GroupBy(c => c.Value, StringComparer.Ordinal))
        {
            // Withhold the whole old value, even when only one of its sites is shared.
            var blocked = group.Where(c => sharedFrom.ContainsKey(c.Caller)).ToArray();
            if (blocked.Length != 0)
            {
                var first = blocked[0];
                shared.Add(new { value = group.Key, count = blocked.Length, withheld = group.Count(),
                    path = Preview(first.Caller, first.Callee), outside = sharedFrom[first.Caller] });
                continue;
            }
            var preview = 0;
            foreach (var site in group)
                matches.Add(new { id = site.Handle(), caller = site.Caller, callee = site.Callee,
                    type = site.Type, value = site.Value,
                    path = preview++ < 8 ? Preview(site.Caller, site.Callee) : null });
        }
        return new { matches, shared, uncertain };
    }
}
