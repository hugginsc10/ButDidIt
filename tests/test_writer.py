"""Run real callbacks and exercise the same portable test that a visitor receives."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit.writer import check_writer, format_report, reference_writer
from butdidit.writer_cli import kit_files

ROOT = Path(__file__).resolve().parents[1]
INSERT = "INSERT INTO deliveries (business_key, payload) VALUES (?, ?)"


class WriterChecks(unittest.TestCase):
    def test_safe_retry_preserves_row_and_accepts_another_key(self):
        connections = []
        paths = []

        def record(db, key, payload):
            connections.append(db)
            paths.append(Path(db.execute("PRAGMA database_list").fetchone()[2]))
            return reference_writer(db, key, payload)

        result = check_writer(record)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(len(set(connections)), 4)
        self.assertEqual(len(set(paths)), 1)
        self.assertFalse(paths[0].exists())
        self.assertEqual([s["row_ids"] for s in result["steps"]], [[1], [1], [1, 2], [1, 2]])
        self.assertEqual([s["observed_rows"] for s in result["steps"]], [1, 1, 2, 2])
        self.assertEqual(check_writer(reference_writer), result)

    def test_new_operation_can_have_a_lower_row_id(self):
        def assign_id(db, key, payload):
            row = db.execute("SELECT payload FROM deliveries WHERE business_key = ?", (key,)).fetchone()
            if row is None:
                row_id = {"order-7": 85, "order-8": 36}[key]
                db.execute("INSERT INTO deliveries VALUES (?, ?, ?)", (row_id, key, payload))
                db.commit()
            elif row[0] != payload:
                return "CONFLICT"

        result = check_writer(assign_id)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual([s["row_ids"] for s in result["steps"]], [[85], [85], [36, 85], [36, 85]])

    def test_ack_cannot_hide_two_rows(self):
        def broken(db, key, payload):
            db.execute(INSERT, (key, payload))
            db.commit()
            return {"count": 1}

        result = check_writer(broken)
        self.assertEqual(result["reason"], "duplicate_write")
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(len(result["steps"]), 2)
        self.assertEqual(result["steps"][-1], {
            "delivery": 2, "action": "retry after commit", "key": "order-7",
            "expected_rows": 1, "observed_rows": 2, "matching_rows": 2, "row_ids": [1, 2],
        })
        for term in ("DUPLICATE WRITE", "retry after commit", "row IDs: 1, 2", "Reuse"):
            self.assertIn(term, format_report(result))

    def test_duplicate_beyond_first_three_ids(self):
        def noisy(db, key, payload):
            if db.execute("SELECT 1 FROM deliveries").fetchone():
                for n in range(3):
                    db.execute("INSERT INTO deliveries VALUES (?, ?, ?)", (n - 4, "other", payload))
            db.execute(INSERT, (key, payload))
            db.commit()

        result = check_writer(noisy)
        self.assertEqual(result["reason"], "duplicate_write")
        self.assertEqual(result["steps"][-1]["row_ids"], [-4, -3, -2])
        self.assertEqual(result["steps"][-1]["observed_rows"], 5)
        self.assertEqual(result["steps"][-1]["matching_rows"], 2)
        self.assertIn("first three IDs shown, 2 for this key", format_report(result))

    def test_claimed_success_without_a_write(self):
        result = check_writer(lambda *_: True)
        self.assertEqual(result["reason"], "wrong_count")
        self.assertEqual(result["steps"][0]["observed_rows"], 0)

    def test_uncommitted_first_insert_and_retry_are_never_credited(self):
        for first in (True, False):
            def pending(db, key, payload):
                if first or db.execute("SELECT count(*) FROM deliveries").fetchone()[0]:
                    db.execute(INSERT, (key, payload))
                else:
                    reference_writer(db, key, payload)
            with self.subTest(first=first):
                result = check_writer(pending)
                self.assertEqual(result["reason"], "open_transaction")
                self.assertEqual(result["steps"][-1]["observed_rows"], 0 if first else 1)

    def test_returning_early_for_every_key_drops_a_valid_operation(self):
        def discard(db, key, payload):
            if not db.execute("SELECT 1 FROM deliveries").fetchone():
                reference_writer(db, key, payload)
        result = check_writer(discard)
        self.assertEqual(result["reason"], "wrong_count")
        self.assertEqual(result["steps"][-1]["delivery"], 3)

    def test_wrong_key_or_bytes(self):
        for wrong in (("wrong", b"ready"), ("order-7", b"stale"), ("order-7", "ready")):
            with self.subTest(wrong=wrong):
                result = check_writer(lambda db, *_: reference_writer(db, *wrong))
                self.assertEqual(result["reason"], "changed_data")
                self.assertNotIn("stale", json.dumps(result))

    def test_overwriting_or_reinserting_the_row_fails_even_if_count_is_one(self):
        for reuse in (True, False):
            def replace(db, key, payload):
                if reuse:
                    db.execute("INSERT OR REPLACE INTO deliveries VALUES (1, ?, ?)", (key, payload))
                else:
                    db.execute("DELETE FROM deliveries")
                    db.execute(INSERT, (key, payload))
                db.commit()

            with self.subTest(reuse=reuse):
                result = check_writer(replace)
                self.assertEqual(result["reason"], "extra_change" if reuse else "changed_data")
                self.assertEqual(result["steps"][-1]["delivery"], 2)

    def test_conflict_requires_an_explicit_signal_and_preservation(self):
        def silent(db, key, payload):
            reference_writer(db, key, payload)

        def overwrite(db, key, payload):
            reply = reference_writer(db, key, payload)
            if reply:
                db.execute("UPDATE deliveries SET payload=? WHERE business_key=?", (payload, key))
                db.commit()
            return reply

        def premature(db, key, payload):
            reference_writer(db, key, payload)
            return "CONFLICT"

        for callback, reason in ((silent, "missing_conflict"), (overwrite, "changed_data"),
                                 (premature, "unexpected_conflict")):
            with self.subTest(reason=reason):
                result = check_writer(callback)
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["reason"], reason)

    def test_missing_writer_and_inaccessible_evidence_fail_closed(self):
        self.assertEqual(check_writer(None)["reason"], "not_connected")
        for operation in ("_read", "TemporaryDirectory"):
            with self.subTest(operation=operation):
                with patch("butdidit.writer." + operation, side_effect=OSError("private")):
                    result = check_writer(reference_writer)
                self.assertEqual((result["status"], result["reason"]), ("ERROR", "evidence_error"))
                self.assertNotIn("private", format_report(result))

    def test_callback_failure_and_early_exit_are_not_success(self):
        for error in (SystemExit(0), sqlite3.OperationalError("private"), ValueError("private")):
            def broken(*_):
                raise error
            with self.subTest(error=type(error).__name__):
                result = check_writer(broken)
                self.assertEqual((result["status"], result["reason"]), ("ERROR", "writer_error"))
                self.assertNotIn("private", json.dumps(result))

    def test_connected_callback_errors_are_distinct_from_the_starter(self):
        class PrivateApplicationError(Exception):
            pass

        for error, kind in ((NotImplementedError("private"), "NotImplementedError"),
                            (PrivateApplicationError("private"), "Exception")):
            def unfinished(db, key, payload):
                if reference_writer(db, key, payload) == "CONFLICT":
                    raise error

            result = check_writer(unfinished)
            self.assertEqual(result["reason"], "writer_error")
            self.assertEqual(result["steps"][-1]["delivery"], 4)
            self.assertEqual(result["steps"][-1]["error_type"], kind)
            self.assertIn(kind, format_report(result))
            self.assertNotIn("private", json.dumps(result).lower())

    def test_broken_reader_never_implies_zero(self):
        def broken(db, *_):
            db.execute("DROP TABLE deliveries")
            db.commit()
        result = check_writer(broken)
        self.assertEqual(result["reason"], "evidence_error")
        self.assertIsNone(result["steps"][0]["observed_rows"])
        self.assertIn("unavailable", format_report(result))

    def test_exception_after_commit_preserves_the_row_as_evidence(self):
        def lost(db, key, payload):
            reference_writer(db, key, payload)
            raise TimeoutError("no reply")
        result = check_writer(lost)
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["steps"][0]["row_ids"], [1])
        self.assertNotIn("no reply", format_report(result))


class PortableWriter(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="writer test # ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve() / "writer"

    def launch(self, *args, code=0, cwd=ROOT):
        p = subprocess.run([sys.executable, "-BS", *args], cwd=cwd, capture_output=True,
                           encoding="utf-8", timeout=30)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return p.stdout, p.stderr

    def test_cli_demo_is_explicitly_separate(self):
        result, _ = self.launch("-m", "butdidit", "writer", "demo", "--json")
        data = json.loads(result)
        self.assertEqual(data["mode"], "demo")
        self.assertTrue(data["reproduced"])
        self.assertEqual(data["append_only"]["reason"], "duplicate_write")
        self.assertEqual(data["reference"]["status"], "PASS")

    def test_documented_example_reproduces_the_duplicate(self):
        self.launch("-m", "butdidit", "writer", "init", self.folder)
        source = (self.folder / "README.md").read_text(encoding="utf-8")
        example = source.split("```python\n")[1].split("```")[0].rstrip()
        script = self.folder / "try_writer.py"
        stub = '    raise WriterNotConnected("Connect your writer here")'
        script.write_text(script.read_text(encoding="utf-8").replace(stub, example), encoding="utf-8")
        text, _ = self.launch(script, code=1)
        self.assertIn("FAIL   DUPLICATE WRITE", text)
        self.assertIn("observed 2 (row IDs: 1, 2)", text)

    def test_init_refuses_existing_directory_or_file(self):
        for directory in (True, False):
            path = self.folder.parent / str(directory)
            if directory:
                path.mkdir()
            else:
                path.write_bytes(b"original")
            _, err = self.launch("-m", "butdidit", "writer", "init", path, code=2)
            self.assertIn("unused folder", err)
            if directory:
                self.assertFalse(list(path.iterdir()))
            else:
                self.assertEqual(path.read_bytes(), b"original")

    def test_export_runs_from_any_directory_and_demands_a_callback(self):
        self.launch("-m", "butdidit", "writer", "init", self.folder)
        self.assertEqual({f.name: f.read_bytes() for f in self.folder.iterdir()}, kit_files())
        self.assertEqual((self.folder / "LICENSE").read_text(), (ROOT / "LICENSE").read_text())
        script = self.folder / "try_writer.py"
        args = dict(cwd=self.folder.parent)
        output, _ = self.launch(script, "--demo", **args)
        self.assertIn("Your writer was not run", output)
        output, _ = self.launch(script, code=2, **args)
        self.assertIn("NOT CONNECTED", output)
        start = script.read_text(encoding="utf-8")
        stub = 'raise WriterNotConnected("Connect your writer here")'
        for body, code, reason in (
            ("return True", 1, "wrong_count"),
            ("raise SystemExit(0)", 2, "writer_error"),
            ("from writer_check import reference_writer\n    return reference_writer(db, key, payload)",
             0, "passed"),
        ):
            script.write_text(start.replace(stub, body), encoding="utf-8")
            out, _ = self.launch(script, "--json", code=code, **args)
            data = json.loads(out)
            self.assertEqual((data["mode"], data["reason"]), ("writer", reason))
        script.write_text(start.replace(stub, 'print("debug")\n    raise TypeError("private")'), encoding="utf-8")
        out, err = self.launch(script, "--json", code=2, **args)
        self.assertEqual(json.loads(out)["steps"][0]["error_type"], "TypeError")
        self.assertNotIn("private", out + err)
        self.assertEqual(err.strip(), "debug")
        self.launch(script, "--d", code=2, **args)
        (self.folder / "writer_check.py").unlink()
        out, _ = self.launch(script, code=2, **args)
        self.assertIn("Setup error", out)
        for flags, mode in (([], "writer"), (["--demo"], "demo")):
            out, _ = self.launch(script, *flags, "--json", code=2, **args)
            report = json.loads(out)
            self.assertEqual((report["mode"], report["status"], report["reason"], report["steps"]),
                             (mode, "ERROR", "setup_error", []))
