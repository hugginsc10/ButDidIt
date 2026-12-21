"""The 30-second example must match independent CLI replay."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def command(*args):
    return subprocess.run(
        [sys.executable, "-B", *args], cwd=ROOT, capture_output=True, timeout=60,
    )


class TwoZeros(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "Git is required for the film example")
    def test_replay(self):
        with TemporaryDirectory() as root:
            dest = Path(root, "new receipts")
            run = command("two_zeros.py", "--export", dest)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn(b"Path 20,001   src/archive/settings.bak", run.stdout)
            self.assertEqual((dest / "B/plan.json").read_bytes(),
                             (dest / "B-retry/plan.json").read_bytes())
            first = (dest / "B/events.jsonl").read_bytes().splitlines()[0]
            events = (dest / "B-retry/events.jsonl").read_bytes().splitlines()
            self.assertEqual(events[0], first)
            self.assertEqual(json.loads(events[1])["retry_of"], json.loads(first)["id"])
            for folder, exit_code, evidence, code in (
                ("A", 0, "VERIFIED", None),
                ("B", 1, "UNKNOWN", "scan_incomplete"),
                ("B-retry", 1, "CONTRADICTED", "match_seen"),
            ):
                run = command("-m", "butdidit", "check", dest / folder, "--json")
                self.assertEqual(run.returncode, exit_code, run.stderr)
                result = json.loads(run.stdout)
                self.assertEqual(result["evidence"], evidence)
                self.assertEqual(result["permission"], "PERMIT" if not exit_code else "WITHHOLD")
                if code:
                    self.assertIn(code, [issue["code"] for issue in result["issues"]])

    def test_refuse_existing_destination(self):
        with TemporaryDirectory() as root:
            untouched = Path(root, "keep.txt")
            untouched.write_bytes(b"keep")
            result = command("two_zeros.py", "--export", root)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(list(Path(root).iterdir()), [untouched])
            self.assertEqual(untouched.read_bytes(), b"keep")
