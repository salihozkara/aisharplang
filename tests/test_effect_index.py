"""Compare effect witnesses with a forward search, including cycles and ties."""
from collections import deque
from pathlib import Path
import random
import tempfile
import unittest

if __package__:
    from .test_mvp import ROOT, SDK_OPTIONS, cli, query, run
else:
    from test_mvp import ROOT, SDK_OPTIONS, cli, query, run


def forward_search(root, calls, imports):
    paths = {}
    seen = {root}
    queue = deque([[root]])
    while queue:
        path = queue.popleft()
        name = path[-1]
        for effect in imports.get(name, []):
            paths.setdefault(effect, path)
        for target in sorted(calls.get(name, [])):
            if target not in seen:
                seen.add(target)
                queue.append(path + [target])
    return paths


class EffectIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run("dotnet", "build", ROOT / "src/AISharp/AISharp.csproj", *SDK_OPTIONS)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "Graph.ais"

    def test_random_graphs_match_sorted_forward_bfs(self):
        imports = {"One": ["http.send:Bank", "db.read:Orders"], "Two": ["db.read:Orders"],
                   "Mystery": ["unknown"], "Clear": []}
        methods = [f"Node{i}" for i in range(18)]
        names = methods + list(imports)
        for seed in range(8):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                calls = {name: rng.sample(names, rng.randrange(5)) for name in methods}
                lines = ["X One bool ! http.send:Bank db.read:Orders", "X Two bool ! db.read:Orders",
                         "X Mystery bool", "X Clear bool ! pure"]
                for name, targets in calls.items():
                    expr = "true"
                    for target in targets:
                        expr = f"(&& ({target}) {expr})"
                    lines.append(f"F {name} bool = {expr}")
                rng.shuffle(lines)
                self.file.write_text("M Graph\n" + "\n".join(lines), encoding="utf-8")
                result = query("effects", self.file)["functions"]
                self.assertEqual([f["name"] for f in result], [line.split()[1] for line in lines])
                for f in result:
                    expected = forward_search(f["name"], calls, imports)
                    self.assertEqual(list(f["effects"]), sorted(expected))
                    self.assertEqual(f["effects"], expected)

    def test_ties_compare_next_hop_and_preserve_diagnostic_order(self):
        # The first import is reached through the ordinally larger next hop.
        self.file.write_text(
            "M Ties\nX First bool ! http.send:Bank db.read:Orders\n"
            "X Second bool ! db.read:Orders\nF alpha bool = (First)\nF Zed bool = (Second)\n"
            "F Middle bool = (&& (alpha) (Zed))\nF Root bool ! pure = (Middle)\n",
            encoding="utf-8")
        result = cli("check", self.file, ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), "aisharp: line 7 (Root): function forbids "
                         "db.read:Orders via Root -> Middle -> Zed -> Second")

    def test_deep_chain(self):
        names = [f"Node{i}" for i in range(10_000)]
        lines = ["M Deep", "allow db.read:Orders"]
        lines.extend(f"F {a} bool ! db.read:Orders = ({b})" for a, b in zip(names, names[1:]))
        lines.append(f"X {names[-1]} bool ! db.read:Orders")
        self.file.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(query("context", self.file, names[0])["effects"], {"db.read:Orders": names})


if __name__ == "__main__":
    unittest.main()
