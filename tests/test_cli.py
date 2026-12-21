import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from butdidit import CASE_IDS
from butdidit.__main__ import main


def machine(*args):
    output = io.StringIO()
    with redirect_stdout(output):
        code = main([*map(str, args), "--json"])
    return code, json.loads(output.getvalue())


class CommandTests(unittest.TestCase):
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
