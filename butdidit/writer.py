"""Offline retry check for a trusted Python writer. Also shipped as writer_check.py."""

import argparse
from contextlib import closing, nullcontext, redirect_stdout
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

# The table deliberately has no unique business key. A plain INSERT must fail this test.
_SCHEMA = """
CREATE TABLE deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    business_key TEXT NOT NULL,
    payload BLOB NOT NULL
);
CREATE TABLE changes (operation TEXT NOT NULL);
CREATE TRIGGER added AFTER INSERT ON deliveries
    BEGIN INSERT INTO changes VALUES ('insert'); END;
CREATE TRIGGER removed AFTER DELETE ON deliveries
    BEGIN INSERT INTO changes VALUES ('delete'); END;
CREATE TRIGGER changed AFTER UPDATE ON deliveries
    WHEN NEW.id IS NOT OLD.id OR NEW.business_key IS NOT OLD.business_key
        OR NEW.payload IS NOT OLD.payload
    BEGIN INSERT INTO changes VALUES ('update'); END;
"""

# The fourth delivery reuses the original key with a different payload.
_FIRST = ("order-7", b"ready")
_OTHER = ("order-8", b"ready")
_STEPS = (
    ("first write", _FIRST, (_FIRST,)),
    ("retry after commit", _FIRST, (_FIRST,)),
    ("different key", _OTHER, (_FIRST, _OTHER)),
    ("key conflict", ("order-7", b"changed"), (_FIRST, _OTHER)),
)

_HINTS = {
    "not_connected": "Replace write() in try_writer.py with your SQLite writer.",
    "writer_error": "Check the callback, table names and transaction handling. No pass recorded.",
    "connection_unavailable": "Leave the supplied connection open so its transaction can be checked.",
    "evidence_error": "Check the fixture and its read access. No pass recorded.",
    "open_transaction": "Finish the transaction before returning. Pending changes were rolled back.",
    "duplicate_write": "Reuse the committed row when the business key and payload match.",
    "wrong_count": "Commit one row per distinct business key. A reply alone is insufficient.",
    "changed_data": "Preserve each original row ID, business key and payload.",
    "extra_change": "Leave existing rows intact. Avoid replacing or deleting and reinserting them.",
    "missing_conflict": "Return 'CONFLICT' for changed bytes under an existing key.",
    "unexpected_conflict": "Accept a new key and a replay of the original payload.",
    "passed": "All four deliveries matched the SQLite fixture. Other retry paths remain untested.",
}


class WriterNotConnected(Exception):
    """The exported starter still has its placeholder body."""


def _error_type(exc):
    # Never copy exception messages or application-defined class names into a report.
    known = (sqlite3.IntegrityError, sqlite3.OperationalError, sqlite3.ProgrammingError,
             sqlite3.Error, NotImplementedError, TypeError, ValueError, AttributeError,
             TimeoutError, OSError, SystemExit)
    return next((kind.__name__ for kind in known if isinstance(exc, kind)), "Exception")


def reference_writer(db, key, payload):
    """Serialize the decision. Release unchanged work without committing a write lock."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM deliveries WHERE business_key = ?", (key,)).fetchone()
        if row is not None:
            db.rollback()
            return "CONFLICT" if row[0] != payload else None
        db.execute("INSERT INTO deliveries (business_key, payload) VALUES (?, ?)", (key, payload))


def lookup_first(db, key, payload):
    """Intentionally unsafe diagnostic. The lookup can go stale before INSERT."""
    with db:
        row = db.execute("SELECT payload FROM deliveries WHERE business_key = ?", (key,)).fetchone()
        if row is not None:
            db.rollback()
            return "CONFLICT" if row[0] != payload else None
        db.execute("INSERT INTO deliveries (business_key, payload) VALUES (?, ?)", (key, payload))


def _append(db, key, payload):
    db.execute("INSERT INTO deliveries (business_key, payload) VALUES (?, ?)", (key, payload))
    db.commit()


def _read(path, key):
    # Use a new read-only connection after closing the writer. Never trust its return count.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        # Classify a duplicate even if unrelated rows occupy the first three IDs.
        count, matching = db.execute(
            "SELECT count(*), count(CASE WHEN business_key = ? THEN 1 END) FROM deliveries",
            (key,),
        ).fetchone()
        rows = db.execute("SELECT id, business_key, payload FROM deliveries ORDER BY id LIMIT 3").fetchall()
        changes = db.execute("SELECT operation FROM changes ORDER BY rowid LIMIT 3").fetchall()
        return count, matching, rows, changes


def _judge(step, rows, changes, previous, expected, conflict):
    if step["observed_rows"] != len(expected):
        if step["delivery"] == 2 and step["matching_rows"] > 1:
            return "duplicate_write"
        return "wrong_count"
    # A writer can assign an unused ID below the first one. Compare the records,
    # not their positions. The count above rules out extra copies.
    if not set(previous).issubset(rows) or {r[1:] for r in rows} != set(expected):
        return "changed_data"
    if changes != [("insert",)] * len(expected):
        return "extra_change"
    if step["delivery"] == 4 and not conflict:
        return "missing_conflict"
    if step["delivery"] != 4 and conflict:
        return "unexpected_conflict"
    return None


def check_writer(write):
    """Exercise trusted write(db, key, payload) in a new SQLite file. Stop on first failure.

    The writer owns commit/rollback. Return 'CONFLICT' only for the changed payload.
    This is an in-process test, not isolation for arbitrary code or a production guarantee.
    """
    return _exercise(write, details=False)


def _exercise(write, *, details, temp_root=None):
    steps = []

    def result(status, reason):
        return dict(status=status, reason=reason, hint=_HINTS[reason], steps=steps)

    if not callable(write):
        return result("ERROR", "not_connected")
    try:
        with TemporaryDirectory(prefix="butdidit-writer-", dir=temp_root) as folder:
            path = Path(folder).resolve() / "fixture.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(_SCHEMA)
            previous = []
            for number, (name, request, expected) in enumerate(_STEPS, 1):
                step = dict(delivery=number, action=name, key=request[0],
                            expected_rows=len(expected), observed_rows=None, matching_rows=None, row_ids=[])
                steps.append(step)
                problem = pending = reply = None
                with closing(sqlite3.connect(path, timeout=1)) as db:
                    try:
                        reply = write(db, *request)
                        if not details:
                            pending = db.in_transaction
                    except WriterNotConnected:
                        problem = "not_connected"
                    except (Exception, SystemExit) as exc:
                        problem = "writer_error"
                        step["error_type"] = _error_type(exc)
                    if details:
                        try:
                            pending = db.in_transaction
                        except sqlite3.Error:
                            pass
                        observed = "CONFLICT" if type(reply) is str and reply == "CONFLICT" else "RETURN"
                        if problem:
                            observed = "NOT_CONNECTED" if problem == "not_connected" else "ERROR"
                        step.update(open_transaction=pending, reply=observed, changes_match=None)
                # A writer can raise *after* committing. Capture that evidence,
                # without treating a missing reply as a successful callback.
                count, matching, rows, changes = _read(path, request[0])
                step.update(observed_rows=count, matching_rows=matching, row_ids=[row[0] for row in rows])
                if details:
                    step["changes_match"] = changes == [("insert",)] * len(expected)
                if problem:
                    return result("ERROR", problem)
                if pending is None:
                    return result("UNKNOWN", "connection_unavailable")
                if pending:
                    return result("FAIL", "open_transaction")
                conflict = type(reply) is str and reply == "CONFLICT"
                reason = _judge(step, rows, changes, previous, expected, conflict)
                if reason:
                    return result("FAIL", reason)
                previous = rows
    except (OSError, ValueError, sqlite3.Error):
        return result("ERROR", "evidence_error")
    return result("PASS", "passed")


def format_report(report):
    """Describe the first failed delivery without printing payloads or exception text."""
    title = ("SQLITE RETRY CHECK" if report["status"] == "PASS"
             else report["reason"].replace("_", " ").upper())
    lines = [f"{report['status']}   {title}"]
    for step in report["steps"]:
        seen = step["observed_rows"]
        ids = ", ".join(map(str, step["row_ids"])) or "none"
        evidence = "unavailable" if seen is None else f"{seen} (row IDs: {ids})"
        if seen is not None and seen > len(step["row_ids"]):
            evidence += f" [first three IDs shown, {step['matching_rows']} for this key]"
        if "error_type" in step:
            evidence += f" - callback error ({step['error_type']})"
        lines.append(f"  {step['delivery']}. {step['action']} [{step['key']}]  "
                     f"expected {step['expected_rows']} total, observed {evidence}")
    return "\n".join([*lines, report["hint"]])


def demo(as_json):
    """A successful demonstration includes one expected failure."""
    broken, safe = check_writer(_append), check_writer(reference_writer)
    ok = broken["reason"] == "duplicate_write" and safe["status"] == "PASS"
    if as_json:
        print(json.dumps(dict(mode="demo", reproduced=ok, append_only=broken, reference=safe)))
    else:
        print("Built-in examples only. Your writer was not run.")
        print("\nAppend only (expected failure)\n" + format_report(broken))
        print("\nReuse the original row\n" + format_report(safe))
        print("\nDemo reproduced." if ok else "\nUnexpected demo result.")
    return 0 if ok else 2


def main(write):
    """Entry point for the portable test. The default always checks the user's callback."""
    parser = argparse.ArgumentParser(description="Check your trusted SQLite writer in a temporary database.",
                                     allow_abbrev=False)
    parser.add_argument("--demo", action="store_true", help="run only the two built-in writers")
    parser.add_argument("--json", action="store_true", help="print a machine-readable report")
    args = parser.parse_args()
    if args.demo:
        return demo(args.json)
    # Ordinary debug prints from a connected writer must not corrupt JSON on stdout.
    with redirect_stdout(sys.stderr) if args.json else nullcontext():
        report = check_writer(write)
    print(json.dumps(dict(mode="writer", **report)) if args.json else format_report(report))
    return {"PASS": 0, "FAIL": 1, "ERROR": 2}[report["status"]]
