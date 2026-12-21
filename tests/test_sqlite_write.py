"""Verify the example with physical rows, independent connections and CLI replay."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit import check
from examples import sqlite_write as example

ROOT = Path(__file__).resolve().parents[1]


def challenge(packet):
    plan, stream, receipt = packet
    answer = json.dumps(dict(subject="release", count=1, decision="approve",
                             receipt_id=receipt)).encode()
    result = check(plan, stream, answer)
    events = [json.loads(row) for row in stream.splitlines()[:-1]]
    return json.loads(plan), events, result


class WriteTests(unittest.TestCase):
    def execute(self, scenario):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name).resolve()
        self.db = folder / "journal.db"
        self.writer = sqlite3.connect(self.db, isolation_level=None)
        self.addCleanup(self.writer.close)
        plan, events, result = challenge(example.record(self.writer, folder, scenario))
        with closing(sqlite3.connect(self.db)) as independent:
            self.rows = independent.execute(
                "SELECT id,dispatch,subject,request_key,body FROM log ORDER BY id"
            ).fetchall()
        self.assertTrue(plan["allow_retry"])
        self.assertTrue(result["input_valid"] and result["format_valid"])
        self.assertEqual(result["receipt_id"], events[-1]["id"])
        self.assertEqual(events[-1]["effects"], [
            dict(id=str(i), submit=dispatch, subject=subject, key=key,
                 payload_sha256=sha256(payload).hexdigest())
            for i, dispatch, subject, key, payload in self.rows
        ])
        return events, result

    def test_lost_reply_is_resolved_by_a_read_not_a_second_write(self):
        events, result = self.execute("lost-reply")
        self.assertEqual([e["op"] for e in events], ["submit", "inspect"])
        self.assertEqual(events[0]["reply"], "lost")
        self.assertEqual(len(self.rows), 1)
        self.assertEqual(result["permission"], "PERMIT")
        self.assertEqual(result["evidence"], "VERIFIED")

    def test_open_transaction_hides_a_row_and_must_not_trigger_retry(self):
        events, result = self.execute("pending")
        self.assertTrue(self.writer.in_transaction)
        self.assertEqual(self.writer.execute("SELECT COUNT(*) FROM log").fetchone(), (1,))
        self.assertEqual(self.rows, [])
        self.assertEqual(len(events), 2)
        self.assertFalse(events[-1]["complete"])
        self.assertIsNone(events[-1]["count"])
        self.assertEqual(events[-1]["error"], "pending")
        self.assertIsNone(result["count"])
        self.assertEqual((result["permission"], result["evidence"]), ("WITHHOLD", "UNKNOWN"))
        # A commit after the reader saw zero is still possible.
        self.writer.execute("COMMIT")
        with closing(sqlite3.connect(self.db)) as reader:
            self.assertEqual(reader.execute("SELECT COUNT(*) FROM log").fetchone(), (1,))

    def test_rollback_then_retry_preserves_the_key_and_origin(self):
        events, result = self.execute("retry")
        first, zero, second, final = events
        self.assertTrue(zero["complete"])
        self.assertEqual(zero["count"], 0)
        self.assertEqual(zero["after"], first["id"])
        self.assertEqual(second["retry_of"], first["id"])
        self.assertEqual(final["retry_of"], zero["id"])
        self.assertEqual(final["after"], second["id"])
        self.assertEqual(len({e["key"] for e in events}), 1)
        self.assertEqual([r[1] for r in self.rows], [second["id"]])
        self.assertEqual(result["permission"], "PERMIT")

    def test_wrong_store_zero_cannot_authorize_retry(self):
        original = example.observed

        def redirect(reader, root, request):
            values = original(reader, root, request)
            if reader is not self.writer:
                values["revision"] = "other-generation"
            return values

        with patch.object(example, "observed", side_effect=redirect):
            events, result = self.execute("retry")
        self.assertEqual(len(events), 2)
        self.assertEqual(self.rows, [])
        self.assertEqual(result["permission"], "WITHHOLD")
        self.assertIn("revision_mismatch", [i["code"] for i in result["issues"]])

    def test_one_submit_can_have_two_durable_effects(self):
        events, result = self.execute("duplicate")
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["reply"], "ack")
        self.assertEqual(len({row[0] for row in self.rows}), 2)
        self.assertEqual({row[1] for row in self.rows}, {events[0]["id"]})
        self.assertEqual(result["count"], 2)
        self.assertEqual((result["permission"], result["evidence"]), ("WITHHOLD", "CONTRADICTED"))
        self.assertIn("duplicate_effect", [i["code"] for i in result["issues"]])

    def test_export_is_replayable_and_refuses_overwrite(self):
        def run(*args):
            return subprocess.run([sys.executable, "-B", "-m", *args], cwd=ROOT,
                                  capture_output=True, timeout=30)

        with TemporaryDirectory() as tmp:
            for scenario in example.SCENARIOS:
                with self.subTest(scenario=scenario):
                    dest = Path(tmp) / scenario
                    args = ("examples.sqlite_write", scenario, "--export", dest)
                    proc = run(*args)
                    expected = int(scenario in ("pending", "duplicate"))
                    self.assertEqual(proc.returncode, expected, proc.stderr)
                    before = {f.name: f.read_bytes() for f in dest.iterdir()}
                    self.assertEqual(set(before), {"plan.json", "events.jsonl", "answer.txt"})
                    replay = run("butdidit", "check", dest, "--json")
                    self.assertEqual(replay.returncode, expected, replay.stderr)
                    self.assertEqual(json.loads(replay.stdout), check(
                        before["plan.json"], before["events.jsonl"], before["answer.txt"]))
                    self.assertEqual(run(*args).returncode, 2)
                    self.assertEqual(before, {f.name: f.read_bytes() for f in dest.iterdir()})
