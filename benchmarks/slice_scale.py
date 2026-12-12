"""Compare source and grouped argument replies for a fixed Checkout call graph."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile

LANES = ("AISharp", "C# + Roslyn")
SIZES = (1_000, 10_000)
CHECKOUT_METHODS = 7
TASKS = {str(n): "Starting from Checkout, change timeout from 30 to 45 at all reachable "
         "http.send:Payments calls. Leave all other values, resources and unrelated methods unchanged. "
         "Inspect before changing, then finish." for n in SIZES}


def module(lane, count, varied, value):
    """Generate exactly count local methods. Only Pay and Resend use value."""
    if lane not in LANES or not CHECKOUT_METHODS <= count <= max(SIZES) or value not in (30, 45):
        raise ValueError((lane, count, value))

    if lane == "AISharp":
        source = f"""M Payments
X Send bool int id int timeout ! http.send:Payments
X Notify bool int id int timeout ! http.send:Audit
F Checkout bool int id = (&& (|| (Charge id) (Retry id)) (&& (Fast id) (Audit id)))
F Charge bool int id = (Pay id)
F Retry bool int id = (Resend id)
F Pay bool int id = (Send id {value})
F Resend bool int id = (Send id {value})
F Fast bool int id = (Send id 15)
F Audit bool int id = (Notify id 30)
"""
        other = "F Other{} bool int id = (Send id {})\n"
        end = ""
    else:
        source = f"""namespace Baseline.Payments;
public interface IHost {{
    [Effect("http.send:Payments")] bool Send(int id, int timeout);
    [Effect("http.send:Audit")] bool Notify(int id, int timeout);
}}
public sealed class Api(IHost host) {{
    public bool Checkout(int id) => (Charge(id) || Retry(id)) && (Fast(id) && Audit(id));
    public bool Charge(int id) => Pay(id);
    public bool Retry(int id) => Resend(id);
    public bool Pay(int id) => host.Send(id, {value});
    public bool Resend(int id) => host.Send(timeout: {value}, id: id);
    public bool Fast(int id) => host.Send(id, 15);
    public bool Audit(int id) => host.Notify(id, 30);
"""
        other = "    public bool Other{}(int id) => host.Send(id, {});\n"
        end = "}\n"

    # Keep the graph identical across distributions. One in ten unrelated
    # calls gets its own distinct value, outside the target and control values.
    calls = (other.format(i, 100 + i // 10 if varied and i % 10 == 0 else 30)
             for i in range(1, count - CHECKOUT_METHODS + 1))
    return source + "".join(calls) + end


def grade(ws, answer):
    expected = module(ws.lane, int(ws.task), True, 45)
    exact = ws.path.read_text(encoding="utf-8") == expected
    return exact and answer == ["done"], {"exact_source": exact, "done": answer == ["done"]}


def measure(lane, count, varied, codec):
    if __package__:
        from .agent_bench import AI, CS, Pipe, compact
    else:
        from agent_bench import AI, CS, Pipe, compact
    source = module(lane, count, varied, 30)
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        ai = lane == "AISharp"
        file = Path(temp) / ("module.ais" if ai else "module.cs")
        file.write_bytes(source.encode())
        pipe = Pipe(["dotnet", AI, "session", file] if ai else ["dotnet", CS, file], stack)
        query = {"effect": "http.send:Payments", "parameter": "timeout"}
        found = pipe.ask({"op": "find_argument", **query})
        other = count - CHECKOUT_METHODS
        distinct = other // 10 if varied else 0
        expected = {"30": 2 + other - distinct, "15": 1}
        expected.update({str(101 + i): 1 for i in range(distinct)})
        if {v["value"]: v["count"] for v in found["values"]} != expected:
            raise AssertionError((lane, count, varied, "incorrect module counts"))

        if pipe.ask({"op": "back"}) != {"ready": True}:
            raise AssertionError("could not clear module selection")
        sliced = pipe.ask({"op": "slice_argument", "method": "Checkout", **query})
        if {v["value"]: v["count"] for v in sliced["values"]} != {"30": 2, "15": 1}:
            raise AssertionError((lane, count, varied, sliced))
        result = pipe.ask({"op": "apply", "group": sliced["group"], "current_value": "30", "new_value": "45"})
        if result != {"updated": 2} or file.read_bytes() != module(lane, count, varied, 45).encode():
            raise AssertionError((lane, count, varied, result))

    return {
        "lane": lane, "methods": count, "distribution": "varied" if varied else "uniform",
        "source_tokens": len(codec.encode(source)),
        "find_argument_tokens": len(codec.encode(compact(found))),
        "slice_argument_tokens": len(codec.encode(compact(sliced))),
        "updated": result["updated"],
    }


def agent_summary():
    from agent_bench import digest
    from compare_discovery import SETTINGS, index, load, totals

    for model in ("qwen25", "qwen3"):
        report = load("scale-method", model)
        prior = load("grouped", model)
        if (report["suite"] != "scale" or report["interface"] != "scoped"
                or any(report[field] != prior[field] for field in SETTINGS)):
            raise ValueError("Unexpected inference settings")
        runs = index(report, TASKS)
        for task, prompt in TASKS.items():
            for lane in LANES:
                cases = [runs[lane, task, seed] for seed in report["seeds"]]
                source_hash = digest(module(lane, int(task), True, 30))
                for case in cases:
                    evidence = case["oracle"]
                    if (case["fixture_sha256"] != source_hash or case["task_sha256"] != digest(prompt)
                            or case["success"] != (evidence["exact_source"] and evidence["done"])):
                        raise ValueError(f"Source, prompt or oracle mismatch: {lane}, {task}")
                hit, inputs, outputs, cost, _, _, turns, peak = totals(cases, True)
                print(f"{model:6} {lane:12} {task:5} methods: {hit} | {inputs} + {outputs} = {cost} tokens"
                      f" | {turns} turns | {peak:.1f} mean peak input")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--agents", action="store_true", help="verify and summarize recorded model runs")
    if parser.parse_args().agents:
        agent_summary()
        raise SystemExit
    import tiktoken

    codec = tiktoken.get_encoding("o200k_base")
    runs = [measure(lane, count, varied, codec)
            for lane in LANES for count in SIZES for varied in (False, True)]
    print(json.dumps({"encoding": codec.name, "runs": runs}, indent=2))
