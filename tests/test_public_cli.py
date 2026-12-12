"""Public CLI and local package smoke tests. No remote package feed is needed."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

if __package__:
    from .test_mvp import ROOT, SAMPLE, SDK_OPTIONS, cli, query, run
else:
    from test_mvp import ROOT, SAMPLE, SDK_OPTIONS, cli, query, run

PROJECT = ROOT / "src/AISharp/AISharp.csproj"


class PublicCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run("dotnet", "build", PROJECT, *SDK_OPTIONS)

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="aisharp smoke ")
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.file = self.work / "Example module.ais"

    def test_preview_matches_real_edit_and_leaves_source_untouched(self):
        original = SAMPLE.read_bytes()
        self.file.write_bytes(original)
        args = ["Refund", "http.send:Payments", "timeout"]
        plan = query("preview", self.file, *args, "30", "45")
        self.assertEqual(plan["revision"], query("ast", self.file, "Submit")["revision"])
        self.assertEqual(plan["sites"], [["Refund", "Submit", "PostRefund"]])
        self.assertEqual(plan["would_update"], 1)
        self.assertEqual(plan["added_effects"], [])
        self.assertEqual(plan["removed_effects"], [])
        self.assertEqual(query("preview", self.file, *args, "15", "45")["would_update"], 0)
        self.assertEqual(self.file.read_bytes(), original)
        query("edit", self.file, "Submit", "/args/1", plan["revision"], "45")
        self.assertEqual(self.file.read_bytes(), original.replace(b"id 30)", b"id 45)"))

    def test_preview_detects_effect_changes_and_validates_the_whole_module(self):
        source = ("M Worker\nX Send int int delay ! http.send:Mail\nX Load int ! db.read:Queue\n"
                  "F Entry int = (Run)\nF Run int = (Send 3)\n")
        args = ["preview", self.file, "Entry", "http.send:Mail", "delay", "3"]
        self.file.write_text(source, encoding="utf-8")
        self.assertEqual(query(*args, "(Load)")["added_effects"], ["db.read:Queue"])
        self.assertIn("expected int", cli(*args, "false", ok=False).stderr)
        self.file.write_text(source + "allow http.send:Mail\n", encoding="utf-8")
        original = self.file.read_bytes()
        failed = cli(*args, "(Load)", ok=False)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("forbids db.read:Queue", failed.stderr)
        self.assertEqual(self.file.read_bytes(), original)

    def test_preview_reports_shared_and_unknown_sites(self):
        source = ("M Worker\nX Send int int delay ! http.send:Mail\nX Unknown int int delay\n"
                  "F Run int = (Send 3)\nF Entry int = (+ (Run) (Unknown 3))\nF Outside int = (Run)\n")
        self.file.write_text(source, encoding="utf-8")
        plan = query("preview", self.file, "Entry", "http.send:Mail", "delay", "3", "9")
        self.assertEqual(plan["would_update"], 0)
        self.assertEqual(plan["shared"][0]["outside"], "Outside")
        self.assertEqual(plan["uncertain"][0]["callee"], "Unknown")
        self.assertEqual(self.file.read_text(encoding="utf-8"), source)

    def test_pack_install_and_demo_outside_checkout(self):
        feed, tools = self.work / "feed", self.work / "tools"
        run("dotnet", "pack", PROJECT, "-c", "Release", "--output", feed, *SDK_OPTIONS)
        package, = feed.glob("*.nupkg")
        with ZipFile(package) as archive:
            meta = ET.fromstring(archive.read("AISharp.Cli.nuspec"))
            version = meta.findtext(".//{*}version")
            self.assertEqual(meta.findtext(".//{*}license"), "Apache-2.0")
            self.assertEqual(archive.read("LICENSE"), (ROOT / "LICENSE").read_bytes())
            self.assertIn("CLI.md", archive.namelist())
            # Source Link embeds JSON, so Windows paths can have escaped backslashes.
            roots = {str(ROOT), ROOT.as_posix(), json.dumps(str(ROOT), ensure_ascii=False)[1:-1]}
            for name in archive.namelist():
                if name.endswith((".dll", ".pdb")):
                    data = archive.read(name)
                    self.assertFalse(any(path.encode("utf-8") in data for path in roots),
                                     f"Checkout path embedded in {name}")
                if name.endswith("/AISharp.dll"):
                    self.assertIn(b"/_/src/AISharp/", archive.read(name))
        (self.work / "global.json").write_bytes((ROOT / "global.json").read_bytes())
        env = dict(os.environ, NUGET_PACKAGES=str(self.work / "nuget"),
                   DOTNET_CLI_HOME=str(self.work / "home"), DOTNET_CLI_TELEMETRY_OPTOUT="1",
                   DOTNET_GENERATE_ASPNET_CERTIFICATE="false", DOTNET_NOLOGO="1")
        subprocess.run(["dotnet", "tool", "install", "AISharp.Cli", "--version", version,
                        "--tool-path", tools, "--source", feed, "--no-http-cache"],
                       cwd=self.work, env=env, timeout=90, check=True, stdout=subprocess.PIPE)
        tool = tools / ("aisharp.exe" if os.name == "nt" else "aisharp")
        self.assertEqual(run(tool, "--version", cwd=self.work).stdout.strip(), version)
        output = run(tool, "demo", cwd=self.work).stdout
        self.assertIn("Refund -> Submit -> PostRefund", output)
        self.assertIn("timeout 30 -> 45", output)
        self.assertIn("expected int, got bool", output)
        self.assertEqual(json.loads(run(tool, "check", SAMPLE, cwd=self.work).stdout)["module"], "Refunds")


if __name__ == "__main__":
    unittest.main()
