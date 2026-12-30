"""Offline retry check for a trusted Python writer. Also shipped as writer_check.py."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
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


def reference_writer(db, key, payload):
    """Example for this fixture. Serialize the lookup and insert on one connection."""
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT payload FROM deliveries WHERE business_key = ?", (key,)).fetchone()
    if row is None:
        db.execute("INSERT INTO deliveries (business_key, payload) VALUES (?, ?)", (key, payload))
    db.commit()
    if row is not None and row[0] != payload:
        return "CONFLICT"


def _append(db, key, payload):
    db.execute("INSERT INTO deliveries (business_key, payload) VALUES (?, ?)", (key, payload))
    db.commit()


def _read(path):
    # Use a new read-only connection after closing the writer. Never trust its return count.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        count, = db.execute("SELECT count(*) FROM deliveries").fetchone()
        rows = db.execute("SELECT id, business_key, payload FROM deliveries ORDER BY id LIMIT 3").fetchall()
        changes = db.execute("SELECT operation FROM changes ORDER BY rowid LIMIT 3").fetchall()
        return count, rows, changes


def _judge(step, rows, changes, previous, expected, conflict):
    if step["observed_rows"] != len(expected):
        if step["delivery"] == 2 and sum(key == _FIRST[0] for _, key, _ in rows) > 1:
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
    steps = []

    def result(status, reason):
        return dict(status=status, reason=reason, hint=_HINTS[reason], steps=steps)

    if not callable(write):
        return result("ERROR", "not_connected")
    try:
        with TemporaryDirectory(prefix="butdidit-writer-") as folder:
            path = Path(folder).resolve() / "fixture.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(_SCHEMA)
            previous = []
            for number, (name, request, expected) in enumerate(_STEPS, 1):
                step = dict(delivery=number, action=name, key=request[0],
                            expected_rows=len(expected), observed_rows=None, row_ids=[])
                steps.append(step)
                problem = None
                with closing(sqlite3.connect(path, timeout=1)) as db:
                    try:
                        reply = write(db, *request)
                        pending = db.in_transaction
                    except NotImplementedError:
                        problem = "not_connected"
                    except (Exception, SystemExit):
                        problem = "writer_error"
                # A writer can raise *after* committing. Capture that evidence,
                # without treating a missing reply as a successful callback.
                count, rows, changes = _read(path)
                step.update(observed_rows=count, row_ids=[row[0] for row in rows])
                if problem:
                    return result("ERROR", problem)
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
            evidence += " [first three IDs shown]"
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
    parser = argparse.ArgumentParser(description="Check your trusted SQLite writer in a temporary database.")
    parser.add_argument("--demo", action="store_true", help="run only the two built-in writers")
    parser.add_argument("--json", action="store_true", help="print a machine-readable report")
    args = parser.parse_args()
    if args.demo:
        return demo(args.json)
    report = check_writer(write)
    print(json.dumps(dict(mode="writer", **report)) if args.json else format_report(report))
    return {"PASS": 0, "FAIL": 1, "ERROR": 2}[report["status"]]
