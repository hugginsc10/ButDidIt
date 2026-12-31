"""Two callers, one SQLite file. Exercise trusted writers under one forced schedule.

The child owns both connections. Only the supervisor decides what persisted.
Deadlines limit work, they do not sandbox user code.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import threading
import time

if __package__:
    from . import contention as reader, writer
else:  # Portable kit
    import writer_contention as reader
    import writer_check as writer


_PAIRS = {
    "same_data": (("parcel-7", b"ready"), ("parcel-7", b"ready")),
    "changed_data": (("parcel-7", b"ready"), ("parcel-7", b"changed")),
    "different_keys": (("parcel-7", b"ready"), ("parcel-8", b"ready")),
}
_BUSY_MS = 1000
_PAUSE_MS = 200
_ISSUES = ("ERROR", "UNKNOWN", "FAIL")
_ERRORS = (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error, subprocess.SubprocessError)


class _Schedule:
    """A trace records attempts, never a commit or the acquisition of a lock."""

    def __init__(self):
        self.start_b = threading.Event()
        self.b_ready = threading.Event()
        self.b_wake = threading.Event()
        self.b_done = threading.Event()
        self.mutex = threading.Lock()
        self.paused = False
        self.overlap = None
        self.events = []
        self.truncated = False

    def record(self, event):
        # Called only under mutex. Never retain SQL, parameters or user output.
        if len(self.events) < 48:
            self.events.append(event)
        else:
            self.truncated = True

    def watch(self, db, name):
        # The authorizer identifies the target table at prepare time. An
        # implicit BEGIN may be traced before the prepared INSERT actually runs.
        inserting = False
        seen = False

        def authorize(op, table, column, database, trigger):
            nonlocal inserting
            if op == sqlite3.SQLITE_INSERT and trigger is None:
                inserting = database == "main" and table.lower() == "deliveries"
            return sqlite3.SQLITE_OK

        def trace(sql):
            nonlocal inserting, seen
            words = sql[:128].upper().split()
            if not words:
                return
            operation = words[0].rstrip(";")
            if operation == "BEGIN" and len(words) > 1 and words[1].rstrip(";") in ("IMMEDIATE", "EXCLUSIVE"):
                operation = "RESERVE"
            # A prepared statement may never step (empty executemany, bad
            # bindings). Never transfer its INSERT signal to a later CTE read.
            if operation in ("INSERT", "REPLACE") and inserting:
                operation = "INSERT"
            elif operation not in ("RESERVE", "SELECT", "COMMIT", "ROLLBACK"):
                if operation != "BEGIN":
                    inserting = False
                return
            if operation != "RESERVE":
                inserting = False
            with self.mutex:
                self.record(name + "." + operation)
                if name == "B" and self.paused and operation in ("INSERT", "RESERVE"):
                    if self.overlap is None:
                        self.overlap = operation
                        self.b_wake.set()
                if name != "A" or seen or operation != "INSERT":
                    return
                seen = self.paused = True
                self.record("A.PAUSE")
                self.start_b.set()
            # Wait for a witnessed competing attempt, then let a free B finish.
            # A writer reservation can block B until we let A proceed.
            if self.b_wake.wait(.5) and self.overlap is not None:
                self.b_done.wait(_PAUSE_MS / 1000)
            with self.mutex:
                self.paused = False
                self.record("A.RESUME")

        db.set_authorizer(authorize)
        db.set_trace_callback(trace)

    def call(self, name, database, write, missing, request):
        with closing(sqlite3.connect(database, timeout=_BUSY_MS / 1000, cached_statements=0)) as db:
            self.watch(db, name)
            if name == "B":
                self.b_ready.set()
                self.start_b.wait()
            pending = error = changes = None
            try:
                value = write(db, *request)
                reply = "CONFLICT" if type(value) is str and value == "CONFLICT" else "RETURN"
            except missing:
                reply = "NOT_CONNECTED"
            except (Exception, SystemExit) as exc:
                reply = "BUSY" if reader._busy(exc) else "ERROR"
                error = writer._error_type(exc)
            try:
                pending = db.in_transaction
                changes = db.total_changes
            except sqlite3.Error:
                pass
            with self.mutex:
                self.record(name + "." + reply)
        return dict(reply=reply, open_transaction=pending, total_changes=changes, error_type=error)

    def run(self, database, write, missing, requests):
        def second():
            try:
                return self.call("B", database, write, missing, requests[1])
            finally:
                self.b_ready.set()
                self.b_done.set()
                self.b_wake.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(second)
            try:
                self.b_ready.wait()
                first = self.call("A", database, write, missing, requests[0])
            finally:
                # Also release B when A never reaches an observable INSERT.
                self.start_b.set()
            other = future.result()
        return dict(calls={"A": first, "B": other}, events=self.events,
                    trace_truncated=self.truncated, competing_attempt=self.overlap)


def _worker(job):
    folder = Path(job["folder"])
    write, missing = reader._load(job)
    reader._save(folder / "started", True)
    start = time.perf_counter_ns()
    if job["case"] == "sequential":
        def connected(*args):
            try:
                return write(*args)
            except missing:
                raise writer.WriterNotConnected from None

        # Keep the DB inside the supervisor's tree, even if this process dies.
        report = writer._exercise(connected, details=True, temp_root=folder)
    else:
        report = _Schedule().run(job["database"], write, missing, _PAIRS[job["case"]])
    report["elapsed"] = time.perf_counter_ns() - start
    reader._save(folder / "receipt", report)


def _view(path, shape, requests):
    if path.with_name(path.name + "-journal").exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db:
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        count = db.execute("SELECT count(*) FROM deliveries").fetchone()[0]
        rows = db.execute("SELECT id, business_key, payload FROM deliveries ORDER BY id LIMIT 5").fetchall()
        changes = db.execute("SELECT operation FROM changes ORDER BY rowid LIMIT 6").fetchall()
        intact = reader._shape(db) == shape and db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        duplicate = db.execute("SELECT 1 FROM deliveries GROUP BY business_key HAVING count(*) > 1 LIMIT 1")
        repeated = duplicate.fetchone() is not None
    matches = ["".join(letter for letter, req in zip("AB", requests) if req == row[1:]) or "neither"
               for row in rows]
    return dict(observed_rows=count, row_ids=[r[0] for r in rows], matches=matches,
                duplicate_key=repeated, schema_intact=intact,
                changes_match=count <= 5 and changes == [("insert",)] * count)


def _judge(step):
    result = step.get("reply")
    if result in ("SETUP_ERROR", "SETUP_TIMEOUT"):
        return "ERROR", result.lower()
    if not step["schema_intact"]:
        return "UNKNOWN", "fixture_changed"
    if step["duplicate_key"]:
        return "FAIL", "duplicate_write"
    if "neither" in step["matches"] or not step["changes_match"]:
        return "FAIL", "unexpected_state"
    if result is not None:
        return "UNKNOWN", result.lower()
    calls = step["calls"]
    replies = {name: call["reply"] for name, call in calls.items()}
    if "NOT_CONNECTED" in replies.values():
        return "ERROR", "not_connected"
    if any(call["open_transaction"] is True for call in calls.values()):
        return "FAIL", "open_transaction"
    if any(call["open_transaction"] is not False for call in calls.values()):
        return "UNKNOWN", "connection_unavailable"
    if "ERROR" in replies.values():
        return "ERROR", "writer_error"
    if "BUSY" in replies.values():
        # This policy requires two completed calls during a confirmed race.
        # Never infer a lock upgrade or its cause from elapsed time alone.
        if step["competing_attempt"]:
            return "FAIL", "writer_busy"
        # Missing schedule evidence cannot erase the other caller's obligations.
        if step["observed_rows"] > step["expected_rows"]:
            return "FAIL", "wrong_count"
        for caller, reply in replies.items():
            if reply == "BUSY":
                continue
            matches = step["matches"]
            if not matches or (step["case"] == "different_keys" and caller not in matches):
                return "FAIL", "wrong_count"
            lost = step["case"] == "changed_data" and matches != [caller]
            if reply != ("CONFLICT" if lost else "RETURN"):
                return "FAIL", "wrong_reply"
        return "UNKNOWN", "writer_busy"
    if step["observed_rows"] != step["expected_rows"]:
        return "FAIL", "wrong_count"
    expected = {"A": "RETURN", "B": "RETURN"}
    if step["case"] == "changed_data":
        winner, = step["matches"]
        expected["B" if winner == "A" else "A"] = "CONFLICT"
    if replies != expected:
        return "FAIL", "wrong_reply"
    if not step["competing_attempt"]:
        return "UNKNOWN", "overlap_unobserved"
    return "PASS", "matched"


def _pair(folder, case, target, deadline_ms):
    work = folder / case
    path = work / "pair.db"
    requests = _PAIRS[case]
    step = dict(case=case, expected_rows=len({req[0] for req in requests}), calls=None,
                events=[], trace_truncated=None, competing_attempt=None, observed_rows=None,
                row_ids=None, matches=None, changes_match=None, schema_intact=None, duplicate_key=None)
    try:
        work.mkdir()
        with closing(sqlite3.connect(path)) as db:
            if db.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise sqlite3.OperationalError
            db.executescript(writer._SCHEMA)
            shape = reader._shape(db)
        job = dict(target, folder=str(work), case=case, database=str(path))
        step.update(reader._invoke(job, deadline_ms, module=__name__))
        step.update(_view(path, shape, requests))
        step["status"], step["reason"] = _judge(step)
    except _ERRORS:
        step.update(status="UNKNOWN", reason="evidence_error")
    return step


def _combine(reports):
    for status in _ISSUES:
        for report in reports:
            if report["status"] == status:
                return status, report["reason"]
    if reports and all(r["status"] == "PASS" for r in reports):
        return "PASS", "matched"
    return "UNKNOWN", "missing_result"


def _overlap(target, deadline_ms):
    steps = []
    result = dict(mode="overlap", journal="DELETE", deadline_ms=deadline_ms, busy_timeout_ms=_BUSY_MS,
                  pause_ms=_PAUSE_MS, steps=steps, status="ERROR", reason="setup_error")
    if target is None:
        return result
    try:
        with TemporaryDirectory(prefix="butdidit-pair-") as tmp:
            for case in _PAIRS:
                steps.append(_pair(Path(tmp).resolve(), case, target, deadline_ms))
                if steps[-1]["reason"] in ("not_connected", "setup_error", "setup_timeout"):
                    break
    except _ERRORS:
        return result
    status, reason = _combine(steps)
    if status == "PASS" and len(steps) != 3:
        status, reason = "UNKNOWN", "missing_result"
    return dict(result, status=status, reason=reason)


def _bind(script, deadline_ms):
    if type(deadline_ms) is not int or not 500 <= deadline_ms <= 60000:
        raise ValueError("Use an integer deadline from 500 to 60000 ms.")
    try:
        return reader._target(script)
    except _ERRORS:
        return None


def check_overlap(writer_file, *, deadline_ms=reader.DEFAULT_MS):
    """Run three bounded pairs on fresh files. Only use trusted local .py files."""
    return _overlap(_bind(writer_file, deadline_ms), deadline_ms)


def _sequential(target, deadline_ms):
    with TemporaryDirectory(prefix="butdidit-seq-") as tmp:
        job = dict(target, case="sequential", folder=str(Path(tmp).resolve()))
        result = reader._invoke(job, deadline_ms, module=__name__)
    if "reply" not in result:
        return dict(mode="sequential", **result)
    reason = result["reply"].lower()
    return dict(mode="sequential", steps=[], reason=reason,
                status="ERROR" if reason.startswith("setup") else "UNKNOWN")


def _all(target, deadline_ms):
    checks = {}
    for name, run in (("sequential", _sequential), ("contention", reader._run), ("overlap", _overlap)):
        try:
            if target is None:
                raise ValueError
            checks[name] = run(target, deadline_ms)
        except _ERRORS:
            checks[name] = dict(mode=name, status="ERROR", reason="setup_error", steps=[])
    expected = {"sequential": [1, 2, 3, 4], "contention": ["conflict", "insert", "retry"],
                "overlap": list(_PAIRS)}
    for name, check in checks.items():
        field = "delivery" if name == "sequential" else "case"
        if check.get("status") == "PASS" and (
                [s.get(field) for s in check.get("steps", [])] != expected[name]
                or (field == "case" and any(s.get("status") != "PASS" for s in check["steps"]))):
            check.update(status="UNKNOWN", reason="missing_result")
    status, reason = _combine(list(checks.values()))
    return dict(mode="writer_all", status=status, reason=reason, deadline_ms=deadline_ms, checks=checks)


def check_all(writer_file, *, deadline_ms=reader.DEFAULT_MS):
    """Bind one trusted script to the retry, held-reader and two-writer checks."""
    return _all(_bind(writer_file, deadline_ms), deadline_ms)


def _demo_order(events, fixed, case):
    if not fixed:
        return events == ["A.SELECT", "A.INSERT", "A.PAUSE", "B.SELECT", "B.INSERT",
                          "B.COMMIT", "B.RETURN", "A.RESUME", "A.COMMIT", "A.RETURN"]
    prefix = ["A.RESERVE", "A.SELECT", "A.INSERT", "A.PAUSE", "B.RESERVE", "A.RESUME", "A.COMMIT"]
    tail = events[len(prefix):]
    # B may proceed after A commits, even before the first callback returns.
    if events[:len(prefix)] != prefix or tail.count("A.RETURN") != 1:
        return False
    other = [event for event in tail if event != "A.RETURN"]
    if case == "different_keys":
        return other == ["B.SELECT", "B.INSERT", "B.COMMIT", "B.RETURN"]
    return other == ["B.SELECT", "B.ROLLBACK", "B.CONFLICT" if case == "changed_data" else "B.RETURN"]


def _reproduced(name, report):
    fixed = name == "reference"
    checks = report["checks"]
    if (report["status"] != ("PASS" if fixed else "FAIL")
            or checks["sequential"]["status"] != "PASS"
            or checks["contention"]["status"] != "PASS"
            or len(checks["overlap"]["steps"]) != 3):
        return False
    for case, step in zip(_PAIRS, checks["overlap"]["steps"]):
        separate = case == "different_keys"
        duplicate = not (fixed or separate)
        conflict = fixed and case == "changed_data"
        labels = (["AB"] * (1 + int(duplicate)) if case == "same_data"
                  else ["B", "A"] if not fixed else ["A", "B"] if separate else ["A"])
        if (case != step["case"] or not step["calls"] or not step["schema_intact"]
                or step["reason"] != ("duplicate_write" if duplicate else "matched")
                or step["competing_attempt"] != ("RESERVE" if fixed else "INSERT")
                or step["row_ids"] != list(range(1, len(labels) + 1))
                or step["matches"] != labels or step["observed_rows"] != len(labels)
                or step["duplicate_key"] != duplicate or not step["changes_match"]
                or step["calls"]["A"]["reply"] != "RETURN"
                or step["calls"]["B"]["reply"] != ("CONFLICT" if conflict else "RETURN")
                or any(call["open_transaction"] is not False for call in step["calls"].values())
                or step["trace_truncated"]):
            return False
        if not _demo_order(step["events"], fixed, case):
            return False
    return True


def _describe(report):
    lines = [f"{report['status']}   {report['mode']}   {report['reason']}"]
    if report["mode"] == "writer_all":
        for name, check in report["checks"].items():
            if name == "contention" and check["steps"]:
                lines.extend(["\nHeld reader", reader._describe(check)])
            elif name == "sequential" and "hint" in check:
                lines.extend(["\nSequential retries", writer.format_report(check)])
            else:
                lines.extend(["", _describe(check)])
    elif report["mode"] == "overlap":
        for step in report["steps"]:
            calls = step["calls"]
            attempt = step["competing_attempt"] or "unconfirmed"
            lines.append(f"  {step['case']}   {step['status']}   {step['reason']}   "
                         f"B during A's pause: {attempt}")
            if calls:
                for name, call in calls.items():
                    state = {True: "open", False: "closed", None: "unknown"}[call["open_transaction"]]
                    lines.append(f"    {name}   {call['reply']}   transaction {state}")
            ids = step["row_ids"]
            if ids is not None:
                lines.append(f"    expected {step['expected_rows']} rows, observed {step['observed_rows']}   "
                             f"row IDs (up to five) {ids}   inputs matched {step['matches']}")
            else:
                lines.append("    committed rows unknown")
    if report["reason"] == "not_connected":
        lines.append("Replace the write() placeholder with your trusted SQLite function.")
    if report["reason"] == "setup_error":
        lines.append("Check the trusted .py file, imports and write(db, key, payload) entry point.")
    return "\n".join(lines)


def run_cli(script, as_json, deadline_ms, *, all_checks=False):
    if script is not None:
        check = check_all if all_checks else check_overlap
        result = check(script, deadline_ms=deadline_ms)
        print(json.dumps(result) if as_json else _describe(result))
        return {"PASS": 0, "FAIL": 1}.get(result["status"], 2)
    examples = {name: _all({"example": name}, deadline_ms) for name in ("lookup_first", "reference")}
    ok = all(_reproduced(name, item) for name, item in examples.items())
    if as_json:
        print(json.dumps(dict(mode="overlap_demo", reproduced=ok, examples=examples)))
    else:
        print("Two synthetic SQLite examples. Your writer was not run.")
        for name, item in examples.items():
            checks = item["checks"]
            print(f"\n{name.upper()}   sequential {checks['sequential']['status']}   "
                  f"held reader {checks['contention']['status']}")
            print(_describe(checks["overlap"]))
        print("\nDemo reproduced." if ok else "\nUnexpected demo result.")
    return 0 if ok else 2


def portable(script):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--overlap", action="store_true")
    choice.add_argument("--all", action="store_true", help="check your trusted writer under all three policies")
    parser.add_argument("--demo", action="store_true", help="use two synthetic examples with --overlap")
    parser.add_argument("--deadline-ms", type=reader.deadline_arg, default=reader.DEFAULT_MS)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.all and args.demo:
        parser.error("--all checks your writer. Use --demo --overlap for the built-in examples.")
    return run_cli(None if args.demo else script, args.json, args.deadline_ms, all_checks=args.all)
