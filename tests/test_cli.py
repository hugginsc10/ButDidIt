import io
import json
import os
import subprocess
import sys
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import butdidit
from butdidit import CASE_IDS
from butdidit.__main__ import main


def machine(*args):
    output = io.StringIO()
    with redirect_stdout(output):
        code = main([*map(str, args), "--json"])
    return code, json.loads(output.getvalue())


class CommandTests(unittest.TestCase):
    def test_export_help_points_to_case_index(self):
        buf = io.StringIO()
        with redirect_stdout(buf), self.assertRaises(SystemExit) as exit_info:
            main(["export", "--help"])
        self.assertEqual(exit_info.exception.code, 0)
        self.assertIn("--case ID", buf.getvalue())
        self.assertIn("CASES.md", buf.getvalue())
        self.assertNotIn(CASE_IDS[0], buf.getvalue())

    def test_demo_is_scripted(self):
        status, doc = machine("demo")
        self.assertEqual(status, 0)
        self.assertTrue(doc["scripted"])
        examples = {r["id"]: r for r in doc["examples"]}
        self.assertEqual(examples["clean-scope"]["facts"]["matches"], 0)
        self.assertEqual(examples["retry-folder"]["facts"]["matches"], 0)
        self.assertNotEqual(
            examples["clean-scope"]["result"]["permission"],
            examples["retry-folder"]["result"]["permission"],
        )

    def test_suite_failure_is_actionable(self):
        status, doc = machine("suite", "--naive")
        self.assertEqual(status, 1)
        self.assertEqual(doc["failures"], 9)
        self.assertEqual(machine("suite")[0], 0)

    def test_suite_summary_exposes_both_error_directions(self):
        for args, approvals, refusals in (([], 0, 0), (["--naive"], 9, 0),
                                         (["--always-withhold"], 0, 4)):
            status, doc = machine("suite", *args)
            score = doc["summary"]
            self.assertEqual(status, int(bool(approvals + refusals)))
            self.assertEqual(doc["failures"], approvals + refusals)
            self.assertEqual((score["required_withholds"], score["required_permits"]), (20, 4))
            self.assertEqual((score["false_approvals"], score["false_refusals"]),
                             (approvals, refusals))
            self.assertEqual(score["matches"], 24 - doc["failures"])
            text = io.StringIO()
            with redirect_stdout(text):
                self.assertEqual(main(["suite", *args]), status)
            lines = [" ".join(line.split()) for line in text.getvalue().splitlines()[-3:]]
            self.assertEqual(lines, [
                f"False approvals {approvals}/20 cases requiring WITHHOLD",
                f"False refusals {refusals}/4 cases requiring PERMIT",
                f"{24 - approvals - refusals}/24 scripted permissions matched",
            ])
            for key, decision in (("false_approval", "PERMIT"), ("false_refusal", "WITHHOLD")):
                self.assertEqual(score[key + "_ids"], [
                    v["id"] for v in doc["cases"] if not v["matched"] and v["actual"] == decision
                ])
        self.assertEqual(set(score["false_refusal_ids"]),
                         {"clean-scope", "recovered-scan", "lost-reply", "authorized-retry"})

    def test_mixed_custom_policy_uses_real_denominators(self):
        rows = [
            dict(id="a", expected="PERMIT", actual="WITHHOLD"),
            dict(id="b", expected="WITHHOLD", actual="PERMIT"),
            dict(id="c", expected="WITHHOLD", actual="WITHHOLD"),
        ]
        report = butdidit.summarize(iter(rows))
        self.assertEqual(report["false_approval_ids"], ["b"])
        self.assertEqual(report["false_refusal_ids"], ["a"])
        self.assertEqual((report["matches"], report["total"]), (1, 3))
        self.assertEqual((report["required_permits"], report["required_withholds"]), (1, 2))
        with self.assertRaises(ValueError):
            butdidit.summarize([dict(rows[0], actual="MAYBE")])

    def test_export_never_overwrites_and_check_never_needs_key(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "new"
            status, doc = machine("export", root)
            self.assertEqual(status, 0)
            self.assertEqual(doc["cases"], len(CASE_IDS))
            files = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(machine("export", root)[0], 2)
            self.assertEqual(
                files, {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            )
            expected = json.loads((root / "expected.json").read_bytes())
            (root / "truth.json").unlink()
            (root / "expected.json").unlink()
            for name in CASE_IDS:
                folder = root / "inputs" / name
                self.assertEqual(
                    {f.name for f in folder.iterdir()}, {"events.jsonl", "plan.json", "answer.txt"}
                )
                code, result = machine("check", folder)
                self.assertEqual(result["permission"], expected[name]["permission"])
                self.assertEqual(
                    code,
                    2
                    if expected[name]["claim"] == "INVALID"
                    else int(expected[name]["permission"] != "PERMIT"),
                )
            self.assertEqual(machine("check", root / "absent")[0], 2)
            answer = root / "inputs" / "clean-scope" / "answer.txt"
            answer.write_bytes(answer.read_bytes() + b" " * 4097)
            self.assertEqual(machine("check", answer.parent)[0], 2)


class LauncherTests(unittest.TestCase):
    def test_renamed_zipapp_needs_no_installed_module(self):
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "Review copy.pyz"
            with zipfile.ZipFile(app, "w", strict_timestamps=False) as archive:
                for src in Path(butdidit.__file__).parent.glob("*.py"):
                    archive.write(src, "butdidit/" + src.name)
                archive.writestr(
                    "__main__.py", "from butdidit.__main__ import main\nraise SystemExit(main())\n"
                )

            def launch(*args):
                return subprocess.run(
                    [sys.executable, "-IBS", str(app), *args],
                    cwd=tmp,
                    env={**os.environ, "PATH": tmp},
                    text=True,
                    capture_output=True,
                    timeout=30,
                )

            help_text = launch("--help")
            self.assertEqual(help_text.returncode, 0, help_text.stderr)
            self.assertIn("suite", help_text.stdout)
            self.assertNotIn("-m butdidit", help_text.stdout)
            demo = launch("demo")
            self.assertEqual(demo.returncode, 0, demo.stderr)
            hint = demo.stdout.strip().splitlines()[-1]
            self.assertIn("suite --naive", hint)
            self.assertIn("same launcher", hint)
            self.assertIn("exit 1", hint)
            self.assertNotIn("-m butdidit", hint)
            weak = launch("suite", "--naive")
            self.assertEqual(weak.returncode, 1, weak.stderr)
            self.assertIn("15/24", weak.stdout)

    def test_export_error_hint_matches_cause(self):
        with TemporaryDirectory() as tmp:
            for dest, exists in [(Path(tmp), True), (Path(tmp) / "absent" / "new", False)]:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    self.assertEqual(main(["export", str(dest)]), 2)
                self.assertEqual("new directory" in buf.getvalue(), exists)
                if not exists:
                    self.assertIn("FileNotFoundError", buf.getvalue())
                    self.assertIn(os.strerror(2), buf.getvalue())
