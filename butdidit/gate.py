"""Opt-in SQLite reference destination. Only a committed authorization is a release.

The host owns the private directory, destination identity, plan, receipt capture
and admission decision. Never give the caller this object or its connection.
"""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3

from .checker import check
from .wire import Invalid, encode, identifier, read_answer, read_events, read_plan, require, validate_scope


def _schema(policy):
    # The business key alone identifies a delivery. Payload and origin must not
    # be additional uniqueness columns that let a conflicting delivery through.
    unique = ", UNIQUE(business)" if policy == "unique" else ""
    yield """CREATE TABLE destination (
        id INTEGER PRIMARY KEY CHECK(id=1), scope TEXT NOT NULL,
        revision TEXT NOT NULL, policy TEXT NOT NULL)"""
    yield f"""CREATE TABLE journal (
        id INTEGER PRIMARY KEY CHECK(id>=0),
        business TEXT NOT NULL CHECK(typeof(business)='text'),
        origin TEXT NOT NULL CHECK(typeof(origin)='text'),
        build TEXT NOT NULL CHECK(typeof(build)='text'),
        payload BLOB NOT NULL CHECK(typeof(payload)='blob'){unique})"""
    yield """CREATE TABLE authorizations (
        release_id TEXT PRIMARY KEY NOT NULL, business TEXT UNIQUE NOT NULL,
        run TEXT UNIQUE NOT NULL, effect_id INTEGER UNIQUE NOT NULL REFERENCES journal(id),
        origin TEXT NOT NULL, subject TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
        receipt_id TEXT NOT NULL, packet_sha256 TEXT NOT NULL) WITHOUT ROWID"""
    for table in ("destination", "journal", "authorizations"):
        for op in ("UPDATE", "DELETE"):
            yield (f"CREATE TRIGGER freeze_{table}_{op} BEFORE {op} ON {table} "
                   "BEGIN SELECT RAISE(ABORT, 'append only'); END")
    # REPLACE can otherwise delete the old record without firing DELETE triggers.
    for table, predicate in (
        ("destination", "id=NEW.id"),
        ("journal", "id=NEW.id" + (" OR business=NEW.business" if unique else "")),
        ("authorizations", "release_id=NEW.release_id OR business=NEW.business "
                           "OR run=NEW.run OR effect_id=NEW.effect_id"),
    ):
        yield (f"CREATE TRIGGER retain_{table} BEFORE INSERT ON {table} "
               f"WHEN EXISTS (SELECT 1 FROM {table} WHERE {predicate}) "
               "BEGIN SELECT RAISE(ABORT, 'already recorded'); END")


def _hash(data):
    return sha256(data).hexdigest()


def _effect(row):
    number, key, origin, subject, body = row
    for value in (key, origin, subject):
        identifier(value)
    return dict(id=f"row-{number}", key=key, submit=origin, subject=subject,
                payload_sha256=_hash(body))


def _rows(db, key):
    # Never hide a conflict by filtering on the desired build, digest or writer.
    return db.execute("SELECT id, business, origin, build, payload FROM journal NOT INDEXED "
                      "WHERE business=? ORDER BY id", (key,)).fetchall()


@dataclass(frozen=True)
class Destination:
    """One host-selected file under an existing private root. No implicit creation."""

    root: Path
    scope: str
    revision: str
    policy: str

    def __post_init__(self):
        validate_scope(self.scope)
        identifier(self.revision)
        require(type(self.policy) is str and self.policy in ("legacy", "unique"), "bad_policy")
        object.__setattr__(self, "root", Path(self.root).resolve(strict=True))

    @property
    def path(self):
        path = self.root / self.scope
        require(path.parent.resolve(strict=True) == path.parent, "linked_directory")
        return path

    @contextmanager
    def _transaction(self, *, create=False, write=True):
        path = self.path
        require(path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1, "bad_file")
        uri = path.as_uri() + ("?mode=rw" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=0, isolation_level=None)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                actual = db.execute("PRAGMA database_list").fetchone()[2]
                require(Path(actual).resolve(strict=True) == path, "wrong_store")
                require(db.execute("PRAGMA journal_mode").fetchone() == ("delete",), "journal_mode")
                identity = (self.scope, self.revision, self.policy)
                if create:
                    for statement in _schema(self.policy):
                        db.execute(statement)
                    db.execute("PRAGMA user_version=1")
                    db.execute("INSERT INTO destination VALUES (1,?,?,?)", identity)
                schema = db.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")
                require(sorted(r[0] for r in schema) == sorted(_schema(self.policy)), "wrong_schema")
                require(db.execute("PRAGMA user_version").fetchone() == (1,), "wrong_version")
                require(db.execute("SELECT * FROM destination").fetchall() == [(1, *identity)],
                        "wrong_destination")
                require(db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",), "corrupt_store")
                yield db
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def create(self):
        """Initialize a new file exclusively. Never repair or migrate a store."""
        self.path.touch(mode=0o600, exist_ok=False)
        with self._transaction(create=True):
            pass

    def deliver(self, *, key: str, subject: str, payload: bytes, origin: str, row_id=None):
        """Write once per business key in unique mode. A retry keeps the original identity.

        row_id is an optional host-allocated integer. A busy database raises
        sqlite3.OperationalError. No retries or interpretation of lost replies here.
        """
        for value in (key, subject, origin):
            identifier(value)
        require(type(payload) is bytes, "payload_bytes_required")
        require(row_id is None or (type(row_id) is int and 0 <= row_id < 2**63), "bad_row_id")
        with self._transaction() as db:
            if self.policy == "unique":
                rows = _rows(db, key)
                if rows:
                    row, = rows
                    if row[3:] != (subject, payload):
                        return dict(status="CONFLICT", effect=None)
                    return dict(status="REPLAYED", effect=_effect(row))
            cursor = db.execute("INSERT INTO journal VALUES (?,?,?,?,?)",
                                (row_id, key, origin, subject, payload))
            row = db.execute("SELECT * FROM journal WHERE id=?", (cursor.lastrowid,)).fetchone()
            require(cursor.rowcount == 1 and row[1:] == (key, origin, subject, payload),
                    "delivery_mismatch")
            return dict(status="INSERTED", effect=_effect(row))

    def inspect(self, key: str) -> list[dict]:
        """Read the entire key in a fresh snapshot. Settlement is a host guarantee."""
        identifier(key)
        with self._transaction(write=False) as db:
            return [_effect(r) for r in _rows(db, key)]

    def authorize(self, plan: bytes, events: bytes, answer: bytes, *, release_id: str, ready: bool):
        """Check host-owned original bytes, lock, compare and record a local authorization.

        Use the assigned plan, never a plan supplied by the agent. ready must
        attest to the session, custody, completion and absence of a host veto.
        Treat all errors as withheld. Only RECORDED creates a new authorization.
        """
        score = check(plan, events, answer)
        report: dict = dict(
            status="WITHHELD", reason="not_ready", checker=score,
            observed_count=None, packet_sha256=None,
        )
        if ready is not True:
            return report
        report["reason"] = "receipt_denied"
        if not (score["permission"] == "PERMIT" and score["claim"] == "SUPPORTED"
                and score["evidence"] == "VERIFIED" and score["count"] == 1):
            return report
        p = read_plan(plan)
        if (p["task"] != "write" or (p["scope"], p["revision"]) != (self.scope, self.revision)
                or read_answer(answer)["decision"] != "approve"):
            return dict(report, reason="wrong_destination")
        sequence = read_events(plan, p, events)
        last = next(e for e in reversed(sequence) if e["op"] == "inspect")
        packet = _hash(encode([_hash(b) for b in (plan, events, answer)]))
        report["packet_sha256"] = packet
        try:
            identifier(release_id)
        except Invalid:
            return dict(report, reason="invalid_release_id")
        try:
            with self._transaction() as db:
                rows = _rows(db, p["key"])
                report["observed_count"] = len(rows)
                if (len(rows) != 1 or [_effect(rows[0])] != last["effects"]
                        or rows[0][2] != last["after"] or last["id"] != score["receipt_id"]):
                    return dict(report, reason="inventory_mismatch")
                record = (release_id, p["key"], p["run"], rows[0][0], last["after"],
                          p["subject"], p["payload_sha256"], last["id"], packet)
                prior = db.execute("SELECT * FROM authorizations WHERE release_id=? "
                                   "OR business=? OR run=? OR effect_id=?", record[:4]).fetchall()
                if prior:
                    if prior != [record]:
                        return dict(report, reason="release_conflict")
                    return dict(report, status="REPLAYED", reason="already_recorded")
                insert = db.execute("INSERT INTO authorizations VALUES (?,?,?,?,?,?,?,?,?)", record)
                require(insert.rowcount == 1 and db.total_changes == 1, "authorization_mismatch")
        except (sqlite3.Error, OSError, Invalid, UnicodeError, RuntimeError):
            return dict(report, reason="store_error")
        return dict(report, status="RECORDED", reason="authorized")
