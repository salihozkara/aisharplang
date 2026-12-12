"""Pair old and new measurements only when the fixture and inference settings agree."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTINGS = ("model_file", "model_alias", "protocol", "llama_cpp", "context_window", "temperature",
            "seeds", "max_turns", "max_output_per_turn")
LANES = ("AISharp", "C# + Roslyn")
TASKS = ("payments", "ledger", "checkout")


def load(prefix, label):
    return json.loads((HERE / f"{prefix}-{label}.json").read_text(encoding="utf-8"))


def index(report, tasks=TASKS):
    by_key = {}
    for run in report["runs"]:
        key = run["lane"], run["task"], run["seed"]
        if key in by_key:
            raise ValueError(f"Duplicate run: {key}")
        for field, api in [("input", "prompt_tokens"), ("output", "completion_tokens")]:
            if run["counts"][field] != sum(e["usage"][api] for e in run["trace"]):
                raise ValueError(f"Inconsistent usage: {key}")
        by_key[key] = run
    expected = {(lane, task, seed) for lane in LANES for task in tasks for seed in report["seeds"]}
    if expected != by_key.keys():
        raise ValueError("Incomplete run matrix")
    return by_key


def closed_success(run):
    if not (run["success"] and run["finished"]):
        return False
    # A witness is an answer to a trace request, not a confirmation of an edit.
    last = json.loads(run["trace"][-1]["response"])
    if run["task"] == "checkout":
        return last.get("op") == "done" and bool(last.get("witness"))
    return last == {"op": "done"}


def direct_start(run, suite):
    # Scored after inference only. A catalog request can still lead to a correct result.
    effect, param, guard, trace = (
        ("http.send:Payments", "timeout", "Lookup", "Checkout") if suite == "tasks"
        else ("queue.pull:Thumbnails", "batchSize", "Quote", "Export")
    )
    try:
        first = json.loads(run["trace"][0]["response"])
    except ValueError:
        return False
    if not isinstance(first, dict):
        return False
    if run["task"] == "payments":
        return (first.get("op"), first.get("effect"), first.get("parameter")) == ("find_argument", effect, param)
    target = guard if run["task"] == "ledger" else trace
    return first.get("op") == "method_effects" and first.get("method") == target


def totals(runs, detailed=False):
    inputs = sum(r["counts"]["input"] for r in runs)
    outputs = sum(r["counts"]["output"] for r in runs)
    row = [f"{sum(r['success'] for r in runs)}/{len(runs)}", inputs, outputs, inputs + outputs,
           sum(r["counts"]["tool"] for r in runs)]
    if detailed:
        peaks = [max(e["usage"]["prompt_tokens"] for e in r["trace"]) for r in runs]
        row.extend([f"{sum(map(closed_success, runs))}/{len(runs)}", sum(len(r["trace"]) for r in runs),
                    round(sum(peaks) / len(runs), 1)])
    return row


def compare(label, stage, suite="tasks"):
    detailed = stage == "grouped"
    prefix = "" if suite == "tasks" else suite + "-"
    before = load(prefix + ("grounded" if detailed else "effects"), label)
    after = load(prefix + stage, label)
    if after["interface"] != stage or any(before[k] != after[k] for k in SETTINGS):
        raise ValueError(f"Settings mismatch: {label}")
    if detailed:
        if (before["interface"] != "grounded" or before.get("suite", "tasks") != suite
                or after["suite"] != suite or after["protocol"] != "named"):
            raise ValueError("Wrong suite or interface")
        if suite == "holdout":
            from holdout import TASKS as prompts
        else:
            from agent_bench import TASKS as prompts
    old, new = index(before), index(after)
    for key in old:
        if old[key]["fixture_sha256"] != new[key]["fixture_sha256"]:
            raise ValueError(f"Fixture mismatch: {key}")
        if detailed:
            lane, task, _ = key
            ext = "ais" if lane == "AISharp" else "cs"
            source = (HERE / suite / f"{task}.{ext}").read_text(encoding="utf-8")
            if new[key]["fixture_sha256"] != sha256(source.encode()).hexdigest():
                raise ValueError(f"Source has changed: {key}")
            expected = sha256(prompts[task].encode()).hexdigest()
            # The historical named runs predate prompt fingerprints.
            check_old = suite == "holdout" or "task_sha256" in old[key]
            if new[key]["task_sha256"] != expected or (check_old and old[key]["task_sha256"] != expected):
                raise ValueError(f"Task mismatch: {key}")
    print(f"\n### {after['model_file']} / {after['protocol']} / {suite}\n")
    extra = " Başarı ve kapanış | Tur | Ortalama tepe girdi |" if detailed else ""
    print("| Dil | Görev | Başarı | Girdi | Çıktı | Model toplamı | Araç trafiği |" + extra)
    print("|---|---|---:|---:|---:|---:|---:|" + ("---:|---:|---:|" if detailed else ""))
    for lane in LANES:
        for task in (*TASKS, "Toplam"):
            keys = [k for k in old if k[0] == lane and (k[1] == task or task == "Toplam")]
            pairs = zip(totals([old[k] for k in keys], detailed), totals([new[k] for k in keys], detailed))
            print("|", " | ".join([lane, task, *(f"{a} → {b}" for a, b in pairs)]), "|")
    return old, new


def grouped_summary():
    combined = {lane:[[], []] for lane in LANES}
    for suite in ("tasks", "holdout"):
        for label in ("qwen3", "qwen25"):
            for stage, runs in enumerate(compare(label, "grouped", suite)):
                for r in runs.values():
                    combined[r["lane"]][stage].append((suite, r))
    print("\n### İki model ve iki görev kümesi\n")
    print("| Dil | Arayüz | Başarı | Doğru ilk hedef | Başarı ve kapanış | Tur | Ortalama tepe girdi | Token | Token / başarı |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for lane, pair in combined.items():
        for stage, rows in zip(["grounded", "grouped"], pair):
            runs = [r for _, r in rows]
            hit, _, _, cost, _, closed, turns, peak = totals(runs, True)
            direct = sum(direct_start(r, suite) for suite, r in rows)
            wins = sum(r["success"] for r in runs)
            per_win = round(cost / wins, 1) if wins else "–"
            print(f"| {lane} | {stage} | {hit} | {direct}/{len(rows)} | {closed} | {turns} | {peak} | {cost} | {per_win} |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["discovery","filtered","grounded","grouped"], default="grounded")
    stage = parser.parse_args().stage
    if stage == "grouped":
        grouped_summary()
    else:
        for label in ("qwen3", "qwen25", "pilot"):
            compare(label, stage)
