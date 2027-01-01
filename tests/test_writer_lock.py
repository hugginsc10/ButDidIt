"""Real SQLite reservations on disposable files, plus fail-closed and packaging checks."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import indent
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from butdidit import contention, overlap, writer_lock
from butdidit.writer_cli import kit_files

ROOT = Path(__file__).resolve().parents[1]
READ_ONLY = """row = db.execute("SELECT payload FROM deliveries WHERE business_key=?", (key,)).fetchone()
if row and row[0] != payload:
    return "CONFLICT"
"""
RESERVE = """with db:
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT payload FROM deliveries WHERE business_key=?", (key,)).fetchone()
    db.rollback()
    if row[0] != payload:
        return "CONFLICT"
"""


class WriterLock(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="writer lock # ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.script = self.folder / "trusted writer.py"

    def write(self, source):
        self.script.write_text("def write(db, key, payload):\n" + indent(source, "    ") + "\n",
                               encoding="utf-8")
        return self.script

    def check(self, body, **kw):
        return writer_lock.check_writer_lock(self.write(body), **kw)

    def cli(self, *args, code=0, cwd=ROOT):
        p = subprocess.run([sys.executable, "-BS", *args], cwd=cwd, capture_output=True,
                           timeout=90, encoding="utf-8")
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertNotIn("private_text", p.stdout + p.stderr)
        return p.stdout

    def test_reader_only_function_passes_this_check_but_cannot_insert(self):
        report = self.check(READ_ONLY)
        self.assertEqual(report["mode"], "writer_lock")
        self.assertEqual((report["status"], report["reason"]), ("PASS", "matched"))
        self.assertEqual((report["busy_timeout_ms"], report["deadline_ms"], report["journal"]),
                         (50, 3000, "DELETE"))
        self.assertEqual(len(report["steps"]), 12)
        for i, step in enumerate(report["steps"]):
            expected = "RETURN" if i % 6 < 3 else "CONFLICT"
            self.assertEqual(step["lock"], "free" if i < 6 else "writer")
            self.assertEqual(step["case"], ("same_" if i % 6 < 3 else "changed_") +
                             ("empty", "binary", "long")[i % 3])
            self.assertEqual((step["expected"], step["reply"]), (expected, expected))
            self.assertTrue(step["lock_verified"])
            self.assertEqual(step["row_ids"], [1, 2, 3])
            self.assertTrue(step["unchanged"])
            self.assertFalse(step["open_transaction"])
            self.assertNotIn("events", step)
        self.assertNotEqual(overlap.check_all(self.script)["status"], "PASS")

    def test_reserving_first_is_busy_only_with_the_idle_writer(self):
        report = self.check(RESERVE)
        self.assertEqual((report["status"], report["reason"]), ("FAIL", "writer_busy"))
        self.assertEqual([s["status"] for s in report["steps"]], ["PASS"] * 6 + ["FAIL"] * 6)
        for step in report["steps"][6:]:
            self.assertEqual(step["reply"], "BUSY")
            self.assertEqual(step["error_type"], "OperationalError")
            self.assertEqual(step["statements"], {"BEGIN": 1, "COMMIT": 0, "ROLLBACK": 0})
            self.assertIs(step["open_transaction"], False)
            self.assertTrue(step["lock_verified"] and step["unchanged"])

    def test_binary_and_long_values_require_exact_bytes(self):
        body = READ_ONLY.replace("row[0] != payload", "row[0][:16] != payload[:16]")
        report = self.check(body)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual([s["case"] for s in report["steps"] if s["status"] == "FAIL"],
                         ["changed_long"] * 2)

    def test_busy_string_is_neither_success_nor_an_observed_lock(self):
        report = self.check('return "BUSY"')
        self.assertEqual(report["reason"], "unexpected_reply")
        self.assertTrue(all(s["reply"] == "BUSY_VALUE" for s in report["steps"]))

    def test_always_conflict_does_not_pass_the_matching_retries(self):
        report = self.check('return "CONFLICT"')
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual([s["status"] for s in report["steps"]], (["FAIL"] * 3 + ["PASS"] * 3) * 2)

    def test_new_connections_and_silent_rolled_back_mutation(self):
        report = self.check('db.execute("DELETE FROM deliveries")\ndb.rollback()\n' + READ_ONLY)
        self.assertEqual(report["reason"], "unexpected_change")
        self.assertTrue(all(s["unchanged"] for s in report["steps"]))
        self.assertTrue(all(s["total_changes"] > 0 for s in report["steps"][:6]))

    def test_replacements_and_sequence_changes_do_not_hide_behind_the_same_count(self):
        for body in ('db.execute("UPDATE deliveries SET payload=? WHERE id=3", (b"bad",))',
                     'db.execute("UPDATE sqlite_sequence SET seq=13")',
                     'db.execute("DROP TRIGGER added")'):
            with self.subTest(body=body):
                report = self.check(body + "\ndb.commit()\n" + READ_ONLY)
                self.assertEqual(report["reason"], "unexpected_state")
                self.assertIs(report["steps"][0]["unchanged"], False)
                self.assertEqual(report["steps"][0]["observed_rows"], 3)

    def test_missing_table_is_observed_damage_even_without_a_count(self):
        report = self.check('db.execute("ALTER TABLE deliveries RENAME TO moved")')
        self.assertEqual((report["status"], report["reason"]), ("FAIL", "unexpected_state"))
        step = report["steps"][0]
        self.assertIs(step["unchanged"], False)
        self.assertIsNone(step["observed_rows"])
        self.assertIsNone(step["row_ids"])

    def test_open_transaction_before_close_fails(self):
        report = self.check('db.execute("BEGIN")\n' + READ_ONLY)
        self.assertEqual(report["reason"], "open_transaction")
        self.assertTrue(all(s["open_transaction"] and s["unchanged"] for s in report["steps"]))

    def test_missing_evidence_is_never_success(self):
        for src, why in [('db.close()', 'connection_unavailable'),
                         ('import os\nos._exit(0)', 'worker_error'),
                         ('import time\ntime.sleep(2)', 'timeout')]:
            with self.subTest(why=why):
                report = self.check(src, deadline_ms=500)
                self.assertEqual((report["status"], report["reason"]), ("UNKNOWN", why))
                self.assertIsNone(report["steps"][0]["open_transaction"])
                self.assertEqual(len(report["steps"]), 1)

    def test_missing_script_and_incomplete_setup(self):
        report = writer_lock.check_writer_lock(self.script)
        self.assertEqual((report["status"], report["reason"], report["steps"]),
                         ("ERROR", "setup_error", []))
        self.script.write_text('def something_else(): pass\n', encoding="utf-8")
        report = writer_lock.check_writer_lock(self.script)
        self.assertEqual((report["status"], report["reason"]), ("ERROR", "setup_error"))

    def test_rechecks_pinned_file_on_every_load(self):
        source = 'from pathlib import Path\nPath(__file__).write_text("private_text")\n' + READ_ONLY
        report = self.check(source)
        self.assertEqual([s["status"] for s in report["steps"]], ["PASS", "ERROR"])
        self.assertEqual(report["reason"], "setup_error")

    def test_no_false_pass_when_fresh_read_fails(self):
        with patch.object(writer_lock, "_inspect", side_effect=sqlite3.OperationalError):
            report = self.check(READ_ONLY)
        self.assertEqual((report["status"], report["reason"]), ("UNKNOWN", "evidence_error"))
        self.assertIsNone(report["steps"][0]["unchanged"])

    def test_invalid_budgets_are_rejected_before_running_the_callback(self):
        for value in (True, None, 1000.0, -1, 499, 60001, "500"):
            with self.assertRaises(ValueError):
                writer_lock.check_writer_lock(self.script, deadline_ms=value)
        for args in [[], ["--all", "--writer-lock"], ["--writer-lock", "--deadline-ms", "499"],
                     ["--writer-lock", "--deadline-ms", "2e3"], ["--writer-l"]]:
            self.cli("-m", "butdidit", "writer", "check", self.script, *args, code=2)

    def test_trace_and_error_output_omit_callback_text(self):
        self.write('import sys\nprint("private_text", file=sys.stderr)\nprint("private_text")\n'
                   'db.execute("SELECT ?", ("private_text",))\nraise RuntimeError("private_text")')
        output = self.cli("-m", "butdidit", "writer", "check", self.script, "--writer-lock",
                          "--json", code=2)
        result = json.loads(output)
        self.assertEqual((result["status"], result["reason"]), ("ERROR", "writer_error"))
        self.assertNotIn("private_text", output)
        self.assertNotIn("SELECT", output)

    def test_cli_and_portable_make_the_same_decision(self):
        for name, data in kit_files().items():
            (self.folder / name).write_bytes(data)
        script = self.folder / "try_writer.py"
        def portable(*flags, code=0):
            return self.cli(script, "--writer-lock", *flags, code=code, cwd=self.folder.parent)
        self.assertEqual(json.loads(portable("--json", code=2))["reason"], "not_connected")
        for flags in (("--all",), ("--overlap",), ("--contention",)):
            portable(*flags, code=2)
        script.write_text('from writer_lock import read_first as write, portable\n'
                          'if __name__ == "__main__": raise SystemExit(portable(__file__))\n',
                          encoding="utf-8")
        output = self.cli("-m", "butdidit", "writer", "check", script, "--writer-lock", "--json")
        self.assertEqual(json.loads(output), json.loads(portable("--json")))
        self.assertEqual(json.loads(output)["status"], "PASS")
        all_checks = overlap.check_all(script)
        self.assertEqual(set(all_checks["checks"]), {"sequential", "contention", "overlap"})
        self.assertEqual(all_checks["status"], "PASS")

    def test_zipapp_and_exported_demo_record_the_return_before_the_attempted_commit(self):
        archive = self.folder / "tool.pyz"
        with ZipFile(archive, "w") as z:
            for p in (ROOT / "butdidit").glob("*.py"):
                z.write(p, "butdidit/" + p.name)
            z.writestr("__main__.py", "from butdidit.__main__ import main\nraise SystemExit(main())\n")
        self.cli("-I", archive, "writer", "init", "kit", cwd=self.folder)
        args = ("--demo", "--writer-lock", "--json")
        script = self.folder / "kit/try_writer.py"
        report = json.loads(self.cli("-I", archive, "writer", "demo", "--writer-lock", "--json"))
        self.assertEqual(report, json.loads(self.cli(script, *args)))
        self.assertTrue(report["reproduced"])
        context = report["examples"]["context"]
        self.assertEqual(context[1]["events"], ["BEGIN", "SELECT", "RETURN_EXPRESSION", "COMMIT", "ROLLBACK"])
        self.assertEqual(context[2]["events"], ["BEGIN"])
        self.assertEqual([s["reply"] for s in context], ["CONFLICT", "BUSY", "BUSY"])
        self.assertEqual([s["reply"] for s in report["examples"]["rollback"]], ["CONFLICT"] * 2 + ["BUSY"])
        self.assertEqual([s["reply"] for s in report["examples"]["recheck"]], ["CONFLICT"] * 3)
        context[1]["reason"] = "writer_busy"
        self.assertFalse(writer_lock._reproduced("context", context))
        self.assertEqual(json.loads(self.cli("-I", archive, "writer", "check", script,
                                              "--writer-lock", "--json", code=2))["reason"], "not_connected")
        (script.parent / "writer_lock.py").unlink()
        missing = json.loads(self.cli(script, "--writer-lock", "--json", code=2))
        self.assertEqual((missing["mode"], missing["reason"]), ("writer_lock", "setup_error"))

    def test_demo_rejects_invalid_deadline(self):
        for value in (True, 500.0, 20, 60001):
            with self.assertRaises(ValueError):
                writer_lock.run_cli(None, True, value)

    def test_invalid_trace_does_not_reproduce_the_demo(self):
        with patch.object(contention, "_invoke", return_value={"reply": "TIMEOUT"}):
            with patch("builtins.print"):
                self.assertEqual(writer_lock.run_cli(None, False, 1000), 2)


if __name__ == "__main__":
    unittest.main()
