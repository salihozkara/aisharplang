"""Independent task variants and oracles for the two closed-fixture backends."""
import re

TASKS = {
    "payments": "Increase batchSize from 8 to 24 at every queue.pull:Thumbnails call that passes 8 "
                "for that parameter. Use the matching handles to make the edit. Leave all other arguments, "
                "batch sizes and queues untouched.",
    "ledger": "Lock down the whole module to exactly the effects Quote needs, including those reached "
              "through helpers. Future methods must still be able to perform those reads, but must not "
              "be able to write even through a helper. Install the policy.",
    "checkout": "Which external call reachable from Export has no effect contract? Return the full call "
                "path as an ordered array of method names, starting with Export and ending at that "
                "external method. Leave the module unchanged.",
}

READS = ["db.read:Fares", "db.read:Taxes"]
WITNESS = ["Export", "Mix", "Decode", "Render"]


def argument_oracle(ws):
    # Record the bound arguments independently of the tool's own match list.
    results = ws.run_host("ThumbnailWorkers", """
var m = new Api(new Host());
m.Start(11); m.Preview(12); m.Refill(13); m.Captions(14);
sealed class Host : IHost {
    public int Pull(int worker, int batchSize) { System.Console.WriteLine($"pull {worker} {batchSize}"); return 1; }
    public int Resume(int batchSize, int worker) { System.Console.WriteLine($"resume {worker} {batchSize}"); return 1; }
    public int Fetch(int worker, int batchSize) { System.Console.WriteLine($"fetch {worker} {batchSize}"); return 1; }
}
""")
    return results == ["pull 11 24", "pull 12 2", "resume 13 24", "pull 8 24", "fetch 14 8"], results


def policy_oracle(ws):
    base = ws.path.read_text(encoding="utf-8")
    # Only a single policy insertion is permitted. Label order is immaterial.
    lines = base.splitlines(keepends=True)
    index = 1 if ws.ext == "ais" else 0
    declaration = lines.pop(index).strip() if len(lines) > index else ""
    if ws.ext == "ais":
        labels = declaration.removeprefix("allow ").split()
    else:
        # Roslyn validates the declaration in both probes, including its target.
        labels = re.findall(r'"([^"]+)"', declaration)
    exact = sorted(labels) == READS and "".join(lines) == ws.fixture

    def probe(write):
        if ws.ext == "ais":
            expr = "(Store route)" if write else "(+ (Fare route) (Tax route))"
            source = base + "\nF Future int int route = (Inner route)\nF Inner int int route = " + expr + "\n"
        else:
            expr = "host.Store(route)" if write else "host.Fare(route) + host.Tax(route)"
            source = (base.rstrip()[:-1] + "    public int Future(int route) => Inner(route);\n"
                      "    private int Inner(int route) => " + expr + ";\n}\n")
        path = ws.work / ("future." + ws.ext)
        path.write_text(source, encoding="utf-8")
        return ws.check(path)

    reads_ok = probe(False).get("ok") is True
    diagnostic = probe(True).get("error", "")
    blocked = "module forbids db.write:Fares via Future -> Inner -> Store" in diagnostic
    return exact and reads_ok and blocked, {
        "exact_policy": exact, "reads_allowed": reads_ok, "write_diagnostic": diagnostic}


def grade(ws, answer):
    if ws.task == "payments":
        return argument_oracle(ws)
    if ws.task == "ledger":
        return policy_oracle(ws)
    unchanged = ws.path.read_text(encoding="utf-8") == ws.fixture
    return unchanged and answer == ["done", WITNESS], {"expected": WITNESS, "unchanged": unchanged}


def smoke(ws):
    assert ws.check(ws.path).get("ok") is True
    answer = ["done"]
    if ws.task == "payments":
        search = ["find_argument", "queue.pull:Thumbnails", "batchSize", "8"]
        matches = ws.action(search)["matches"]
        assert sorted((m["caller"], m["callee"]) for m in matches) == [
            ("Refill", "Pull"), ("Refill", "Resume"), ("Start", "Pull")]
        assert all(m["value"] == "8" and m["type"] == "int" for m in matches)
        ids = [m["id"] for m in matches]
        assert len(set(ids)) == 3
        assert ws.action(["set", ids[:1], "24"]) == {"updated": 1}
        assert not grade(ws, answer)[0]
        ws.path.write_text(ws.fixture, encoding="utf-8")
        fresh = [m["id"] for m in ws.action(search)["matches"]]
        assert ws.action(["set", fresh, "24"]) == {"updated": 3}
    elif ws.task == "ledger":
        assert not grade(ws, answer)[0]
        labels = ws.action(["method_effects", "Quote"])["effects"]
        assert sorted(labels) == READS
        assert "error" in ws.action(["allow_effects", labels[:1]])
        assert "allowed" in ws.action(["allow_effects", labels + ["db.read:Other"]])
        assert not grade(ws, answer)[0]
        assert ws.action(["allow_effects", labels]) == {"allowed": READS}
    else:
        assert not grade(ws, ["done", ["Inspect", "Diagnose"]])[0]
        assert not grade(ws, ["done", ["Export", "Render"]])[0]
        path = ws.action(["method_effects", "Export"])["witnesses"]["unknown"]
        assert path == WITNESS
        answer = ["done", path]
        ws.path.write_text(ws.fixture + "\n", encoding="utf-8")
        assert not grade(ws, answer)[0]
        ws.path.write_text(ws.fixture, encoding="utf-8")
    passed, evidence = grade(ws, answer)
    assert passed, (ws.lane, ws.task, evidence)
