"""CLI and .NET integration checks. Run with Python 3.10+ and the .NET SDK."""
import codecs
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "src/AISharp/bin/Debug/net10.0/AISharp.dll"
SAMPLE = ROOT / "samples/Refunds/Refunds.ais"
SDK_OPTIONS = ["--nologo", "--disable-build-servers", "-p:NuGetAudit=false"]


def run(*args, ok=True, cwd=ROOT):
    result = subprocess.run([str(x) for x in args], cwd=cwd, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=90,
                            env={**os.environ, "DOTNET_CLI_UI_LANGUAGE": "en-US"})
    if ok and result.returncode:
        raise AssertionError(f"{args}\n{result.stdout}\n{result.stderr}")
    return result


def cli(*args, ok=True):
    return run("dotnet", CLI, *args, ok=ok)


def query(*args):
    return json.loads(cli(*args).stdout)


class MvpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run("dotnet", "build", ROOT / "AISharp.slnx", *SDK_OPTIONS)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.file = self.work / "Module.ais"
        self.file.write_bytes(SAMPLE.read_bytes())

    def test_context_and_effect_search(self):
        context = query("context", self.file, "Refund")
        self.assertEqual(context["parameters"], [{"name": "id", "type": "int"}])
        self.assertEqual(context["calls"], ["Eligible", "ReadOrder", "Submit"])
        self.assertEqual(context["effects"]["http.send:Payments"], ["Refund", "Submit", "PostRefund"])
        self.assertEqual(context["effects"]["db.read:Orders"], ["Refund", "ReadOrder"])
        matched = query("effects", self.file, "http.send:Payments")["functions"]
        self.assertEqual({x["name"] for x in matched}, {"Refund", "Submit", "PostRefund"})
        self.assertEqual(query("context", self.file, "Eligible")["effects"], {})
        self.assertEqual([f["name"] for f in query("effects", self.file, "pure")["functions"]], ["Eligible"])

    def test_unknowns_and_recursive_calls(self):
        self.file.write_text("M Cycle\nX Foreign bool\nF A bool bool b = (if b (B b) (Foreign))\n"
                             "F B bool bool b = (A b)\n", encoding="utf-8")
        self.assertEqual(query("context", self.file, "B")["effects"]["unknown"], ["B", "A", "Foreign"])
        result = query("effects", self.file, "http.send:Payments")
        self.assertEqual(result["functions"], [])
        self.assertEqual(set(result["uncertain"]), {"A", "B", "Foreign"})
        with self.file.open("a", encoding="utf-8") as f:
            f.write("allow pure\n")
        result = cli("check", self.file, ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("module forbids unknown", result.stderr)

    def test_limits_and_types(self):
        for text, error in [
            ("X Hit bool ! http.send:Bank\nF Fwd bool = (Hit)\nF Query bool ! pure = (Fwd)", "Query -> Fwd -> Hit"),
            ("allow db.read:Orders\nX Write bool ! db.write:Orders\nF Go bool = (Write)", "module forbids db.write"),
            ("X Host bool\nF Bad int = (Host)", "expected int, got bool"),
            ("F Twice int int x int x = x", "duplicate"),
            ("F Missing bool = (Elsewhere)", "unknown call"),
            ("R Line int Id\nF Bad int Line l = (.Other l)", "unknown field"),
            ("F Bad int = (+ 1)", "expects 2"),
            ("F Bad string = \"missing", "unterminated"),
        ]:
            with self.subTest(text=text):
                self.file.write_text("M Test\n" + text, encoding="utf-8")
                result = cli("check", self.file, ok=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn(error, result.stderr)

    def test_edit_preserves_bytes_and_rejects_stale_revisions(self):
        original = codecs.BOM_UTF8 + b'# keep me\r\nM Test\r\nF Add int int x = (+ x 30) # keep 30\r\n'
        self.file.write_bytes(original)
        node = query("ast", self.file, "Add", "/args/1")
        self.assertEqual(node["ast"], {"atom": "30", "type": "int"})
        revision = node["revision"]
        for path, value in [("/args/1", "false"), ("/args/1", "1)"), ("/args/1", "1 # comment"),
                            ("/args/1", "1\nX Secret int"), ("/args/01", "1"), ("/args/4", "1")]:
            with self.subTest(path=path, value=value):
                self.assertEqual(cli("edit", self.file, "Add", path, revision, value, ok=False).returncode, 1)
                self.assertEqual(self.file.read_bytes(), original)
        changed = query("edit", self.file, "Add", "/args/1", revision, "45")
        self.assertNotEqual(changed["revision"], revision)
        self.assertEqual(self.file.read_bytes(), original.replace(b"30)", b"45)"))
        self.assertIn("stale", cli("edit", self.file, "Add", ".", revision, "1", ok=False).stderr)

    def test_policy_failing_edit_is_atomic(self):
        original = b"M Test\nX Send bool ! http.send:Bank\nF Safe bool ! pure = true\n"
        self.file.write_bytes(original)
        revision = query("ast", self.file, "Safe")["revision"]
        result = cli("edit", self.file, "Safe", ".", revision, "(Send)", ok=False)
        self.assertIn("function forbids http.send:Bank", result.stderr)
        self.assertEqual(self.file.read_bytes(), original)

    def test_nested_ast_roundtrip(self):
        expr = "(+ 1 " * 100 + "0" + ")" * 100
        self.file.write_text("M Deep\nF Number int = " + expr, encoding="utf-8")
        tree = query("ast", self.file, "Number")["ast"]
        for _ in range(100):
            self.assertEqual(tree["op"], "+")
            tree = tree["args"][1]
        self.assertEqual(tree["atom"], "0")

    def test_competing_edits(self):
        revision = query("ast", self.file, "Submit")["revision"]
        def edit(value):
            return cli("edit", self.file, "Submit", "/args/1", revision, value, ok=False)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(edit, ["45", "60"]))
        self.assertEqual(sorted(r.returncode for r in results), [0, 1])
        self.assertIn("stale", next(r.stderr for r in results if r.returncode))

    def session(self, *commands):
        data = ''.join(json.dumps(c) + '\n' for c in commands)
        result = subprocess.run(["dotnet", str(CLI), "session", str(self.file)], input=data,
                                text=True, capture_output=True, timeout=20, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_effect_argument_handles(self):
        text = ("M Test\nX Pay int int timeout ! http.send:Payments\n"
                "X Audit int int timeout ! http.send:Audit\nX Opaque int int timeout\n"
                "F Wrap int int timeout = (Pay timeout)\n"
                "F Go int = (+ (Pay (Pay 30)) (+ (Wrap 30) (+ (Audit 30) (Opaque 30))))\n")
        self.file.write_text(text, encoding="utf-8")
        find = ["find", "http.send:Payments", "timeout"]
        direct, repeated, trans, overlap, wrong, ok, stale = self.session(
            find, find, [*find, "transitive"], ["set", ["h2", "h3"], "45"],
            ["set", "h3", "true"], ["set", ["h1", "h3"], "45"], ["set", "h2", "0"])
        self.assertEqual(direct, repeated)
        self.assertEqual([m["value"] for m in direct["matches"]], ["timeout", "(Pay 30)", "30"])
        self.assertEqual(direct["uncertain"], [{"caller":"Go", "callee":"Opaque", "value":"30"}])
        self.assertEqual(trans["matches"][-1]["callee"], "Wrap")
        self.assertIn("overlapping", overlap["error"])
        self.assertIn("expected int", wrong["error"])
        self.assertEqual(ok, {"updated": 2})
        self.assertIn("stale", stale["error"])
        self.assertEqual(self.file.read_text(), text.replace("(Pay timeout)", "(Pay 45)").replace("(Pay 30)", "(Pay 45)"))

    def test_session_detects_external_edit_between_commands(self):
        with subprocess.Popen(["dotnet", str(CLI), "session", str(self.file)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as process:
            def send(command):
                process.stdin.write(json.dumps(command) + '\n')
                process.stdin.flush()
                return json.loads(process.stdout.readline())
            match = send(["find", "http.send:Payments", "timeout"])["matches"][0]
            changed = self.file.read_bytes() + b"\n# external change\n"
            self.file.write_bytes(changed)
            self.assertIn("stale", send(["allow_effects",["db.read:Orders","http.send:Payments"]])["error"])
            self.assertIn("stale", send(["set", match["id"], "45"])["error"])
            self.assertEqual(self.file.read_bytes(), changed)
            again = send(["find", "http.send:Payments", "timeout"])["matches"][0]
            self.assertNotEqual(match["id"], again["id"])
            select = {"op":"find_argument","effect":"http.send:Payments","parameter":"timeout"}
            picked = send(select)
            changed += b"# second change\n"
            self.file.write_bytes(changed)
            send({"op":"schema"})
            self.assertIn("stale", send({"op":"apply","group":picked["group"],"current_value":"30","new_value":"45"})["error"])
            self.assertEqual(self.file.read_bytes(), changed)
            self.assertNotEqual(send(select)["group"], picked["group"])
            process.stdin.close()

    def test_handle_replacement_cannot_add_a_forbidden_effect(self):
        original = ("M Store\nX Read int int key ! db.read:Orders\nX Write int ! db.write:Orders\n"
                    "F Lookup int ! db.read:Orders = (Read 2)\n")
        self.file.write_text(original, encoding="utf-8")
        found, rejected, again = self.session(["find", "db.read:Orders", "key"],
                                             ["set", "h1", "(Write)"], ["find", "db.read:Orders", "key"])
        self.assertIn("function forbids db.write:Orders via Lookup -> Write", rejected["error"])
        self.assertEqual(found, again)
        self.assertEqual(self.file.read_text(), original)

    def test_discovery_catalog_and_reachable_witnesses(self):
        self.file.write_text("M Billing\nX Query bool ! db.read:Invoices\nX Foreign bool\n"
                             "F Check bool = (Query)\nF Unknown bool = (Foreign)\n", encoding="utf-8")
        catalog, read, unbound, wrong, hint = self.session(["catalog"], ["method_effects","Check"],
            ["method_effects","Unknown"], ["method_effects","Missing"], ["find_argument","Check","timeout"])
        self.assertEqual(catalog["effects"], ["db.read:Invoices","unknown"])
        self.assertEqual(read, {"method":"Check","effects":["db.read:Invoices"],
                               "witnesses":{"db.read:Invoices":["Check","Query"]}})
        self.assertEqual(unbound["witnesses"], {"unknown":["Unknown","Foreign"]})
        self.assertIn("catalog", wrong["error"])
        self.assertEqual(hint["catalog"], catalog)

    def test_structured_policy_preserves_source_and_rejects_invalid_grants(self):
        data = codecs.BOM_UTF8 + b"# header\r\nM Invoice # comment\r\nX Load int ! db.read:Invoices\r\nF View int = (Load)"
        self.file.write_bytes(data)
        bad, narrow, good = self.session(["allow_effects",["View"]], ["allow_effects",[]],
                                         ["allow_effects",["db.read:Invoices"]])
        self.assertIn("method_effects", bad["error"])
        self.assertIn("forbids db.read:Invoices", narrow["error"])
        self.assertEqual(good, {"allowed":["db.read:Invoices"]})
        self.assertEqual(self.file.read_bytes(), data.replace(b"X Load", b"allow db.read:Invoices\r\nX Load"))
        old = b"M Pure\n  allow unknown   # keep\nF A int = 3"
        self.file.write_bytes(old)
        result, duplicate = self.session(["allow_effects",[]], ["allow_effects",["unknown","unknown"]])
        self.assertEqual(result, {"allowed":[]})
        self.assertIn("duplicate", duplicate["error"])
        self.assertEqual(self.file.read_bytes(), old.replace(b"allow unknown", b"allow pure"))

    def test_current_expression_scopes_matches_and_uncertainty(self):
        self.file.write_text("M Probe\nX Send int int value ! http.send:Reports\nX Other int int value\n"
                             "F Route int = (+ (Send 8) (Send 9))\nF Maybe int = (Other 9)", encoding="utf-8")
        eight, nine, empty = self.session(*[["find_argument","http.send:Reports","value",s] for s in ("8","9","10")])
        self.assertEqual([m["value"] for m in eight["matches"]], ["8"])
        self.assertEqual(eight["uncertain"], [])
        self.assertEqual([m["value"] for m in nine["matches"]], ["9"])
        self.assertEqual([m["value"] for m in nine["uncertain"]], ["9"])
        self.assertEqual(empty, {"matches":[],"uncertain":[]})

    def test_edit_is_discoverable_only_with_live_handles(self):
        before, _, after_find, _, after_edit = self.session(["tools"], ["find_argument","http.send:Payments","timeout","30"],
            ["tools"], ["set","h1","45"], ["tools"])
        self.assertNotIn("set", before["operations"])
        self.assertIn("set", after_find["operations"])
        self.assertEqual(before, after_edit)

    def test_named_selection_groups_only_exact_arguments_and_expires(self):
        original = ("M Mail\nX Send bool int delay ! http.send:Mail\n"
                    "X Other bool int delay ! http.send:Log\nX Unverified bool int delay\n"
                    "F A bool = (Send 3)\nF B bool = (Send 3)\nF C bool = (Send 10)\n"
                    "F D bool = (Other 3)\nF E bool = (Unverified 3)\n")
        self.file.write_text(original, encoding="utf-8")
        select = {"op":"find_argument","effect":"http.send:Mail","parameter":"delay"}
        apply = {"op":"apply","group":"g1","current_value":"3","new_value":"7"}
        initial, found, schema, wrong, bad, missing, unknown, ok, stale, after = self.session(
            {"op":"schema"}, select, {"op":"schema"}, {**apply,"group":"g2"},
            {**apply,"new_value":"false"}, {"op":"apply","group":"g1","new_value":"7"},
            {**apply,"current_value":"4"}, apply, apply, select)
        self.assertNotIn("apply", [o["properties"]["op"]["const"] for o in initial["schema"]["oneOf"]])
        self.assertEqual(found["values"][0]["count"], 2)
        self.assertEqual(found["values"][0]["sites"], [["A","Send"],["B","Send"]])
        self.assertEqual(schema["schema"]["oneOf"][0]["properties"]["current_value"]["enum"], ["3","10"])
        self.assertEqual(found["uncertain"][0]["callee"], "Unverified")
        self.assertEqual(schema["schema"]["oneOf"][0]["properties"]["group"]["const"], "g1")
        self.assertIn("stale", wrong["error"])
        self.assertIn("expected int", bad["error"])
        self.assertIn("error", missing)
        self.assertIn("error", unknown)
        self.assertEqual(ok, {"updated":2})
        self.assertIn("stale", stale["error"])
        self.assertEqual([v["value"] for v in after["values"]], ["7","10"])
        self.assertEqual(self.file.read_text(), original.replace("(Send 3)", "(Send 7)"))

    def test_slice_follows_all_paths_and_keeps_other_entry_points_unchanged(self):
        source = ("M Mail\nX Send int int delay ! http.send:Mail\nX Other int int delay ! http.send:Log\n"
                  "X Mystery int int delay\nF Root int = (+ (Fast) (+ (B) (A)))\n"
                  "F A int = (+ (Send 3) (Mystery 3))\nF B int = (+ (Send 3) (Other 3))\n"
                  "F Fast int = (Send 1)\nF Outside int = (+ (Send 3) (Mystery 3))\n"
                  "F Outer int = (Root)\n")
        self.file.write_text(source, encoding="utf-8")
        schema = {"op":"schema","scope":"method"}
        select = {"op":"slice_argument","method":"Root","effect":"http.send:Mail","parameter":"delay"}
        edit = {"op":"apply","group":"g1","current_value":"3","new_value":"8"}
        initial, found, ready, applied, stale, done = self.session(schema, select, schema, edit, edit, {"op":"done"})
        ops = [o["properties"]["op"]["const"] for o in initial["schema"]["oneOf"]]
        self.assertIn("slice_argument", ops)
        self.assertNotIn("find_argument", ops)
        by_value = {item["value"]: item for item in found["values"]}
        self.assertEqual(by_value["3"]["sites"], [["Root","A","Send"],["Root","B","Send"]])
        self.assertEqual(by_value["1"]["count"], 1)
        self.assertEqual(found["shared"], [])
        self.assertEqual([x["caller"] for x in found["uncertain"]], ["A"])
        self.assertEqual(ready["schema"]["oneOf"][0]["properties"]["group"]["const"], "g1")
        self.assertEqual(applied, {"updated":2})
        self.assertIn("stale", stale["error"])
        self.assertEqual(done, {"done":True})
        self.assertEqual(self.file.read_text(), source.replace("(Send 3)", "(Send 8)", 2))

    def test_slice_blocks_a_shared_helper_and_the_whole_matching_value(self):
        source = ("M Bank\nX Send int int delay ! http.send:Bank\n"
                  "F Checkout int = (+ (Send 3) (+ (Send 9) (Bridge)))\n"
                  "F Bridge int = (Worker)\nF Worker int = (+ (Send 3) (Bridge))\n"
                  "F Reconcile int = (Bridge)\n")
        self.file.write_text(source, encoding="utf-8")
        select = {"op":"slice_argument","method":"Checkout","effect":"http.send:Bank","parameter":"delay"}
        edit = {"op":"apply","group":"g1","current_value":"3","new_value":"7"}
        found, schema, rejected, allowed = self.session(
            select, {"op":"schema","scope":"method"}, edit, {**edit,"current_value":"9"})
        self.assertEqual(found["shared"], [{"value":"3","count":1,"withheld":2,
            "path":["Checkout","Bridge","Worker","Send"],"outside":"Reconcile"}])
        self.assertEqual(schema["schema"]["oneOf"][0]["properties"]["current_value"]["enum"], ["9"])
        self.assertIn("error", rejected)
        self.assertEqual(allowed, {"updated":1})
        self.assertEqual(self.file.read_text(), source.replace("(Send 9)", "(Send 7)"))

    def test_slice_never_falls_back_to_module_or_reuses_invalidated_selection(self):
        source = ("M Bank\nX Send int int delay ! http.send:Bank\nF Pay int = (Send 3)\n"
                  "F First int = (Pay)\nF Other int = (Pay)\nF Empty int = 1\n")
        self.file.write_text(source, encoding="utf-8")
        select = {"op":"slice_argument","method":"First","effect":"http.send:Bank","parameter":"delay"}
        blocked, tools, empty, direct, missing, stale, external, invalid, bad_schema = self.session(
            select, ["tools"], {**select,"method":"Empty"}, {**select,"method":"Pay"},
            {**select,"method":"Missing"}, {"op":"apply","group":"g1","current_value":"3","new_value":"7"},
            {**select,"method":"Send"}, {**select,"effect":"unknown"}, {"op":"schema","scope":"typo"})
        self.assertIsNone(blocked["group"])
        self.assertNotIn("set", tools["operations"])
        self.assertIsNone(empty["group"])
        self.assertEqual(direct["group"], "g1")
        for result in [missing, stale, external, invalid, bad_schema]:
            self.assertIn("error", result)
        self.assertEqual(self.file.read_text(), source)

    def test_method_schema_allows_edit_after_inspection_without_a_module_write(self):
        schema = {"op":"schema","scope":"method"}
        inspect = {"op":"method_effects","method":"Refund"}
        select = {"op":"slice_argument","method":"Refund","effect":"http.send:Payments","parameter":"timeout"}
        edit = {"op":"apply","group":"g1","current_value":"30","new_value":"45"}
        info, menu, found, applied = self.session(inspect, schema, select, edit)
        actions = {item["properties"]["op"]["const"]: item["properties"] for item in menu["schema"]["oneOf"]}
        self.assertEqual(set(actions), {"done","slice_argument","back"})
        self.assertEqual(actions["slice_argument"]["method"]["const"], "Refund")
        self.assertEqual(actions["slice_argument"]["effect"]["enum"], info["effects"])
        self.assertEqual(found["values"][0]["sites"], [["Refund","Submit","PostRefund"]])
        self.assertEqual(applied, {"updated":1})
        self.assertEqual(self.file.read_bytes(), SAMPLE.read_bytes().replace(b"id 30)", b"id 45)"))

    def test_slice_detects_same_length_external_change(self):
        with subprocess.Popen(["dotnet", str(CLI), "session", str(self.file)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as process:
            def ask(command):
                process.stdin.write(json.dumps(command) + "\n")
                process.stdin.flush()
                return json.loads(process.stdout.readline())
            query = {"op":"slice_argument","method":"Refund","effect":"http.send:Payments","parameter":"timeout"}
            first = ask(query)
            changed = self.file.read_bytes().replace(b"id 30)", b"id 31)")
            self.file.write_bytes(changed)
            second = ask(query)
            self.assertEqual(second["values"][0]["value"], "31")
            self.assertNotEqual(first["group"], second["group"])
            self.file.write_bytes(SAMPLE.read_bytes())
            rejected = ask({"op":"apply","group":second["group"],"current_value":"31","new_value":"99"})
            self.assertIn("stale", rejected["error"])
            self.assertEqual(self.file.read_bytes(), SAMPLE.read_bytes())
            process.stdin.close()

    def test_deep_slice_bounds_preview_but_preserves_full_effect_path(self):
        methods = [f"N{i}" for i in range(100)]
        source = ("M Chain\nX Send int int delay ! http.send:Bank\n"
                  + "".join(f"F {a} int = ({b})\n" for a, b in zip(methods, methods[1:]))
                  + "F N99 int = (Send 3)\n")
        self.file.write_text(source, encoding="utf-8")
        info, selection, result = self.session(
            {"op":"method_effects","method":"N0"},
            {"op":"slice_argument","method":"N0","effect":"http.send:Bank","parameter":"delay"},
            {"op":"apply","group":"g1","current_value":"3","new_value":"7"})
        self.assertEqual(info["witnesses"]["http.send:Bank"], [*methods, "Send"])
        self.assertEqual(selection["values"][0]["sites"], [["N0","...",*methods[-5:],"Send"]])
        self.assertEqual(result, {"updated":1})
        self.assertEqual(self.file.read_text(), source.replace("(Send 3)", "(Send 7)"))

    def test_named_session_cannot_reuse_replaced_or_mixed_selections(self):
        first = {"op":"find_argument","effect":"http.send:Payments","parameter":"timeout"}
        edit = {"op":"apply","group":"g1","current_value":"30","new_value":"1"}
        a, b, stale, c, _, mixed, d, malformed, stale_again = self.session(
            first, {**first,"parameter":"missing"}, edit, first, ["catalog"], {**edit,"group":"g2"},
            first, {**first,"parameter":None}, {**edit,"group":"g3"})
        self.assertEqual(a["group"], "g1")
        self.assertEqual(b["count"], 0)
        self.assertEqual(c["group"], "g2")
        self.assertEqual(d["group"], "g3")
        self.assertIn("stale", stale["error"])
        self.assertIn("stale", mixed["error"])
        self.assertIn("error", malformed)
        self.assertIn("stale", stale_again["error"])
        self.assertEqual(self.file.read_bytes(), SAMPLE.read_bytes())

    def test_named_write_rejects_unsupported_filters_and_duplicate_fields(self):
        data = (
            '{"op":"find_argument","effect":"http.send:Payments","parameter":"timeout"}\n'
            '{"op":"apply","group":"g1","current_value":"30","new_value":"45","caller":"Elsewhere"}\n'
            '{"op":"apply","group":"g1","current_value":"3","current_value":"30","new_value":"45"}\n'
            '{"op":"method_effects","method":"Refund"}\n'
            '{"op":"allow_effects","effects":["http.send:Payments","db.read:Orders"],"scope":"method"}\n')
        result = subprocess.run(["dotnet", str(CLI), "session", str(self.file)], input=data,
                                text=True, capture_output=True, timeout=20, check=True)
        for i in [1, 2, 4]:
            self.assertIn("unexpected or duplicate", json.loads(result.stdout.splitlines()[i])["error"])
        self.assertEqual(self.file.read_bytes(), SAMPLE.read_bytes())

    def test_named_unknown_can_be_traced_but_not_granted(self):
        original = ("M Gateway\nX Read int ! db.read:Items\nX Remote int\n"
                    "F Helper int = (Remote)\nF Start int = (+ (Read) (Helper))\n")
        self.file.write_text(original, encoding="utf-8")
        inspect = {"op":"method_effects","method":"Start"}
        expected = ["Start","Helper","Remote"]
        info, schema, wrong, mixed, ok = self.session(
            inspect, {"op":"schema"}, {"op":"allow_effects","effects":["unknown","db.read:Items"]},
            {"op":"done","witness":["Start","Read","Remote"]}, {"op":"done","witness":expected})
        self.assertEqual(info["witnesses"]["unknown"], expected)
        ops = [o["properties"]["op"]["const"] for o in schema["schema"]["oneOf"]]
        self.assertNotIn("allow_effects", ops)
        self.assertIn("error", wrong)
        self.assertIn("error", mixed)
        self.assertEqual(ok["path"], expected)
        self.assertEqual(self.file.read_text(), original)

    def test_named_discovery_handles_truncation_and_rejects_unobserved_grants(self):
        code = "M Many\nX Fetch int ! db.read:Items\n"
        code += "".join(f"F M{i:02} int = (Fetch)\n" for i in range(30))
        self.file.write_text(code, encoding="utf-8")
        result, info, invalid, back, invalid_after_back = self.session(
            {"op":"schema"}, {"op":"method_effects","method":"M29"},
            {"op":"allow_effects","effects":["db.read:Items","db.write:Items"]},
            {"op":"back"}, {"op":"allow_effects","effects":["db.read:Items"]})
        method = next(o for o in result["schema"]["oneOf"] if "method" in o["properties"])
        self.assertNotIn("enum", method["properties"]["method"])
        self.assertEqual(info["effects"], ["db.read:Items"])
        self.assertIn("error", invalid)
        self.assertTrue(back["ready"])
        self.assertIn("error", invalid_after_back)
        self.assertEqual(self.file.read_text(), code)

    def test_named_inspect_and_allow_are_checked_on_the_whole_module(self):
        inspect = {"op":"method_effects","method":"Refund"}
        policy = {"op":"allow_effects","effects":["db.read:Orders"]}
        before, info, invalid, ok = self.session(policy, inspect, policy,
            {"op":"allow_effects","effects":["http.send:Payments","db.read:Orders"]})
        self.assertIn("unavailable", before["error"])
        self.assertEqual(info["witnesses"]["http.send:Payments"], ["Refund","Submit","PostRefund"])
        self.assertIn("forbids http.send:Payments", invalid["error"])
        self.assertEqual(ok["allowed"], ["db.read:Orders","http.send:Payments"])

    def build_consumer(self, program, extra_files=()):
        targets = escape(str(ROOT / "build/AISharp.targets"))
        (self.work / "global.json").write_bytes((ROOT / "global.json").read_bytes())
        self.project = self.work / "Consumer.csproj"
        self.project.write_text(f'''<Project Sdk="Microsoft.NET.Sdk">
          <PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework>
          <ImplicitUsings>enable</ImplicitUsings><AISharpSource>Module.ais</AISharpSource></PropertyGroup>
          <Import Project="{targets}" /></Project>''', encoding="utf-8")
        (self.work / "Program.cs").write_text(program, encoding="utf-8")
        for path in extra_files:
            (self.work / path.name).write_bytes(path.read_bytes())
        return self.build_and_run()

    def build_and_run(self, *options):
        run("dotnet", "build", self.project, *SDK_OPTIONS, *options, cwd=self.work)
        return run("dotnet", self.work / "bin/Debug/net10.0/Consumer.dll", cwd=self.work).stdout.splitlines()

    def test_rebuild_tracks_selected_module_and_requires_a_source(self):
        self.file.write_text("M Test\nF Value int = 1\n", encoding="utf-8")
        other = self.work / "Other module.ais"
        other.write_text("M Test\nF Value int = 2\n", encoding="utf-8")
        os.utime(other, (1_700_000_000, 1_700_000_000))
        program = "Console.WriteLine(new AISharp.Generated.Test.Api().Value());"
        self.assertEqual(self.build_consumer(program), ["1"])
        self.assertEqual(self.build_and_run(f"-p:AISharpSource={other.name}"), ["2"])
        failed = run("dotnet", "build", self.project, *SDK_OPTIONS, "-p:AISharpSource=", ok=False, cwd=self.work)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("Set AISharpSource", failed.stdout + failed.stderr)

    def test_csharp_host_and_rebuild_after_edit(self):
        program = (ROOT / "samples/Refunds/Program.cs").read_text(encoding="utf-8")
        expected = ["PostRefund(id=7, timeout=30)", "refund(7) = True", "refund(8) = False"]
        self.assertEqual(self.build_consumer(program), expected)
        revision = query("ast", self.file, "Submit")["revision"]
        query("edit", self.file, "Submit", "/args/1", revision, "45")
        self.assertEqual(self.build_and_run(), ["PostRefund(id=7, timeout=45)", *expected[1:]])
        self.file.write_text(self.file.read_text(encoding="utf-8").replace(
            "allow db.read:Orders http.send:Payments", "allow db.read:Orders"), encoding="utf-8")
        failed = run("dotnet", "build", self.project, *SDK_OPTIONS, ok=False, cwd=self.work)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("module forbids http.send:Payments", failed.stdout + failed.stderr)

    def test_refunds_csharp_baseline(self):
        self.assertEqual(self.build_consumer("""
using A = AISharp.Generated.Refunds;
using B = Baseline.Refunds;
var a = new Host(); var b = new Host();
foreach (var id in new[] { 7, 8, 9 }) {
    if (new A.Api(a).Refund(id) != new B.Api(b).Refund(id)) throw new Exception();
}
if (!a.Calls.SequenceEqual(b.Calls)) throw new Exception();
Console.WriteLine("OK");
sealed class Host : A.IHost, B.IHost {
    public List<(int,int)> Calls { get; } = [];
    A.Order A.IHost.ReadOrder(int id) => new(id, id != 8);
    B.Order B.IHost.ReadOrder(int id) => new(id, id != 8);
    public bool PostRefund(int id, int timeout) { Calls.Add((id, timeout)); return id == 7; }
}
""", [ROOT / "benchmarks/Refunds.cs"]), ["OK"])

    def test_pricing_csharp_baseline(self):
        self.file.write_bytes((ROOT / "benchmarks/Pricing.ais").read_bytes())
        self.assertEqual(self.build_consumer("""
using A = AISharp.Generated.Pricing;
using B = Baseline.Pricing;
var a = new A.Api(); var b = new B.Api();
foreach (var x in new[] { -1m, 0m, 0.25m, 99.99m, 100m, 111.1m }) {
    if (a.Discount(x) != b.Discount(x) || a.Total(new(x, 1.5m)) != b.Total(new(x, 1.5m)))
        throw new Exception();
}
Console.WriteLine("OK");
""", [ROOT / "benchmarks/Pricing.cs"]), ["OK"])

    def test_compiled_literals_records_recursion_and_short_circuit(self):
        self.file.write_text(r'''M Test
R Box int class
F Make Box int x = (Box x)
F Loop int int i = (if (<= i 0) 0 (+ 1 (Loop (- i 1))))
F Hello string = "hi\n# ok"
F test bool = (&& false (== (/ 1 0) 0))
F Overflow int = (+ 2147483647 1)
''', encoding="utf-8")
        self.assertEqual(self.build_consumer(r'''
var api = new AISharp.Generated.Test.Api();
if (api.Make(3).@class != 3 || api.Loop(5) != 5 || api.Hello() != "hi\n# ok" || api.test())
    throw new Exception();
try { api.Overflow(); throw new Exception("expected overflow"); } catch (OverflowException) { }
Console.WriteLine("OK");
'''), ["OK"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
