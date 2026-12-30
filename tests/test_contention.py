"""Exercise real DELETE-journal locks with trusted files, the CLI and the portable kit."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import indent
import unittest
from unittest.mock import patch

from butdidit import contention
from butdidit.writer_cli import kit_files

ROOT = Path(__file__).resolve().parents[1]
SAFE = """with db:
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT payload FROM deliveries WHERE business_key = ?", (key,)).fetchone()
    if row:
        db.rollback()
        if row[0] != payload:
            return "CONFLICT"
    else:
        db.execute("INSERT INTO deliveries(business_key, payload) VALUES (?, ?)", (key, payload))
"""


class ReaderCheck(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="reader test # ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.script = self.folder / "my writer.py"

    def writer(self, body):
        self.script.write_text("def write(db, key, payload):\n" + indent(body, "    ") + "\n",
                               encoding="utf-8")
        return self.script

    def check(self, body, **options):
        return contention.check_contention(self.writer(body), **options)

    def launch(self, *args, code=0, cwd=ROOT):
        p = subprocess.run([sys.executable, "-BS", *args], cwd=cwd, capture_output=True,
                           timeout=45, encoding="utf-8")
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertNotIn("sensitive", p.stdout + p.stderr)
        return p.stdout

    def test_preserve_three_then_retry_once(self):
        record = self.check(SAFE)
        self.assertEqual((record["mode"], record["status"]), ("contention", "PASS"))
        self.assertEqual((record["deadline_ms"], record["busy_timeout_ms"]), (3000, 150))
        self.assertEqual(record["journal"], "DELETE")
        steps = record["steps"]
        self.assertEqual([s["case"] for s in steps], ["conflict", "insert", "retry"])
        self.assertEqual([s["reply"] for s in steps], ["CONFLICT", "BUSY", "RETURN"])
        self.assertEqual([s["reader_held"] for s in steps], [True, True, False])
        self.assertEqual([s["row_ids"] for s in steps], [[1, 2, 3], [1, 2, 3], [1, 2, 3, 4]])
        self.assertTrue(all(s["originals_intact"] and s["changes_match"] and s["schema_intact"]
                            and s["rows_match"] and s["open_transaction"] is False for s in steps))
        self.assertEqual(steps[0]["total_changes"], 0)
        self.assertEqual(steps[0]["statements"], {"BEGIN": 1, "COMMIT": 0, "ROLLBACK": 1})

    def test_real_context_commit_busy_does_not_erase_recovery(self):
        report = self.check(SAFE.replace("db.rollback()", "pass"))
        a, b, c = report["steps"]
        self.assertEqual((a["reply"], a["open_transaction"], a["total_changes"]), ("BUSY", False, 0))
        self.assertEqual((report["status"], report["reason"]), ("FAIL", "conflict_busy"))
        self.assertEqual(a["statements"], {"BEGIN": 1, "COMMIT": 1, "ROLLBACK": 1})
        self.assertEqual((b["status"], c["status"]), ("PASS", "PASS"))

    def test_must_not_count_rollback_on_close_as_a_clean_exit(self):
        for body in ('db.execute("BEGIN")\nreturn "CONFLICT"',
                     'db.execute("BEGIN")\nraise RuntimeError("sensitive")'):
            result = self.check(body)
            self.assertEqual(len(result["steps"]), 2)
            self.assertEqual(result["reason"], "open_transaction")
            for step in result["steps"]:
                self.assertTrue(step["open_transaction"])
                self.assertTrue(step["originals_intact"])

    def test_deadline_checks_persisted_state_and_does_not_retry(self):
        body = ('if key == "inv-103": return "CONFLICT"\n'
                'db.execute("BEGIN IMMEDIATE")\n'
                'db.execute("INSERT INTO deliveries(business_key, payload) VALUES (?, ?)", (key, payload))\n'
                'import time\n'
                'time.sleep(20)')
        result = self.check(body, deadline_ms=130)
        self.assertEqual((result["status"], result["reason"]), ("UNKNOWN", "timeout"))
        a, b = result["steps"]
        self.assertEqual(a["status"], "PASS")
        self.assertEqual((b["reply"], b["row_ids"]), ("TIMEOUT", [1, 2, 3]))
        self.assertIsNone(b["open_transaction"])
        self.assertIsNone(b["total_changes"])

    def test_commit_before_worker_death_is_not_lost(self):
        # The first successful commit can happen only on the recovery attempt.
        result = self.check(SAFE + 'import os\nos._exit(0)')
        self.assertEqual(result["status"], "UNKNOWN")
        step = result["steps"][-1]
        self.assertEqual((step["case"], step["reply"], step["observed_rows"]), ("retry", "WORKER_ERROR", 4))
        self.assertTrue(step["originals_intact"])
        self.assertIsNone(step["open_transaction"])

    def test_refuse_duplicate_or_replaced_row_on_release(self):
        for extra in (
            '    db.execute("INSERT INTO deliveries(business_key, payload) VALUES (?, ?)", (key, payload))',
            '    db.execute("UPDATE deliveries SET payload = ? WHERE id = 1", (payload,))',
            '    db.execute("DROP TRIGGER removed")',
            '    db.execute("DELETE FROM deliveries WHERE id = 1")\n'
            '    db.execute("INSERT INTO deliveries VALUES (1, ?, ?)", ("inv-101", b"a"))',
        ):
            with self.subTest(extra=extra):
                step = self.check(SAFE + extra)["steps"][-1]
                self.assertEqual((step["case"], step["reason"]), ("retry", "unexpected_state"))

    def test_insert_without_a_lock_signal_is_never_retried(self):
        for body in ("return True", 'return "BUSY"', 'return "CONFLICT"', "return None"):
            result = self.check(body)
            self.assertEqual(len(result["steps"]), 2)
            self.assertEqual(result["steps"][1]["reason"], "unexpected_reply")

    def test_ordinary_error_and_closed_connection_are_not_busy(self):
        result = self.check('import sqlite3\nraise sqlite3.OperationalError("sensitive busy")')
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["steps"][0]["reply"], "ERROR")
        self.assertNotIn("sensitive", json.dumps(result))
        closed = self.check('db.close()\nreturn "CONFLICT"')
        self.assertEqual((closed["status"], closed["reason"]), ("UNKNOWN", "connection_unavailable"))

    def test_extended_codes_and_legacy_fallback(self):
        self.assertEqual(contention._busy(sqlite3.OperationalError("database is locked")),
                         sys.version_info < (3, 11))
        self.assertFalse(contention._busy(ValueError("database is locked")))
        for code, expected in [(5, True), (6, True), (517, True), (262, True), (1, False), (True, False)]:
            busy = sqlite3.OperationalError("database is locked")
            busy.sqlite_errorcode = code
            self.assertEqual(contention._busy(busy), expected)

    def test_missing_evidence_does_not_turn_into_a_pass(self):
        with patch.object(contention, "_inspect", side_effect=sqlite3.OperationalError("sensitive")):
            result = self.check(SAFE)
        self.assertEqual((result["status"], result["reason"]), ("UNKNOWN", "evidence_error"))
        self.assertEqual(len(result["steps"]), 2)
        self.assertIsNone(result["steps"][1]["observed_rows"])
        self.assertIsNone(result["steps"][1]["row_ids"])

    def test_invalid_deadlines_never_load_code(self):
        for value in (True, None, "500", 500.0, -1, 0, 49, 60001):
            with self.assertRaises(ValueError):
                contention.check_contention(self.script, deadline_ms=value)
        for value in ("0", "0050.0", "nan", "60001", "true"):
            self.launch("-m", "butdidit", "writer", "contention", self.script, "--deadline-ms", value, code=2)
        self.launch("-m", "butdidit", "writer", "demo", "--deadline-ms", "100", code=2)

    def test_unloadable_file_and_missing_function(self):
        for text in (None, "raise Exception('sensitive')", "write = None", "raise SystemExit(0)"):
            if text:
                self.script.write_text(text, encoding="utf-8")
            result = contention.check_contention(self.script)
            self.assertEqual((result["status"], result["reason"]), ("ERROR", "setup_error"))
            self.assertNotIn("sensitive", json.dumps(result))

    def test_cli_demo_reproduces_three_different_endings(self):
        example = json.loads(self.launch("-m", "butdidit", "writer", "demo", "--contention", "--json"))
        self.assertEqual((example["mode"], example["reproduced"]), ("contention_demo", True))
        self.assertEqual(set(example["examples"]), {"commit", "context", "rollback"})
        for name, row in example["examples"].items():
            self.assertEqual(row["sequential"], "PASS")
            self.assertEqual(row["baseline"]["reply"], "CONFLICT")
            self.assertFalse(row["baseline"]["reader_held"])
            self.assertEqual(row["baseline"]["row_ids"], [1, 2, 3])
            self.assertEqual(row["contention"]["steps"][0]["reply"],
                             "CONFLICT" if name == "rollback" else "BUSY")

    def test_cli_user_mode_is_separate_and_quiet(self):
        self.writer('import sys\nprint("sensitive")\nprint("sensitive", file=sys.stderr)\n' + SAFE)
        command = ["-m", "butdidit", "writer", "contention", self.script, "--json"]
        result = json.loads(self.launch(*command))
        self.assertEqual((result["mode"], result["status"]), ("contention", "PASS"))
        self.writer('return None')
        self.assertEqual(json.loads(self.launch(*command, code=1))["reason"], "unexpected_reply")
        self.writer('raise SystemExit("sensitive")')
        self.assertEqual(json.loads(self.launch(*command, code=2))["reason"], "writer_error")

    def test_portable_and_installed_reports_match(self):
        for name, body in kit_files().items():
            (self.folder / name).write_bytes(body)
        script = self.folder / "try_writer.py"
        args = [script, "--contention", "--json"]
        data = json.loads(self.launch(*args, cwd=self.folder.parent, code=2))
        self.assertEqual((data["mode"], data["reason"]), ("contention", "not_connected"))
        cli = self.launch("-m", "butdidit", "writer", "contention", script, "--json", code=2)
        self.assertEqual(data, json.loads(cli))
        stub = '    raise WriterNotConnected("Connect your writer here")'
        script.write_text(script.read_text(encoding="utf-8").replace(stub, indent(SAFE, "    ")), encoding="utf-8")
        portable = json.loads(self.launch(*args, cwd=self.folder.parent))
        installed = json.loads(self.launch("-m", "butdidit", "writer", "contention", script, "--json"))
        self.assertEqual(portable, installed)
        self.assertEqual(portable["status"], "PASS")
        (self.folder / "writer_contention.py").unlink()
        self.assertEqual(json.loads(self.launch(*args, code=2))["reason"], "setup_error")


if __name__ == "__main__":
    unittest.main()
