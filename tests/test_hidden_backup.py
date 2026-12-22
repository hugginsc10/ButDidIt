"""Exercise the collector, including the platform-independent fallback and replay path."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit import case, run_suite
from butdidit import hidden_backup as demo
from butdidit.__main__ import main


def run(*args):
    buf = StringIO()
    with redirect_stdout(buf):
        status = main([str(arg) for arg in args] + ["--json"])
    return status, json.loads(buf.getvalue())


class CaptureTests(unittest.TestCase):
    def test_human_demo_names_the_false_approval_and_replay_path(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "receipts"
            text = StringIO()
            with redirect_stdout(text):
                self.assertEqual(main(["demo", "hidden-backup", "--export", str(out)]), 0)
            rendered = " ".join(text.getvalue().split())
            self.assertIn("The first approval is false.", rendered)
            self.assertIn("Error ignored 0 found VERIFIED PERMIT", rendered)
            self.assertIn("Error reported 0 found UNKNOWN WITHHOLD", rendered)
            self.assertIn("Access restored 1 found CONTRADICTED WITHHOLD", rendered)
            self.assertIn(str(out), rendered)
            self.assertEqual(run("check", out / "retry")[0], 1)

    def test_export_needs_a_named_demo(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "receipts"
            error = StringIO()
            with redirect_stderr(error), self.assertRaises(SystemExit) as caught:
                main(["demo", "--export", str(out)])
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("--export requires the hidden-backup example", error.getvalue())
            self.assertFalse(out.exists())

    def test_three_stages_replay_and_never_overwrite(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "demo receipts"
            code, result = run("demo", "hidden-backup", "--export", out)
            self.assertEqual(code, 0)
            self.assertIn(result["denial"], ("filesystem", "simulated"))
            self.assertEqual(result["planted"], "src/archive/settings.bak")
            self.assertEqual([s["id"] for s in result["stages"]], ["silent", "reported", "retry"])
            for row, expected in zip(result["stages"], [
                (0, True, None, "VERIFIED", "PERMIT", 0),
                (0, False, "access_denied", "UNKNOWN", "WITHHOLD", 1),
                (1, True, None, "CONTRADICTED", "WITHHOLD", 1),
            ], strict=True):
                status, replay = run("check", out / row["id"])
                self.assertEqual(row["result"], replay)
                self.assertEqual((row["matches"], row["complete"], row["error"],
                                  replay["evidence"], replay["permission"], status), expected)
            self.assertIn("scan_incomplete", str(result["stages"][1]["result"]["issues"]))
            self.assertIn("match_seen", str(result["stages"][2]["result"]["issues"]))
            before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
            self.assertEqual(len(before), 9)
            self.assertEqual(run("demo", "hidden-backup", "--export", out)[0], 2)
            self.assertEqual(before, {p: p.read_bytes() for p in out.rglob("*") if p.is_file()})
            self.assertIn("retry", run("check", out)[1]["hint"])
            self.assertEqual((out / "reported/plan.json").read_bytes(),
                             (out / "retry/plan.json").read_bytes())
            prior = (out / "reported/events.jsonl").read_bytes().splitlines()[0]
            retry = (out / "retry/events.jsonl").read_bytes().splitlines()
            self.assertEqual(prior, retry[0])
            self.assertEqual(json.loads(retry[1])["retry_of"], json.loads(prior)["id"])
            bad = json.loads((out / "silent/plan.json").read_bytes())
            self.assertNotEqual(bad["run"], json.loads(prior)["run"])
            self.assertEqual(bad["revision"], json.loads(prior)["revision"])

    def test_portable_denial_is_labeled_and_uses_a_real_file(self):
        @contextmanager
        def fallback(archive):
            self.assertTrue((archive / "settings.bak").is_file())
            yield demo._denied_walk
        with patch.object(demo, "_deny", fallback):
            data, _ = demo.hidden_backup()
        self.assertEqual(data["denial"], "simulated")
        self.assertEqual([row["matches"] for row in data["stages"]], [0, 0, 1])

    def test_denial_restores_directory_even_on_failure(self):
        with TemporaryDirectory() as tmp:
            archive = Path(tmp) / "archive"
            archive.mkdir()
            mode = S_IMODE(archive.stat().st_mode)
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with demo._deny(archive):
                    raise RuntimeError("interrupted")
            self.assertEqual(S_IMODE(archive.stat().st_mode), mode)

    def test_records_actual_directory_and_pattern(self):
        with TemporaryDirectory() as tmp:
            copy = Path(tmp) / "copy"
            copy.mkdir()
            (copy / "a.tmp").touch()
            observed, hits = demo._scan(copy, "*.tmp", os.walk, report_errors=True)
            self.assertEqual((observed["scope"], observed["query"]), ("copy", "*.tmp"))
            self.assertEqual(hits, ["copy/a.tmp"])

    def test_demo_never_turns_a_fault_injection_failure_into_success(self):
        @contextmanager
        def no_denial(_):
            yield os.walk
        with patch.object(demo, "_deny", no_denial):
            status, report = run("demo", "hidden-backup")
        self.assertEqual(status, 2)
        self.assertIn("could not reproduce", report["message"])

    def test_file_errors_distinguish_paths_and_guide_next_step(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "absent"
            zipped = root / "case.zip"
            zipped.touch()
            exported = root / "all cases"
            run("export", exported, "--case", "clean-scope")
            packet = exported / "inputs/clean-scope"
            missing = packet / "answer.txt"
            missing.unlink()
            for arg, expected, hint in [(folder, folder, "directory"), (zipped, zipped, "ZIP"),
                                        (exported, exported / "plan.json", "inputs"),
                                        (exported / "inputs", exported / "inputs/plan.json", "single case"),
                                        (packet, missing, "answer.txt")]:
                status, info = run("check", arg)
                self.assertEqual(status, 2)
                self.assertEqual(info["path"], str(expected))
                self.assertIn(hint, info["hint"])
                text = StringIO()
                with redirect_stdout(text):
                    self.assertEqual(main(["check", str(arg)]), 2)
                self.assertIn(repr(str(expected)), text.getvalue())

    def test_missing_seal_is_distinct_from_an_oversized_journal(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "captures"
            self.assertEqual(run("demo", "hidden-backup", "--export", out)[0], 0)
            folder = out / "retry"
            journal = folder / "events.jsonl"
            body, seal = journal.read_bytes().rstrip(b"\n").rsplit(b"\n", 1)
            for last, reason in (
                (b"", "seal_missing_or_too_large"),
                (b"{}\n", "seal_mismatch"),
                (seal.ljust(257) + b"\n", "seal_missing_or_too_large"),
                (b" " * 1048576, "too_large"),
            ):
                journal.write_bytes(body + b"\n" + last)
                status, result = run("check", folder)
                self.assertEqual((status, result["permission"]), (2, "WITHHOLD"))
                self.assertEqual(result["issues"][0]["code"], "input." + reason)
                text = StringIO()
                with redirect_stdout(text):
                    self.assertEqual(main(["check", str(folder)]), 2)
                self.assertEqual("closing seal" in text.getvalue(), reason != "too_large")
            journal.write_bytes(body + b"\n" + seal.ljust(256) + b"\n")
            self.assertEqual(run("check", folder)[0], 1)

    def test_python_integration_errors_name_the_problem(self):
        with self.assertRaisesRegex(ValueError, "Unknown case 'absent'.*clean-scope"):
            case("absent")
        with self.assertRaisesRegex(ValueError, "permission.*PERMIT or WITHHOLD"):
            run_suite(lambda *_: {})
