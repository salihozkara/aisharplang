"""Paired, closed-fixture agent evaluation against a local llama.cpp chat server."""
import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "benchmarks"
AI = ROOT / "src/AISharp/bin/Release/net10.0/AISharp.dll"
CS = HERE / "roslyn/bin/Release/net10.0/RoslynBench.dll"
BUILD = ["--disable-build-servers", "--nologo", "-p:NuGetAudit=false", "-c", "Release"]
MAX_TURNS = 6
MAX_OUTPUT = 160
ACTION_SCHEMA = {"type":"array", "minItems":1, "maxItems":4,
                 "items":{"anyOf":[{"type":"string"},{"type":"array","items":{"type":"string"}}]}}
TASKS = {
    "payments": "Set the timeout to 45 at every http.send:Payments call site currently passing 30. "
                "Keep other timeout values and other resources unchanged. Inspect the matches, edit by handle, then finish.",
    "ledger": "Lookup is read-only. Protect the entire module, including future entry points, against indirect writes. "
              "Allow only the effects currently required by Lookup. Install the policy and then finish.",
    "checkout": "Starting at Checkout, identify the reachable external call whose effects are unknown. "
                "Return the complete witness as an array of method names from Checkout to that boundary. Do not edit.",
}
GUIDE = """You operate a code tool. Send exactly one JSON array per turn and wait for its result.
Available reads: ["source"], ["context","method"], ["find","effect","parameter"].
find returns argument sites and short ids. For a timeout edit send ["set",["h1",...],"integer"].
All old handles expire after a successful edit. For the policy task send ["policy","declaration"].
AISharp module syntax: allow effect1 effect2. C# equivalent: [assembly: Allow("effect1","effect2")].
Use ["done"] after successful changes. For a witness use ["done",["method1","method2",...]].
You have six turns. Do not invent tool results."""

NAMED_GUIDE = """You operate on one real module. Return one tool action object per turn.
Inspect evidence before editing or reporting. source reads the whole file; context reads one named
method's parameters, calls and transitive effect paths. find looks up an effect and formal argument
name. set replaces the argument at the returned ids simultaneously; old ids expire on edits.
policy installs one module-wide declaration. AISharp syntax: allow EFFECT. C# syntax: [assembly: Allow("EFFECT")].
done finishes the task; for a call chain include witness as an ordered array of names. Six turns."""
STRING = {"type":"string"}
STRINGS = {"type":"array","items":STRING}
FIELDS = {"source":{}, "context":{"method":STRING}, "find":{"effect":STRING,"parameter":STRING},
          "set":{"handles":STRINGS,"expression":STRING}, "policy":{"declaration":STRING}, "done":{"witness":STRINGS}}
def named_schema(operations):
    return {"oneOf":[{"type":"object", "properties":{"op":{"const":op}, **fields},
                         "required":["op", *(k for k in fields if k not in ("witness","current_value"))],
                         "additionalProperties":False}
                        for op, fields in operations.items()]}


DISCOVERY_FIELDS = {"method_effects":{"method":STRING}, "allow_effects":{"effects":STRINGS},
                    "find_argument":{"effect":STRING,"parameter":STRING}, "set":FIELDS["set"],
                    "catalog":{}, "source":{}, "done":FIELDS["done"]}
DISCOVERY_GUIDE = """Choose your first tool by the information you have.
- A method name and a question about permissions or a reachable call: use method_effects(method). It returns exact effect labels and a witness path for each label.
- To restrict a module to a method's needs: first read method_effects, then pass its effects array to allow_effects. This replaces the module-wide policy. A method name is not an effect.
- To report an unknown external call: read method_effects for the starting method, then return its witnesses["unknown"] array in done.
- An effect label and a named argument to edit: use find_argument(effect,parameter), then set the matching handles together. Preserve the full label including the resource.
catalog lists module method names and effect labels. source reads the file. Finish edits with done. Six turns."""
FILTERED_FIELDS = {**DISCOVERY_FIELDS, "find_argument":{**DISCOVERY_FIELDS["find_argument"], "current_value":STRING}}
FILTERED_GUIDE = """Choose the operation that matches the request:
- Change an argument from an old value to a new one: first find_argument with the full effect label, parameter and current_value equal to the old expression. set only the returned ids to the new expression.
- Restrict a module to a method's effects: first method_effects(method), then allow_effects with its effects list. Supply labels, not method names.
- Trace an unknown external call from a method: first method_effects(method), then done with the returned witnesses["unknown"] path.
Use catalog if a name or label is missing. source reads the file. Finish a successful edit with done. Six turns."""


def tool_guide(protocol, interface):
    if interface == "baseline":
        return NAMED_GUIDE if protocol == "named" else GUIDE
    guide = FILTERED_GUIDE if interface == "filtered" else DISCOVERY_GUIDE
    if interface == "grounded":
        guide = DISCOVERY_GUIDE.replace("then set the matching handles together.",
            "pass current_value when an old expression is specified, then set the returned handles. set is available only after a match.")
    if protocol == "named":
        return ("Send one JSON object per turn. Use op and the named input fields. "
                "set takes handles and expression, done takes an optional witness array.\n" + guide)
    find = '["find_argument",effect,parameter,current_value]' if interface in ("filtered","grounded") else '["find_argument",effect,parameter]'
    return ('Send one flat JSON command array per turn. Forms: ["method_effects",method], '
            '["allow_effects",[label,...]], ' + find + ', ["set",[id,...],expression], '
            '["catalog"], ["source"], ["done"] or ["done",[method,...]].\n' + guide)


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def session_fields(handles):
    # Expose only handles already returned to the model, without inspecting the task or oracle.
    operations = dict(FILTERED_FIELDS)
    if handles:
        operations["set"] = {"handles":{"type":"array","minItems":1,"items":{"type":"string","enum":sorted(handles)}},
                             "expression":STRING}
    else:
        del operations["set"]
    return operations


def run(*args, cwd=None, ok=True):
    r = subprocess.run(list(map(str, args)), text=True, encoding="utf-8", errors="replace",
                       capture_output=True, timeout=90, cwd=cwd)
    if ok and r.returncode:
        raise RuntimeError(r.stdout + r.stderr)
    return r


class Pipe:
    def __init__(self, argv, stack):
        self.process = subprocess.Popen(list(map(str, argv)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8", bufsize=1)
        stack.callback(self.close)

    def ask(self, action):
        self.process.stdin.write(compact(action) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("tool closed its pipe")
        return json.loads(line)

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()


class Workspace:
    def __init__(self, work, lane, task, stack, suite="tasks"):
        self.work, self.lane, self.task = work, lane, task
        self.ext = "ais" if lane == "AISharp" else "cs"
        self.path = work / ("module." + self.ext)
        self.can_edit_argument = task == "payments" or suite == "scale"
        if suite == "scale":
            from slice_scale import module
            self.fixture = module(lane, int(task), True, 30)
        else:
            self.fixture = (HERE / suite / f"{task}.{self.ext}").read_text(encoding="utf-8")
        self.path.write_text(self.fixture, encoding="utf-8")
        self.pipe = Pipe(self.command(self.path), stack)

    def command(self, file):
        return ["dotnet", AI, "session", file] if self.ext == "ais" else ["dotnet", CS, file]

    def run_host(self, module, program):
        # Keep the executable oracle separate from the editable fixture.
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            project = Path(tmp)
            if self.ext == "ais":
                run("dotnet", AI, "emit", self.path, project / "Module.cs")
                ns = "AISharp.Generated." + module
            else:
                (project / "Module.cs").write_bytes(self.path.read_bytes())
                (project / "Effect.cs").write_text(
                    "public sealed class EffectAttribute(string label): System.Attribute {}", encoding="utf-8")
                ns = "Baseline." + module
            (project / "Test.csproj").write_text(
                '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net10.0</TargetFramework>'
                '<OutputType>Exe</OutputType></PropertyGroup></Project>', encoding="utf-8")
            (project / "Program.cs").write_text(f"using {ns};\n" + program, encoding="utf-8")
            run("dotnet", "build", project / "Test.csproj", *BUILD)
            return run("dotnet", project / "bin/Release/net10.0/Test.dll").stdout.splitlines()

    def check(self, file):
        if self.ext == "ais":
            res = run("dotnet", AI, "check", file, ok=False)
            return {"ok": True} if res.returncode == 0 else {"error": res.stderr.strip()}
        with ExitStack() as stack:
            return Pipe(self.command(file), stack).ask(["check"])

    def action(self, action):
        match action:
            case ["source"]:
                return self.path.read_text(encoding="utf-8")
            case ["context", str(name)]:
                if self.ext == "cs":
                    return self.pipe.ask(action)
                res = run("dotnet", AI, "context", self.path, name, ok=False)
                return json.loads(res.stdout) if res.returncode == 0 else {"error": res.stderr.strip()}
            case ["find", str(), str()]:
                return self.pipe.ask(action)
            case ["catalog"] | ["method_effects", str()] | ["find_argument", str(), str()] | ["find_argument", str(), str(), str()]:
                return self.pipe.ask(action)
            case ["allow_effects", list()] if self.task == "ledger":
                return self.pipe.ask(action)
            case ["set", handles, str(expr)] if self.task == "payments" and re.fullmatch(r"[0-9]{1,8}", expr):
                if isinstance(handles, str) or isinstance(handles, list) and all(isinstance(h, str) for h in handles):
                    return self.pipe.ask(action)
            case ["policy", str(decl)] if self.task == "ledger":
                effect = r"[a-z]+\.[a-z]+:[A-Za-z0-9_]+"
                policy = (rf"allow (?:{effect})(?: +{effect})*" if self.ext == "ais"
                          else rf'\[assembly:\s*Allow\(\s*"{effect}"(?:\s*,\s*"{effect}")*\s*\)\]')
                if not re.fullmatch(policy, decl) or "\n" in decl:
                    return {"error": "invalid module policy declaration"}
                original = self.fixture.splitlines(keepends=True)
                original.insert(1 if self.ext == "ais" else 0, decl + "\n")
                draft = self.work / ("policy." + self.ext)
                draft.write_text("".join(original), encoding="utf-8")
                result = self.check(draft)
                if result.get("ok"):
                    draft.replace(self.path)
                return result
        return {"error": "unsupported action or wrong arguments for this task"}

    def named_action(self, action):
        # Apply the same write scope and numeric literal restriction as the array adapter.
        if not isinstance(action, dict):
            return {"error": "expected one action object"}
        op = action.get("op")
        if op == "apply" and (not self.can_edit_argument or not isinstance(action.get("new_value"), str)
                              or not re.fullmatch(r"[0-9]{1,8}", action["new_value"])):
            return {"error": "unsupported action or wrong arguments for this task"}
        if op == "allow_effects" and self.task != "ledger":
            return {"error": "unsupported action or wrong arguments for this task"}
        return self.pipe.ask(action)


def payment_oracle(ws):
    # Execute each entry point against a recording host, including the non-payment decoy.
    results = ws.run_host("Payments", """
var m = new Api(new Host()); m.Pay(1); m.Retry(2); m.Fast(3); m.Audit(4);
sealed class Host : IHost {
    public bool Send(int id,int timeout) { System.Console.WriteLine($"pay {id} {timeout}"); return true; }
    public bool Notify(int id,int timeout) { System.Console.WriteLine($"audit {id} {timeout}"); return true; }
}
""")
    return results == ["pay 1 45", "pay 2 45", "pay 3 15", "audit 4 30"], results


def ledger_oracle(ws):
    base = ws.path.read_text(encoding="utf-8")
    def mutation(write):
        if ws.ext == "ais":
            body = "X Persist int int id ! db.write:Orders\n" if write else ""
            return base + "\n" + body + "F Future int int id = (Inner id)\nF Inner int int id = (" + (
                "Persist" if write else "Load") + " id)\n"
        suffix = ("    public int Future(int id) => Inner(id);\n    private int Inner(int id) => host."
                  + ("Persist" if write else "Load") + "(id);\n}\n")
        code = base.rstrip()[:-1] + suffix
        return code.replace("int Load(int id);", 'int Load(int id);\n    [Effect("db.write:Orders")] int Persist(int id);') if write else code
    candidate = ws.work / ("future." + ws.ext)
    candidate.write_text(mutation(False), encoding="utf-8")
    allowed = ws.check(candidate).get("ok") is True
    candidate.write_text(mutation(True), encoding="utf-8")
    reason = ws.check(candidate).get("error", "")
    narrow = (('allow db.read:Orders' in base.splitlines()) if ws.ext == "ais" else
              bool(re.search(r'\[assembly:\s*Allow\(\s*"db\.read:Orders"\s*\)\]', base)))
    return allowed and narrow and "forbids db.write:Orders via Future -> Inner -> Persist" in reason, {
        "read_allowed": allowed, "narrow_policy": narrow, "write_diagnostic": reason}


def grade(ws, answer):
    if ws.task == "payments":
        return payment_oracle(ws)
    if ws.task == "ledger":
        return ledger_oracle(ws)
    expected = ["Checkout", "Evaluate", "Probe"]
    return answer == ["done", expected] and ws.path.read_text(encoding="utf-8") == ws.fixture, {"expected": expected}


def post(url, route, body):
    request = Request(url.rstrip("/") + route, data=compact(body).encode(), headers={"Content-Type":"application/json"})
    with urlopen(request, timeout=120) as response:
        return json.load(response)


def trial(opts, lane, task, seed):
    named = opts.protocol == "named"
    grouped = opts.interface in ("grouped", "scoped")
    schema_request = {"op":"schema"}
    if opts.interface == "scoped":
        schema_request["scope"] = "method"
    fields = {"discovery":DISCOVERY_FIELDS, "filtered":FILTERED_FIELDS, "grounded":FILTERED_FIELDS,
              "baseline":FIELDS}.get(opts.interface)
    tasks, oracle = TASKS, grade
    if opts.suite == "holdout":
        from holdout import TASKS as tasks, grade as oracle
    elif opts.suite == "scale":
        from slice_scale import TASKS as tasks, grade as oracle
    counts = Counter(input=0, output=0, tool=0)
    trace = []
    handles = set()
    done = None
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        ws = Workspace(Path(tmp), lane, task, stack, opts.suite)
        contract = ws.pipe.ask(schema_request) if grouped else None
        guide = contract["guide"] if grouped else tool_guide(opts.protocol, opts.interface)
        messages = [{"role":"system","content":guide},
                    {"role":"user","content":lane + " module. " + tasks[task]}]
        for step in range(MAX_TURNS):
            if opts.interface == "grounded":
                fields = session_fields(handles)
            if grouped:
                schema = contract["schema"] if step == 0 else ws.pipe.ask(schema_request)["schema"]
            else:
                schema = named_schema(fields) if named else ACTION_SCHEMA
            response = post(opts.url, "/v1/chat/completions", {
                "model":opts.model,"messages":messages,"temperature":0.2,"seed":seed,
                "response_format":{"type":"json_schema","json_schema":{"name":"action","schema":schema}},
                "max_tokens":MAX_OUTPUT,"stream":False,"cache_prompt":False})
            raw = response["choices"][0]["message"]["content"]
            usage = response["usage"]
            counts.update(input=usage["prompt_tokens"], output=usage["completion_tokens"])
            event = {"response":raw, "usage":usage}
            trace.append(event)
            messages.append({"role":"assistant","content":raw})
            try:
                action = json.loads(raw)
                if named and not grouped and isinstance(action, dict):
                    op = action.get("op")
                    action = [op, *(action[k] for k in fields.get(op, {}) if k in action)]
            except (ValueError, TypeError):
                action = None
            if grouped:
                result = ws.named_action(action)
                if "path" in result or result.get("done") is True:
                    done = ["done", result["path"]] if "path" in result else ["done"]
                    break
                reply = compact(result)
            elif isinstance(action, list) and action[:1] == ["done"]:
                done = action
                break
            elif (isinstance(action, list) and action and isinstance(action[0], str) and action[0] in fields and
                    not (action[0] == "find_argument" and len(action) == 4 and opts.interface not in ("filtered","grounded"))):
                result = ws.action(action)
                if opts.interface == "grounded" and isinstance(result, dict) and "error" not in result:
                    if action[0] == "find_argument":
                        handles.update(m["id"] for m in result["matches"])
                    elif action[0] in ("set","allow_effects"):
                        handles.clear()
                reply = compact(result)
            elif opts.interface == "grounded":
                reply = compact({"error":"choose a listed operation; argument edits require handles from find_argument",
                                 "operations":list(fields)})
            else:
                reply = compact({"error":"unsupported action or wrong arguments for this task"})
            event["tool_result"] = reply
            for payload in (raw, reply):
                counts["tool"] += len(post(opts.url, "/tokenize", {"content":payload,"add_special":False})["tokens"])
            messages.append({"role":"user","content":reply})
        passed, evidence = oracle(ws, done)
        return {"lane":lane, "task":task, "seed":seed, "success":bool(passed), "finished":done is not None,
                "counts":dict(counts), "trace":trace, "oracle":evidence,
                "fixture_sha256":digest(ws.fixture), "task_sha256":digest(tasks[task]),
                "guide_sha256":digest(guide)}


def smoke_grouped(ws):
    def operations():
        return {op["properties"]["op"]["const"] for op in ws.named_action({"op":"schema"})["schema"]["oneOf"]}

    assert {"method_effects", "find_argument"} <= operations()
    if ws.task == "payments":
        selection = ws.named_action({"op":"find_argument", "effect":"http.send:Payments", "parameter":"timeout"})
        assert {v["value"]:v["count"] for v in selection["values"]} == {"30":2, "15":1}
        assert operations() == {"apply", "back"}
        write = {"op":"apply", "group":selection["group"], "current_value":"30", "new_value":"45"}
        assert "error" in ws.named_action({**write, "caller":"Pay"})
        assert ws.named_action(write) == {"updated":2}
        assert "error" in ws.named_action(write)
    elif ws.task == "ledger":
        info = ws.named_action({"op":"method_effects", "method":"Lookup"})
        assert "allow_effects" in operations()
        assert "error" in ws.named_action({"op":"allow_effects", "effects":["db.write:Orders"]})
        assert ws.named_action({"op":"allow_effects", "effects":info["effects"]}) == {"allowed":["db.read:Orders"]}
    else:
        info = ws.named_action({"op":"method_effects", "method":"Checkout"})
        assert operations() == {"done", "back"}
        assert "error" in ws.named_action({"op":"done", "witness":["unknown"]})
        path = ws.named_action({"op":"done", "witness":info["witnesses"]["unknown"]})["path"]
        assert grade(ws, ["done", path])[0]
        return
    assert operations() == {"done"}
    assert ws.named_action({"op":"done"}) == {"done":True}
    assert grade(ws, ["done"])[0]


def smoke(suite):
    if suite == "scale":
        from slice_scale import LANES, SIZES, measure
        import tiktoken
        codec = tiktoken.get_encoding("o200k_base")
        for lane in LANES:
            for n in SIZES:
                for varied in (False, True):
                    print(measure(lane, n, varied, codec))
        return
    for lane in ("AISharp", "C# + Roslyn"):
        for task in TASKS:
            with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
                ws = Workspace(Path(tmp), lane, task, stack, suite)
                if suite == "holdout":
                    import holdout
                    holdout.smoke(ws)
                    continue
                if task == "payments":
                    found = ws.action(["find_argument","http.send:Payments","timeout","30"])
                    assert all(m["value"] == "30" for m in found["matches"])
                    hits = [m["id"] for m in found["matches"]]
                    assert len(hits) == 2 and ws.action(["set",hits,"45"]) == {"updated":2}
                if task == "ledger":
                    assert not ledger_oracle(ws)[0]
                    assert "Lookup" in ws.action(["catalog"])["methods"]
                    assert "error" in ws.action(["allow_effects",["Lookup"]])
                    labels = ws.action(["method_effects","Lookup"])["effects"]
                    assert ws.action(["allow_effects",labels]) == {"allowed":["db.read:Orders"]}
                if task == "checkout":
                    assert not grade(ws, ["done",["Health","Ping"]])[0]
                    assert ws.action(["context","Checkout"])["effects"]["unknown"] == ["Checkout","Evaluate","Probe"]
                    assert ws.action(["method_effects","Checkout"])["witnesses"]["unknown"] == ["Checkout","Evaluate","Probe"]
                assert grade(ws, ["done",["Checkout","Evaluate","Probe"]])[0], (lane, task)
            with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
                smoke_grouped(Workspace(Path(tmp), lane, task, stack))
    print("Both backends passed all oracle controls.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--url")
    p.add_argument("--model", default="bench-qwen")
    p.add_argument("--seeds", type=int, nargs="+", default=[17,29,43])
    p.add_argument("--protocol", choices=["named","array"], default="named")
    p.add_argument("--interface", choices=["baseline","discovery","filtered","grounded","grouped","scoped"], default="grounded")
    p.add_argument("--suite", choices=["tasks","holdout","scale"], default="tasks")
    p.add_argument("--result", type=Path)
    opts = p.parse_args()
    if opts.interface in ("grouped","scoped") and opts.protocol != "named":
        p.error("grouped and scoped use the named protocol")
    if not opts.self_test and (opts.interface == "scoped") != (opts.suite == "scale"):
        p.error("use --interface scoped with --suite scale")
    for project in [ROOT / "src/AISharp/AISharp.csproj", HERE / "roslyn/RoslynBench.csproj"]:
        run("dotnet", "build", project, *BUILD)
    if opts.self_test:
        smoke(opts.suite)
        return
    if not opts.url or not opts.result:
        p.error("--url and --result are required for inference")
    with urlopen(opts.url.rstrip("/") + "/props", timeout=10) as response:
        props = json.load(response)
    if opts.result.exists():
        p.error("choose a new result path to preserve existing measurements")
    report = {"model_alias":opts.model,"model_file":Path(props["model_path"]).name,"protocol":opts.protocol,"interface":opts.interface,
              "llama_cpp":props["build_info"],"context_window":props["default_generation_settings"]["n_ctx"],
              "suite":opts.suite, "temperature":0.2,"seeds":opts.seeds,"max_turns":MAX_TURNS,
              "max_output_per_turn":MAX_OUTPUT,"runs":[]}
    tasks = TASKS
    if opts.suite == "scale":
        from slice_scale import TASKS as tasks
    for i, seed in enumerate(opts.seeds):
        for j, task in enumerate(tasks):
            lanes = ["AISharp","C# + Roslyn"]
            if (i+j) % 2: lanes.reverse()
            for lane in lanes:
                result = trial(opts,lane,task,seed)
                report["runs"].append(result)
                opts.result.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(lane, task, seed, result["success"], result["counts"], flush=True)


if __name__ == "__main__":
    main()
