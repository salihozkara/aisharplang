"""Measure real tool messages at increasing fan-out, with no model in the loop."""
from contextlib import ExitStack
from pathlib import Path
import tempfile

import tiktoken

from agent_bench import AI, CS, Pipe, compact


def module(lane, count, value):
    if lane == "AISharp":
        calls = "".join(f"F Pay{i} bool int id = (Send id {value})\n" for i in range(count))
        return ("M Payments\nX Send bool int id int timeout ! http.send:Payments\n"
                "X Notify bool int id int timeout ! http.send:Audit\n" + calls +
                "F Fast bool int id = (Send id 15)\nF Audit bool int id = (Notify id 30)\n")
    calls = "".join(f"    public bool Pay{i}(int id) => host.Send(timeout: {value}, id: id);\n"
                    for i in range(count))
    return ('namespace Baseline.Payments;\npublic interface IHost {\n'
            '    [Effect("http.send:Payments")] bool Send(int id, int timeout);\n'
            '    [Effect("http.send:Audit")] bool Notify(int id, int timeout);\n}\n'
            'public sealed class Api(IHost host) {\n' + calls +
            '    public bool Fast(int id) => host.Send(id, 15);\n'
            '    public bool Audit(int id) => host.Notify(id, 30);\n}\n')


def measure(lane, count, grouped, codec):
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        ai = lane == "AISharp"
        file = Path(temp) / ("module.ais" if ai else "module.cs")
        file.write_bytes(module(lane, count, 30).encode())
        pipe = Pipe(["dotnet", AI, "session", file] if ai else ["dotnet", CS, file], stack)
        query = {"op":"find_argument", "effect":"http.send:Payments", "parameter":"timeout"}
        if grouped:
            found = pipe.ask(query)
            edit = {"op":"apply", "group":found["group"], "current_value":"30", "new_value":"45"}
            result = pipe.ask(edit)
        else:
            # Give the earlier interface its most efficient plan, including the value filter.
            query["current_value"] = "30"
            found = pipe.ask(["find_argument", query["effect"], query["parameter"], query["current_value"]])
            edit = {"op":"set", "handles":[m["id"] for m in found["matches"]], "expression":"45"}
            result = pipe.ask(["set", edit["handles"], edit["expression"]])
        if result != {"updated":count} or file.read_bytes() != module(lane, count, 45).encode():
            raise AssertionError((lane, count, grouped, result))
        return sum(len(codec.encode(compact(item))) for item in [query, found, edit, result])


if __name__ == "__main__":
    codec = tiktoken.get_encoding("o200k_base")
    for lane in ["AISharp", "C# + Roslyn"]:
        for count in [1, 8, 32, 128]:
            before, after = [measure(lane, count, grouped, codec) for grouped in [False, True]]
            print(f"{lane:12} {count:3} sites: {before:5} -> {after:4} tokens ({1-after/before:.1%} saved)")
