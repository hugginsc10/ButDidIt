"""Real connections, including a writer queued between the gate read and insert."""

import json
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from butdidit import case, check, seal
from butdidit.gate import Destination
from butdidit.wire import WRITE_VERSION, encode


REQUEST: dict = dict(key="publish", subject="build", payload=b"body", origin="dispatch")


def request_with(**changes) -> dict:
    return dict(REQUEST, **changes)


def packet(store, *, run="run", request=None, reads=1):
    request = request or REQUEST
    target = dict(run=run, subject=request["subject"], scope=store.scope, revision=store.revision,
                  key=request["key"], payload_sha256=sha256(request["payload"]).hexdigest())
    plan = encode(dict(target, schema=WRITE_VERSION, task="write", allow_retry=False,
                       required_inspections=reads))
    effect = store.deliver(**request)["effect"]
    events = [dict(target, op="submit", id=effect["submit"], seq=1, retry_of=None, reply="ack")]
    prior = None
    for seq in range(2, 2 + reads):
        rows = store.inspect(request["key"])
        events.append(dict(target, op="inspect", seq=seq, after=effect["submit"], id=f"read-{seq}",
                           complete=True, error=None, effects=rows, count=len(rows), retry_of=prior))
        prior = events[-1]["id"]
    answer = encode(dict(subject=request["subject"], receipt_id=prior, decision="approve", count=1))
    return plan, seal(plan, events), answer


def allow(store, inputs, release="first", ready=True):
    return store.authorize(*inputs, release_id=release, ready=ready)


def contents(store, table="journal"):
    with closing(sqlite3.connect(store.path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT * FROM " + table).fetchall()


class LocalGate(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.store = Destination(root, "journal.db", "v1", "unique")
        self.legacy = Destination(root, "prior.db", "v1", "legacy")
        for d in (self.store, self.legacy):
            d.create()

    def test_delivery_is_per_business_key_across_connections(self):
        first = self.store.deliver(**REQUEST)
        self.assertEqual(first["status"], "INSERTED")
        before = contents(self.store)
        other = replace(self.store)
        self.assertEqual(other.deliver(**request_with(origin="retry"), row_id=52),
                         dict(status="REPLAYED", effect=first["effect"]))
        for change in (dict(subject="different"), dict(payload=b"different")):
            conflict = other.deliver(**request_with(origin="retry", **change))
            self.assertEqual(conflict, dict(status="CONFLICT", effect=None))
        self.assertEqual(contents(self.store), before)
        for k in ("other", "Publish"):
            self.assertEqual(other.deliver(**request_with(key=k))["status"], "INSERTED")
        self.assertEqual(len(contents(self.store)), 3)

    def test_database_enforces_uniqueness_and_prevents_replacement(self):
        self.store.deliver(**REQUEST)
        before = contents(self.store)
        with closing(sqlite3.connect(self.store.path, isolation_level=None)) as db:
            for sql in (
                "INSERT INTO journal SELECT 2, business, 'next', build, payload FROM journal",
                "INSERT OR REPLACE INTO journal VALUES (3,'publish','two','b',x'20')",
                "INSERT OR REPLACE INTO journal VALUES (1,'other','two','b',x'20')",
                "INSERT INTO journal VALUES (4,cast('publish' AS BLOB),'two','b',x'20')",
                "UPDATE journal SET business='changed'", "DELETE FROM journal",
                "UPDATE destination SET revision='v2'",
            ):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
            indexes = db.execute("PRAGMA index_list(journal)").fetchall()
            self.assertTrue(any(r[2] and db.execute(
                "SELECT name FROM pragma_index_info(?)", (r[1],)).fetchall() == [("business",)]
                                for r in indexes))
        self.assertEqual(contents(self.store), before)

    def test_legacy_doubles_never_get_silently_adopted(self):
        for origin in ("dispatch", "retry"):
            self.legacy.deliver(**request_with(origin=origin))
        before = contents(self.legacy)
        self.assertEqual(len(before), 2)
        changed = replace(self.legacy, policy="unique")
        with self.assertRaises(FileExistsError):
            changed.create()
        with self.assertRaises(ValueError):
            changed.deliver(**REQUEST)
        self.assertEqual(contents(self.legacy), before)

    def test_gate_binds_bytes_and_rechecks_even_an_exact_replay(self):
        inputs = packet(self.legacy, reads=3)
        r = allow(self.legacy, inputs)
        self.assertEqual(r["status"], "RECORDED")
        self.assertEqual(r["checker"], check(*inputs))
        before = contents(self.legacy, "authorizations")
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0][-1], r["packet_sha256"])
        self.assertEqual(allow(replace(self.legacy), inputs)["status"], "REPLAYED")
        changed = (*inputs[:2], inputs[2] + b" ")
        self.assertEqual(check(*changed)["permission"], "PERMIT")
        self.assertEqual(allow(self.legacy, changed)["reason"], "release_conflict")
        self.assertEqual(allow(self.legacy, inputs, "other")["reason"], "release_conflict")
        self.legacy.deliver(**REQUEST)
        self.assertEqual(allow(self.legacy, inputs)["reason"], "inventory_mismatch")
        self.assertEqual(contents(self.legacy, "authorizations"), before)

    def test_release_id_and_run_cannot_be_reassigned(self):
        self.assertEqual(allow(self.store, packet(self.store))["status"], "RECORDED")
        second = request_with(key="other")
        self.assertEqual(allow(self.store, packet(self.store, request=second),
                               "second")["reason"], "release_conflict")
        valid = packet(self.store, request=second, run="other")
        self.assertEqual(allow(self.store, valid)["reason"], "release_conflict")
        self.assertEqual(allow(self.store, valid, "second")["status"], "RECORDED")
        self.assertEqual(len(contents(self.store, "authorizations")), 2)

    def test_all_same_key_rows_count_including_wrong_build_or_bytes(self):
        for i, change in enumerate(({}, dict(subject="different"), dict(payload=b"different"),
                                    dict(origin="other"))):
            d = replace(self.legacy, scope=f"legacy{i}.db")
            d.create()
            inputs = packet(d)
            d.deliver(**request_with(**change))
            r = allow(d, inputs)
            self.assertEqual(r["checker"]["permission"], "PERMIT")
            self.assertEqual((r["status"], r["observed_count"]), ("WITHHELD", 2))
            self.assertEqual(r["reason"], "inventory_mismatch")
            self.assertEqual(contents(d, "authorizations"), [])
        self.legacy.deliver(**request_with(key="other"))
        self.assertEqual(allow(self.legacy, packet(self.legacy))["status"], "RECORDED")

    def test_single_row_must_match_every_field_even_under_valid_approval(self):
        plan, raw, answer = packet(self.store)
        submit, read, _ = map(json.loads, raw.splitlines())
        for change in (dict(id="row-2"), dict(submit="replacement"), dict(subject="different"),
                       dict(payload_sha256="0"*64), dict(key="other")):
            row = dict(read["effects"][0], **change)
            identity = {k: row[k] for k in ("subject", "key", "payload_sha256")}
            p = encode(dict(json.loads(plan), **identity))
            e = seal(p, [dict(submit, id=row["submit"], **identity),
                         dict(read, after=row["submit"], effects=[row], **identity)])
            a = encode(dict(json.loads(answer), subject=row["subject"]))
            with self.subTest(change=change):
                self.assertEqual(check(p, e, a)["permission"], "PERMIT")
                self.assertEqual(allow(self.store, (p, e, a))["reason"], "inventory_mismatch")
        self.assertEqual(contents(self.store, "authorizations"), [])

    def test_no_host_admission_or_raw_approval_no_authorization(self):
        p, e, a = packet(self.store, reads=3)
        events = list(map(json.loads, e.splitlines()[:-1]))
        veto = dict(op="veto", reason="stop", run="run", seq=5)
        short = encode(dict(json.loads(a), receipt_id=events[-2]["id"]))
        for inputs in (
            (p, e, b""), (p, e, b"\xff"), (p, e, a + a), (p + b" ", e, a),
            (p, e[:-1], a), (p, e, a.replace(b"approve", b"withhold")),
            (p, seal(p, events[:-1]), short), (p, seal(p, events+[veto]), a),
            case("clean-scope").inputs,
        ):
            self.assertEqual(allow(self.store, inputs)["status"], "WITHHELD")
        for ready in (None, 1, "yes", False):
            self.assertEqual(allow(self.store, (p, e, a), ready=ready)["reason"], "not_ready")
        for release in (None, "", "not/id", 3):
            self.assertEqual(allow(self.store, (p, e, a), release)["reason"], "invalid_release_id")
        self.assertEqual(contents(self.store, "authorizations"), [])

    def test_file_generation_schema_and_paths_are_host_bound(self):
        inputs = packet(self.store)
        for change in (dict(scope="other.db"), dict(revision="v2"), dict(policy="legacy")):
            d = replace(self.store, **change)
            self.assertEqual(allow(d, inputs)["status"], "WITHHELD")
        self.assertFalse((self.store.root / "other.db").exists())
        for name in ("", ".", "..", "../out.db", "/db", "x?mode=rwc", "x\\db"):
            with self.assertRaises(ValueError):
                replace(self.store, scope=name)
        with closing(sqlite3.connect(self.store.path)) as db:
            db.execute("PRAGMA user_version=2")
            self.assertEqual(allow(self.store, inputs)["reason"], "store_error")
            db.execute("PRAGMA user_version=1")
            db.execute("CREATE TRIGGER skip BEFORE INSERT ON authorizations BEGIN "
                       "SELECT RAISE(IGNORE); END")
            self.assertEqual(allow(self.store, inputs)["reason"], "store_error")
        self.assertEqual(contents(self.store, "authorizations"), [])

    def test_missing_and_linked_store_never_authorize(self):
        inputs = packet(self.store)
        source = self.store.path
        moved = source.with_name("moved.db")
        source.rename(moved)
        self.assertEqual(allow(self.store, inputs)["reason"], "store_error")
        self.assertFalse(source.exists())
        try:
            source.symlink_to(moved)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create symlinks here")
        self.assertEqual(allow(self.store, inputs)["reason"], "store_error")
        self.assertEqual(contents(replace(self.store, scope=moved.name), "authorizations"), [])

    def test_database_busy_and_failed_commit_roll_back(self):
        inputs = packet(self.store)
        with closing(sqlite3.connect(self.store.path, isolation_level=None)) as other:
            for begin in ("BEGIN IMMEDIATE", "BEGIN"):
                other.execute(begin)
                # A reserved lock prevents BEGIN IMMEDIATE. A shared read lock
                # allows the insert but prevents COMMIT in rollback-journal mode.
                other.execute("SELECT * FROM journal").fetchall()
                r = allow(self.store, inputs)
                self.assertEqual((r["status"], r["reason"]), ("WITHHELD", "store_error"))
                self.assertEqual(r["observed_count"], None if begin.endswith("IMMEDIATE") else 1)
                other.execute("ROLLBACK")
                self.assertEqual(contents(self.store, "authorizations"), [])
        self.assertEqual(allow(self.store, inputs)["status"], "RECORDED")

    def test_second_writer_at_insert_and_after_commit(self):
        connect = sqlite3.connect
        for store in (self.store, self.legacy):
            inputs = packet(store)
            trace, outcomes = [], []

            def observe(sql):
                trace.append(sql)
                if sql.startswith("INSERT INTO authorizations") and not outcomes:
                    try:
                        store.deliver(**request_with(origin="retry"))
                    except sqlite3.OperationalError as exc:
                        outcomes.append(getattr(exc, "sqlite_errorcode", str(exc)))
                    else:
                        outcomes.append("unexpected write")

            def first_connection(*args, **kwargs):
                db = connect(*args, **kwargs)
                if not trace:
                    db.set_trace_callback(observe)
                return db

            with patch.object(sqlite3, "connect", first_connection):
                result = allow(store, inputs)
            self.assertEqual(result["status"], "RECORDED")
            self.assertIn(outcomes, ([5], ["database is locked"]))  # SQLITE_BUSY
            read = next(i for i, sql in enumerate(trace) if "FROM journal NOT INDEXED WHERE business=" in sql)
            insert = next(i for i, sql in enumerate(trace) if sql.startswith("INSERT INTO authorizations"))
            self.assertLess(trace.index("BEGIN IMMEDIATE"), read)
            self.assertLess(read, insert)
            self.assertLess(insert, trace.index("COMMIT"))
            self.assertEqual(len(contents(store)), 1)
            self.assertEqual(len(contents(store, "authorizations")), 1)
            replay = store.deliver(**request_with(origin="retry"))
            unique = store.policy == "unique"
            self.assertEqual(replay["status"], "REPLAYED" if unique else "INSERTED")
            self.assertEqual(len(contents(store)), 1 if unique else 2)
            self.assertEqual(len(contents(store, "authorizations")), 1)
