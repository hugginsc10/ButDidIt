"""Optional existing-key check while another connection reserves SQLite's writer.

This is a separate availability policy. A callback that never writes can pass it.
Use the standard writer checks as well. Only load trusted local Python files.
"""
import argparse
from contextlib import closing
import json
from os.path import samestat
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from . import contention as reader, writer
else:  # Portable kit
    import writer_contention as reader
    import writer_check as writer


_BUSY_MS = 50
_LONG = bytes(range(256)) * 20 + b"\xff"
_BINARY = b"\x00\xff\x91\x81"
_SEEDS = (("receiv'er #\u03a9-07", b""), ("CONFLICT", _BINARY), ("delta:\U0001f680", _LONG))
_CHANGED = (_BINARY, b"", _LONG[:-1] + b"\x92")
_NAMES = ("empty", "binary", "long")
_CASES = {
    ("changed_" if changed else "same_") + name:
    (key, _CHANGED[i] if changed else value, "CONFLICT" if changed else "RETURN")
    for changed in (False, True)
    for i, (name, (key, value)) in enumerate(zip(_NAMES, _SEEDS))
}
_ERRORS = (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error, subprocess.SubprocessError)


def read_first(db, key, payload):
    """Example for immutable deliveries. Recheck a miss after reserving the writer."""
    row = db.execute("SELECT payload FROM deliveries WHERE business_key = ?", (key,)).fetchone()
    if row is not None:
        return "CONFLICT" if row[0] != payload else None
    # reference_writer takes BEGIN IMMEDIATE and repeats the lookup before inserting.
    return writer.reference_writer(db, key, payload)


def _example(name, events):
    def mark(value):
        events.append("RETURN_EXPRESSION")
        return value

    def context(db, key, payload):
        with db:
            value = reader._delivery(db, key, payload, "context")
            if value == "CONFLICT":
                return mark("CONFLICT")
            return value

    return {"context": context, "rollback": writer.reference_writer, "recheck": read_first}[name]


def _worker(job):
    key, payload, _ = _CASES[job["case"]]
    events = None
    if "example" in job:
        events = []
        write, missing = _example(job["example"], events), (writer.WriterNotConnected,)
    else:
        write, missing = reader._load(job)
    reader._call(job, write, missing, key, payload, _BUSY_MS, events=events)


def _seed(path):
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise sqlite3.OperationalError
        db.executescript(writer._SCHEMA)
        db.executemany("INSERT INTO deliveries(business_key, payload) VALUES (?, ?)", _SEEDS)
        db.commit()
        return reader._shape(db)


def _inspect(path, shape):
    # Let SQLite restore any hot journal after a worker exits. Never create a missing file.
    if path.with_name(path.name + "-journal").exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db:
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        actual = reader._shape(db)
        intact = (actual == shape and db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
                  and db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",))
        # A changed table definition is already an observed failure. Do not
        # read renamed, missing, or incompatible columns to infer a count.
        if [r for r in actual if r[0] == "table"] != [r for r in shape if r[0] == "table"]:
            return dict(unchanged=False, observed_rows=None, row_ids=None)
        count = db.execute("SELECT count(*) FROM deliveries").fetchone()[0]
        rows = db.execute("SELECT id, business_key, payload FROM deliveries ORDER BY id LIMIT 4").fetchall()
        same = rows == [(i, *row) for i, row in enumerate(_SEEDS, 1)]
        operations = db.execute("SELECT operation FROM changes ORDER BY rowid LIMIT 4").fetchall()
        sequence = db.execute("SELECT name, seq FROM sqlite_sequence LIMIT 2").fetchall()
    unchanged = (intact and count == 3 and same and operations == [("insert",)] * 3
                 and sequence == [("deliveries", 3)])
    return dict(unchanged=unchanged, observed_rows=count, row_ids=[row[0] for row in rows])


def _judge(step):
    reply = step["reply"]
    if reply in ("NOT_CONNECTED", "SETUP_ERROR", "SETUP_TIMEOUT"):
        return "ERROR", reply.lower()
    if step["lock_verified"] is not True or step["unchanged"] is None:
        return "UNKNOWN", "evidence_error"
    if step["unchanged"] is False:
        return "FAIL", "unexpected_state"
    if reply in ("WORKER_ERROR", "TIMEOUT"):
        return "UNKNOWN", reply.lower()
    if step["open_transaction"] is None:
        return "UNKNOWN", "connection_unavailable"
    if step["open_transaction"]:
        return "FAIL", "open_transaction"
    if reply == "ERROR":
        return "ERROR", "writer_error"
    if type(step["total_changes"]) is not int or not step["statements"]:
        return "UNKNOWN", "missing_result"
    if step["total_changes"] != 0:
        return "FAIL", "unexpected_change"
    if reply == "BUSY":
        return "FAIL", step["lock"] + "_busy"
    if reply != step["expected"]:
        return "FAIL", "unexpected_reply"
    return "PASS", "matched"


def _step(folder, target, case, lock, deadline_ms):
    result = dict(case=case, lock=lock, expected=_CASES[case][2], reply=None, error_type=None,
                  open_transaction=None, statements=None, total_changes=None, lock_verified=False,
                  unchanged=None, observed_rows=None, row_ids=None)
    try:
        work = folder / (lock + "-" + case)
        work.mkdir()
        path = work / "deliveries.db"
        shape = _seed(path)
        identity = path.stat()
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as other:
            if lock == "writer":
                other.execute("BEGIN IMMEDIATE")
            elif lock == "reader":  # Demonstration only
                other.execute("BEGIN DEFERRED")
            if (other.execute("SELECT count(*) FROM deliveries").fetchall() != [(3,)]
                    or other.in_transaction != (lock != "free")):
                raise sqlite3.OperationalError
            job = dict(target, writer_lock=True, case=case, database=str(path), folder=str(work))
            result.update(reader._invoke(job, deadline_ms, module=__name__))
            result["lock_verified"] = (other.in_transaction == (lock != "free")
                                       and other.total_changes == 0 and samestat(path.stat(), identity))
            other.rollback()
        result.update(_inspect(path, shape))
        result["status"], result["reason"] = _judge(result)
    except _ERRORS:
        result.update(status="UNKNOWN", reason="evidence_error")
    return result


def _validate_deadline(deadline_ms):
    if type(deadline_ms) is not int or not 500 <= deadline_ms <= 60000:
        raise ValueError("Use an integer deadline from 500 to 60000 ms.")


def check_writer_lock(writer_file, *, deadline_ms=reader.DEFAULT_MS):
    """Test identical and conflicting deliveries for pre-existing keys only.

    A new interpreter loads the trusted file for each call. The default three
    checks remain separate. This test alone cannot establish insert safety.
    """
    _validate_deadline(deadline_ms)
    steps = []
    report = dict(mode="writer_lock", status="ERROR", reason="setup_error", steps=steps,
                  deadline_ms=deadline_ms, busy_timeout_ms=_BUSY_MS, journal="DELETE")
    try:
        target = reader._target(writer_file)
        with TemporaryDirectory(prefix="butdidit-reservation-") as tmp:
            folder = Path(tmp).resolve()
            for lock in ("free", "writer"):
                for case in _CASES:
                    step = _step(folder, target, case, lock, deadline_ms)
                    steps.append(step)
                    if step["status"] in ("ERROR", "UNKNOWN"):
                        return dict(report, status=step["status"], reason=step["reason"])
    except _ERRORS:
        return report
    issue = next((s for s in steps if s["status"] != "PASS"), None)
    if issue:
        return dict(report, status=issue["status"], reason=issue["reason"])
    if len(steps) != 12:
        return dict(report, status="UNKNOWN", reason="missing_result")
    return dict(report, status="PASS", reason="matched")


def _describe(report):
    lines = [f"{report['status']}   writer_lock   {report['reason']}",
             "Existing keys only. Run --all separately to test new deliveries and overlapping writes."]
    for step in report["steps"]:
        tx = {True: "open", False: "closed", None: "unknown"}[step["open_transaction"]]
        state = {True: "unchanged", False: "changed", None: "unknown"}[step["unchanged"]]
        lock = "writer reserved" if step["lock"] == "writer" else "no lock"
        lines.append(f"  {lock}   {step['case']}   expected {step['expected']}, "
                     f"observed {step['reply'] or 'unknown'}   transaction {tx}   "
                     f"rows {state}   {step['status']} | {step['reason']}")
    if report["reason"] == "not_connected":
        lines.append("Replace the write() placeholder with trusted SQLite code.")
    if report["reason"] == "setup_error":
        lines.append("Check the Python file, imports and write(db, key, payload) entry point.")
    if report["reason"] == "writer_busy":
        lines.append("Another writer held the reservation. For immutable keys, read first and "
                     "recheck a miss under BEGIN IMMEDIATE before inserting.")
    return "\n".join(lines)


_DEMO = {
    "context": (("BEGIN", "SELECT", "RETURN_EXPRESSION", "COMMIT"),
                ("BEGIN", "SELECT", "RETURN_EXPRESSION", "COMMIT", "ROLLBACK"), ("BEGIN",)),
    "rollback": (("BEGIN", "SELECT", "ROLLBACK"), ("BEGIN", "SELECT", "ROLLBACK"), ("BEGIN",)),
    "recheck": (("SELECT",), ("SELECT",), ("SELECT",)),
}
_LOCKS = ("free", "reader", "writer")


def _reproduced(name, steps):
    if len(steps) != 3:
        return False
    for step, lock, trace in zip(steps, _LOCKS, _DEMO[name]):
        busy = lock == "reader" and name == "context" or lock == "writer" and name != "recheck"
        if (step["lock"] != lock or step["case"] != "changed_binary" or not step["lock_verified"]
                or step.get("events") != list(trace) or step["unchanged"] is not True
                or step["row_ids"] != [1, 2, 3] or step["total_changes"] != 0
                or step["open_transaction"] is not False
                or step["expected"] != "CONFLICT" or step["reply"] != ("BUSY" if busy else "CONFLICT")
                or step["reason"] != (lock + "_busy" if busy else "matched")
                or step["status"] != ("FAIL" if busy else "PASS")):
            return False
    return True


def run_cli(script, as_json, deadline_ms):
    if script is not None:
        report = check_writer_lock(script, deadline_ms=deadline_ms)
        print(json.dumps(report) if as_json else _describe(report))
        return {"PASS": 0, "FAIL": 1}.get(report["status"], 2)
    _validate_deadline(deadline_ms)
    examples = {}
    try:
        for name in _DEMO:
            with TemporaryDirectory(prefix="butdidit-return-") as tmp:
                examples[name] = [_step(Path(tmp).resolve(), {"example": name}, "changed_binary",
                                        lock, deadline_ms) for lock in _LOCKS]
    except _ERRORS:
        examples.clear()
    ok = bool(examples) and all(_reproduced(name, steps) for name, steps in examples.items())
    if as_json:
        print(json.dumps(dict(mode="writer_lock_demo", reproduced=ok, examples=examples,
                              journal="DELETE", busy_timeout_ms=_BUSY_MS, deadline_ms=deadline_ms)))
    else:
        print("CONFLICT vs BUSY   |   Synthetic SQLite examples. Your code was not run.")
        print("Existing key, different bytes. Expect CONFLICT. SQL events show attempts.")
        for name, steps in examples.items():
            print(f"\n{name.upper()}")
            for step in steps:
                trace = " -> ".join(step.get("events", [])) or "no trace"
                print(f"  {step['lock']:6}   {trace}   |   caller got {step['reply'] or 'unknown'}")
        if ok:
            print("\nDemo reproduced. All nine calls left the same three rows intact.")
            print("A reader can block COMMIT after the return expression. A reserved writer blocks BEGIN.")
        else:
            print("\nUnexpected demo result. Check SQLite support and the worker deadline.")
    return 0 if ok else 2


def portable(script):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--writer-lock", action="store_true", required=True)
    parser.add_argument("--deadline-ms", type=reader.deadline_arg, default=reader.DEFAULT_MS)
    parser.add_argument("--demo", action="store_true", help="run just the three built-in examples")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    return run_cli(None if args.demo else script, args.json, args.deadline_ms)
