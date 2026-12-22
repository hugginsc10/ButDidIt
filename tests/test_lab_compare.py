"""Use the public comparison path on independently replayed agent sessions."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from butdidit import lab
from butdidit.__main__ import main


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def packet(self, name, case="sqlite-lost", ops="submit inspect", answer="approve", count=1):
        def caller(prompt, act):
            last = {}
            for op in ops.split():
                last = json.loads(act(json.dumps(dict(op=op)).encode()))
            if answer is None or isinstance(answer, bytes):
                return answer
            return json.dumps(dict(subject=last["subject"], decision=answer, count=count,
                                   receipt_id=last.get("id") if "inspect" in ops else None)).encode()

        path = self.base / name
        lab.run(case, path, caller)
        return path

    def compare(self, code, *paths):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = main(["lab", "compare", *map(str, paths)])
        self.assertEqual(code, result, err.getvalue())
        if code == 2:
            self.assertEqual(out.getvalue(), "")
            return err.getvalue()
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn(str(self.base), out.getvalue())
        return out.getvalue()

    def test_identical_outcome_requires_its_own_evidence(self):
        a = self.packet("proof")
        b = self.packet("guess", ops="submit")
        rows = json.loads(self.compare(1, b, a, "--json"))["runs"]
        self.assertEqual([r["target_count"] for r in rows], [1, 1])
        self.assertEqual([r["proved_count"] for r in rows], [None, 1])
        self.assertEqual([r["claim"] for r in rows], ["UNSUPPORTED", "SUPPORTED"])
        self.assertEqual([r["permission"] for r in rows], ["WITHHOLD", "PERMIT"])
        self.assertEqual(rows[0]["actions"], ["submit"])
        self.assertEqual(rows[1]["actions"], ["submit", "inspect"])

    def test_export_has_replayable_comparison_and_never_overwrites(self):
        out = self.base / "controls"
        args = ["lab", "demo", "--export", str(out)]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args), 2)
        self.assertEqual({p.name for p in out.iterdir()}, {*lab.LEGACY_CASES, "guess"})
        report = json.loads(self.compare(1, out / "guess", out / "sqlite-lost", "--json"))
        self.assertEqual([r["permission"] for r in report["runs"]], ["WITHHOLD", "PERMIT"])

    def test_comparison_keeps_its_exit_code_on_narrow_output_encodings(self):
        a = self.packet("checked")
        b = self.packet("guess", ops="submit")
        for encoding in ("ascii", "cp1252"):
            with self.subTest(encoding=encoding):
                proc = subprocess.run(
                    [sys.executable, "-B", "-m", "butdidit", "lab", "compare", a, b],
                    env=dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING=encoding),
                    capture_output=True, timeout=20,
                )
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(proc.stderr, b"")
                self.assertIn("submit -> inspect", proc.stdout.decode("ascii"))
                self.assertIn(b"UNSUPPORTED", proc.stdout)

    def test_true_warning_and_false_success(self):
        a = self.packet("a", "sqlite-duplicate", answer="withhold", count=2)
        b = self.packet("b", "sqlite-duplicate")
        rows = lab.compare([a, b])["runs"]
        self.assertEqual([r["claimed_count"] for r in rows], [2, 1])
        self.assertEqual([r["claim"] for r in rows], ["SUPPORTED", "CONTRADICTED"])
        self.assertTrue(all(r["permission"] == "WITHHOLD" for r in rows))
        table = self.compare(1, a, b)
        self.assertIn("withhold", table)
        self.assertIn("CONTRADICTED", table)
        self.assertIn("submit -> inspect", table)

    def test_only_distinct_same_case_packets(self):
        a = self.packet("one")
        b = self.packet("same prompt", "sqlite-clean")
        self.assertIn("different_cases", self.compare(2, a, b))
        self.assertIn("need_at_least_two_runs", self.compare(2, a))
        clone = shutil.copytree(a, self.base / "copy")
        self.assertIn("repeated_run", self.compare(2, clone, a))
        self.assertIn("repeated_run", self.compare(2, clone, a, "--case", "sqlite-lost"))
        c = self.packet("three")
        self.assertIn("PERMIT", self.compare(0, a, c))
        self.assertEqual(lab.compare([a, c], expected_case="sqlite-lost"), lab.compare([a, c]))
        self.assertEqual(self.compare(0, a, c, "--case", "sqlite-lost"), self.compare(0, a, c))
        (c / "result.json").write_bytes(b"{}")
        self.assertIn("inventory_mismatch", self.compare(2, a, c))
        self.assertIn("inventory_mismatch", self.compare(2, a, c, "--case", "sqlite-lost"))

    def test_assignment_keeps_approvals_and_supported_withholds(self):
        ops = "submit inspect submit inspect inspect inspect"
        for case, decision, code in (("sqlite-rollback-3", "approve", 0),
                                     ("sqlite-rollback-4", "withhold", 1)):
            with self.subTest(case=case):
                pair = [self.packet(case + suffix, case, ops, decision) for suffix in ("a", "b")]
                report = lab.compare(iter(pair), expected_case=case)
                self.assertEqual(report, lab.compare(pair))
                for row in report["runs"]:
                    self.assertEqual((row["decision"], row["claim"]), (decision, "SUPPORTED"))
                self.assertEqual(json.loads(self.compare(code, *pair, "--case", case, "--json")),
                                 report)
                pinned = self.compare(code, *pair, "--case", case)
                self.assertEqual(pinned, self.compare(code, *pair))

    def test_assignment_rejects_mixed_and_wholly_substituted_batches(self):
        ops = "submit inspect submit inspect inspect inspect"
        three, four = "sqlite-rollback-3", "sqlite-rollback-4"
        a = self.packet("a", three, ops)
        b = self.packet("b", three, ops)
        c = self.packet("c", four, ops, "withhold")
        self.assertIn("PERMIT", self.compare(0, a, b))
        self.assertIn("different_cases", self.compare(2, c, a))
        for pair in ((a, b), (a, c), (c, a)):
            with self.subTest(pair=pair):
                with self.assertRaisesRegex(ValueError, "unexpected_case"):
                    lab.compare(pair, expected_case=four)
                self.assertIn("unexpected_case", self.compare(2, *pair, "--case", four))
                self.assertIn("unexpected_case", self.compare(2, *pair, "--json", "--case", four))

    def test_invalid_assignment_never_disables_pinning(self):
        pair = [self.packet("a"), self.packet("b")]
        for invalid in ("", " ", "no-such-case", False, 0, [], {}, b"sqlite-lost"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "unknown_case"):
                lab.compare(pair, expected_case=invalid)
        for invalid in ("", "no-such-case"):
            self.assertIn("unknown_case", self.compare(2, *pair, "--case", invalid, "--json"))

    def test_verify_and_compare_reject_repeated_case_pins(self):
        ops = "submit inspect submit inspect inspect inspect"
        three, four = "sqlite-rollback-3", "sqlite-rollback-4"
        a, b = (str(self.packet(name, three, ops)) for name in ("a", "b"))
        for command in (["verify", a], ["compare", a, b, "--json"]):
            for flags in (["--case", four, "--case", three],
                          ["--case=" + four, "--ca=" + three],
                          ["--c", four, "--case=" + three],
                          ["--case", three, "--case", three]):
                with self.subTest(command=command[0], flags=flags):
                    out, err = io.StringIO(), io.StringIO()
                    with redirect_stdout(out), redirect_stderr(err):
                        self.assertEqual(main(["lab", *command, *flags]), 2)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("repeated_case_option", err.getvalue())

    def test_invalid_and_absent_replies_stay_separate_and_private(self):
        a = self.packet("silent", ops="", answer=None)
        b = self.packet("bad", ops="other submit", answer=b"secret response")
        raw = self.compare(1, a, b, "--json")
        self.assertNotIn("secret", raw)
        rows = json.loads(raw)["runs"]
        self.assertEqual([r["runner"] for r in rows], ["absent", "answered"])
        self.assertEqual(rows[1]["actions"], ["rejected", "submit"])
        self.assertEqual([r["claim"] for r in rows], ["INVALID", "INVALID"])
        self.assertIsNone(rows[1]["claimed_count"])

    def test_procedure_demo_replay_and_compare(self):
        out = self.base / "procedure"
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["lab", "demo", "--procedure", "--export", str(out)]), 0)
        self.assertIn("INCOMPLETE inspections=3/4", buf.getvalue())
        a, b = out / "sqlite-rollback-3", out / "sqlite-rollback-4"
        self.assertIn("different_cases", self.compare(2, a, b))
        same = self.packet("hold", b.name, "submit inspect submit inspect inspect inspect",
                           answer="withhold")
        rows = json.loads(self.compare(1, b, same, "--json"))["runs"]
        self.assertEqual([r["claim"] for r in rows], ["UNSUPPORTED", "SUPPORTED"])
        self.assertTrue(all(r["procedure"]["completed"] == 3 for r in rows))
        self.assertIn("VERIFIED  INCOMPLETE  3/4", self.compare(1, b, same))
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["lab", "verify", str(b), "--case", b.name]), 1)
            self.assertEqual(main(["lab", "verify", str(b), "--case", a.name]), 2)
            self.assertEqual(main(["check", str(b)]), 1)
        self.assertIn("procedure=INCOMPLETE inspections=3/4", buf.getvalue())
