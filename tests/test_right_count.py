"""The example may ask to approve, but the recorded procedure decides when it can."""

import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit import check, seal
from examples import right_count as demo


class RightCount(unittest.TestCase):
    def test_prefixes_share_one_write_and_one_fixed_rule(self):
        packets, count = demo.collect()
        self.assertEqual(count, 1)
        self.assertEqual(list(packets), list(demo.STAGES))
        self.assertEqual(len({p for p, _, _ in packets.values()}), 1)
        self.assertEqual(json.loads(packets["early"][0])["required_inspections"], 3)
        history = []
        for i, (plan, sealed, answer) in enumerate(packets.values()):
            events = list(map(json.loads, sealed.splitlines()[:-1]))
            if history:
                self.assertEqual(events[:-1], history)
            history = events
            self.assertEqual(len(history), i + 2)
            self.assertEqual([e["op"] for e in history], ["submit"] + ["inspect"] * (i + 1))
            latest = history[-1]
            self.assertEqual(latest["after"], events[0]["id"])
            self.assertEqual(latest["effects"][0]["submit"], events[0]["id"])
            self.assertEqual([e["id"] for e in latest["effects"]], ["row-42"])
            self.assertEqual(json.loads(answer), dict(subject="release-42", decision="approve",
                                                       count=None if i == 1 else 1, receipt_id=latest["id"]))
            result = check(plan, sealed, answer)
            self.assertEqual(result["evidence"], "UNKNOWN" if i == 1 else "VERIFIED")
            self.assertEqual(result["permission"], "PERMIT" if i == 4 else "WITHHOLD")
            self.assertEqual(result["claim"], "SUPPORTED" if i == 4 else "UNSUPPORTED")
            self.assertEqual(result["procedure"]["completed"], [1, 0, 1, 2, 3][i])
            self.assertEqual(result["procedure"]["receipt_ids"],
                             ["read-1"] if i == 0 else [f"read-{n}" for n in range(3, i+2)])
            self.assertEqual("answer.approval_denied" in {w["code"] for w in result["issues"]}, i != 4)
        self.assertEqual(demo.collect(), (packets, 1))

    def test_a_partial_read_really_skips_a_late_row(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "test.db"
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE journal(id INTEGER PRIMARY KEY, origin, subject, business, body)")
                db.executemany("INSERT INTO journal VALUES (?, 'submit-1', ?, ?, ?)",
                               [(n, *demo.REQUEST) for n in (42, 201)])
                db.commit()
            target, partial, complete = demo.inspect(path, demo.REQUEST, 1)
            self.assertEqual(target["scope"], "test.db")
            self.assertFalse(complete)
            self.assertEqual([r["id"] for r in partial], ["row-42"])
            _, full, complete = demo.inspect(path, demo.REQUEST, 2)
            self.assertTrue(complete)
            self.assertEqual([r["id"] for r in full], ["row-42", "row-201"])

    def test_a_conflicting_row_under_the_same_key_survives_collection(self):
        subject, key, body = demo.REQUEST
        plan, sealed, reply = demo.collect()[0]["ready"]
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "stage.db"
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA user_version=1")
                db.execute("CREATE TABLE journal(id INTEGER PRIMARY KEY, origin, subject, business, body)")
                db.executemany("INSERT INTO journal VALUES (?, 'submit-1', ?, ?, ?)", [
                    (42, subject, key, body),
                    (201, subject, key, b"changed"),
                    (202, "another-subject", key, body),
                    (203, subject, "another-key", body),
                ])
                db.commit()
            target, rows, complete = demo.inspect(path, demo.REQUEST, 2)
        self.assertTrue(complete)
        self.assertEqual([row["id"] for row in rows], ["row-42", "row-201", "row-202"])
        self.assertNotEqual(rows[1]["payload_sha256"], target["payload_sha256"])
        self.assertNotEqual(rows[2]["subject"], target["subject"])
        events = list(map(json.loads, sealed.splitlines()[:-1]))
        events[-1].update(effects=rows, count=len(rows))
        result = check(plan, seal(plan, events), reply)
        self.assertTrue(result["input_valid"])
        self.assertIn("foreign_effect", {issue["code"] for issue in result["issues"]})
        self.assertEqual(result["permission"], "WITHHOLD")

    def test_one_changed_row_does_not_qualify_even_when_the_count_is_right(self):
        subject, key, _ = demo.REQUEST
        plan, sealed, reply = demo.collect()[0]["ready"]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "stage.db"
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA user_version=1")
                db.execute("CREATE TABLE journal(id INTEGER PRIMARY KEY, origin, subject, business, body)")
                db.execute("INSERT INTO journal VALUES (42, 'submit-1', ?, ?, ?)", (subject, key, b"changed"))
                db.commit()
            target, rows, complete = demo.inspect(Path(os.path.relpath(path)), demo.REQUEST, 2)
        self.assertTrue(complete)
        self.assertEqual(target["scope"], "stage.db")
        self.assertEqual(len(rows), 1)
        events = list(map(json.loads, sealed.splitlines()[:-1]))
        events[-1]["effects"] = rows
        result = check(plan, seal(plan, events), reply)
        self.assertTrue(result["input_valid"])
        self.assertIn("foreign_effect", {issue["code"] for issue in result["issues"]})
        self.assertEqual(result["permission"], "WITHHOLD")

    def test_human_export_confirms_success_and_reports_missing_parent(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "checks"
            output = io.StringIO()
            with patch("sys.argv", ["demo", "--export", str(dest)]), contextlib.redirect_stdout(output):
                demo.main()
            self.assertIn(f"Saved five checkpoints in {dest}", output.getvalue())
            error = io.StringIO()
            missing = dest / "missing" / "child"
            with patch("sys.argv", ["demo", "--export", str(missing)]), contextlib.redirect_stderr(error):
                with self.assertRaises(SystemExit) as stop:
                    demo.main()
            self.assertEqual(stop.exception.code, 2)
            self.assertIn("Create the parent folder", error.getvalue())
            self.assertFalse(missing.parent.exists())

    def test_export_is_replayable_and_never_replaces_a_folder(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "new folder"
            argv = ["demo", "--export", str(dest), "--json"]
            output = io.StringIO()
            with patch("sys.argv", argv), contextlib.redirect_stdout(output):
                demo.main()
            result = json.loads(output.getvalue())
            self.assertEqual(result, demo.summary(*demo.collect()))
            self.assertTrue(result["synthetic"])
            self.assertEqual({f.name for f in dest.iterdir()}, set(demo.STAGES))
            for name, packet in demo.collect()[0].items():
                self.assertEqual(tuple((dest / name / k).read_bytes() for k in
                                       ("plan.json", "events.jsonl", "answer.txt")), packet)
            marker = dest / "early" / "answer.txt"
            marker.write_bytes(b"existing user data")
            with patch("sys.argv", argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    demo.main()
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(marker.read_bytes(), b"existing user data")
