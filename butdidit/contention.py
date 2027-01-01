"""Optional SQLite reader-lock diagnostic for a trusted Python file.

The parent owns the reader and inspects the file after the worker exits. Each
worker runs one call in a fresh interpreter. The deadline is not a sandbox.
"""
import argparse
from contextlib import closing, nullcontext
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import time

if __package__:
    from .writer import (WriterNotConnected, _SCHEMA, _error_type, check_writer,
                         lookup_first, reference_writer)
else:  # writer_contention.py in the exported kit
    from writer_check import (WriterNotConnected, _SCHEMA, _error_type, check_writer,
                              lookup_first, reference_writer)

DEFAULT_MS = 3000
_BUSY_MS = 150
_SEEDS = [(1, "inv-101", b"a"), (2, "inv-102", b"b"), (3, "inv-103", b"c")]
_NEW = ("inv-104", b"d")
_EXPECT = {"baseline": "CONFLICT", "conflict": "CONFLICT", "insert": "BUSY", "retry": "RETURN"}
# Keep the worker entry identical in the source tree, wheel, zipapp and portable kit.
_BOOT = """
import importlib, json, sys
request = json.load(sys.stdin.buffer)
sys.path[:] = request['paths']
importlib.import_module(request['module'])._worker(request)
"""


def _delivery(db, key, payload, ending):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT payload FROM deliveries WHERE business_key = ?", (key,)).fetchone()
    if row is None:
        db.execute("INSERT INTO deliveries (business_key, payload) VALUES (?, ?)", (key, payload))
    elif row[0] != payload:
        if ending == "rollback":
            db.rollback()
        return "CONFLICT"


def _rollback(db, key, payload):
    with db:
        return _delivery(db, key, payload, "rollback")


def _context(db, key, payload):
    with db:
        return _delivery(db, key, payload, "context")


def _commit(db, key, payload):
    try:
        result = _delivery(db, key, payload, "commit")
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


_EXAMPLES = {"commit": _commit, "context": _context, "rollback": _rollback}


def _busy(error):
    if not isinstance(error, sqlite3.OperationalError):
        return False
    # CPython 3.10 lacks sqlite_errorcode. Do not classify arbitrary "busy" text.
    code = getattr(error, "sqlite_errorcode", None)
    if code is None and sys.version_info < (3, 11):
        return str(error) in ("database is locked", "database table is locked",
                              "database schema is locked")
    return type(code) is int and (code & 255) in (5, 6)


def _save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value), encoding="ascii")
    tmp.replace(path)


def _target(path):
    script = Path(path).resolve(strict=True)
    if not script.is_file() or script.suffix.lower() != ".py":
        raise ValueError
    return dict(file=str(script), digest=sha256(script.read_bytes()).hexdigest())


def _load(job):
    if "example" in job:
        examples = dict(_EXAMPLES, lookup_first=lookup_first, reference=reference_writer)
        write = examples[job["example"]]
    else:
        script = Path(job["file"])
        source = script.read_bytes()
        if sha256(source).hexdigest() != job["digest"]:
            raise ValueError
        sys.path.insert(0, str(script.parent))
        # Compile the very bytes checked above, with the entry point guarded.
        module = ModuleType("<run_path>")
        module.__file__ = str(script)
        module.__package__ = ""
        sys.modules[module.__name__] = module
        sys.argv[0] = str(script)
        exec(compile(source, str(script), "exec"), vars(module))
        write = module.write
        if not callable(write):
            raise TypeError
    # An exported script can import the portable copy when run via the zipapp.
    missing = (WriterNotConnected,)
    for module in ("writer_check", "butdidit.writer"):
        placeholder = getattr(sys.modules.get(module), "WriterNotConnected", None)
        if isinstance(placeholder, type) and issubclass(placeholder, Exception):
            missing += (placeholder,)
    return write, missing


def _worker(job):
    write, missing = _load(job)
    key, payload = ("inv-103", b"d") if job["case"] in ("baseline", "conflict") else _NEW
    _call(job, write, missing, key, payload, _BUSY_MS)


def _call(job, write, missing, key, payload, timeout_ms, *, events=None):
    """Record one isolated call. Only built-in examples supply an event list."""
    folder = Path(job["folder"])
    with closing(sqlite3.connect(job["database"], timeout=timeout_ms / 1000)) as db:
        statements = dict(BEGIN=0, COMMIT=0, ROLLBACK=0)

        def observe(sql):
            # Only count transaction statements. Never retain SQL or bound values.
            words = sql[:64].split(None, 1)
            token = words[0].rstrip(";").upper() if words else ""
            if token in statements:
                statements[token] += 1
            if events is not None and token in ("BEGIN", "SELECT", "COMMIT", "ROLLBACK"):
                events.append(token)

        db.set_trace_callback(observe)
        pending = changes = error_type = None
        _save(folder / "started", True)
        start = time.perf_counter_ns()
        try:
            value = write(db, key, payload)
            reply = "CONFLICT" if type(value) is str and value == "CONFLICT" else "RETURN"
            if job.get("writer_lock") and type(value) is str and value == "BUSY":
                reply = "BUSY_VALUE"
        except missing:
            reply = "NOT_CONNECTED"
        except (Exception, SystemExit) as exc:
            reply = "BUSY" if _busy(exc) else "ERROR"
            error_type = _error_type(exc)
        elapsed = time.perf_counter_ns() - start
        # Record the state *before* closing a connection can roll it back.
        try:
            pending = db.in_transaction
            changes = db.total_changes
        except sqlite3.Error:
            pass
    result = dict(reply=reply, open_transaction=pending, statements=statements,
                  total_changes=changes, error_type=error_type, elapsed=elapsed)
    if events is not None:
        result["events"] = events
    _save(folder / "receipt", result)


def _launch(request):
    # Keep site-installed import hooks (including editable packages) in ordinary
    # interpreters. Respect callers who explicitly disabled site or environment.
    flags = ["-B"]
    if sys.flags.isolated:
        flags.append("-I")
    else:
        if sys.flags.ignore_environment:
            flags.append("-E")
        if sys.flags.no_user_site:
            flags.append("-s")
        if sys.version_info >= (3, 11):
            flags.append("-P")
    if sys.flags.no_site:
        flags.append("-S")
    return subprocess.Popen([sys.executable, *flags, "-c", _BOOT], stdin=request,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _invoke(job, deadline_ms, *, module=__name__):
    """Limit setup separately. Never infer pre-termination state from a closed file."""
    folder = Path(job["folder"])
    marker = folder / "started"
    receipt = folder / "receipt"
    job.update(module=module, paths=[p for p in sys.path if isinstance(p, str)])
    request = folder / "request"
    request.write_text(json.dumps(job), encoding="ascii")
    with request.open("rb") as stream, _launch(stream) as process:
        try:
            setup_end = time.monotonic() + 10
            while not marker.is_file() and process.poll() is None:
                if time.monotonic() >= setup_end:
                    return {"reply": "SETUP_TIMEOUT"}
                time.sleep(.005)
            if not marker.is_file():
                return {"reply": "SETUP_ERROR"}
            try:
                # Start this clock in the supervisor. The worker also measures the
                # callback locally, so a delayed observation cannot excuse a slow reply.
                process.wait(timeout=deadline_ms / 1000)
            except subprocess.TimeoutExpired:
                return {"reply": "TIMEOUT"}
            if process.returncode or not receipt.is_file():
                return {"reply": "WORKER_ERROR"}
            result = json.loads(receipt.read_bytes())
            if result.pop("elapsed") > deadline_ms * 1_000_000:
                return {"reply": "TIMEOUT"}
            return result
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()


def _shape(db):
    return db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name").fetchall()


def _seed(path):
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise sqlite3.OperationalError
        db.executescript(_SCHEMA)
        db.executemany("INSERT INTO deliveries VALUES (?, ?, ?)", _SEEDS)
        db.commit()
        return _shape(db)


def _inspect(path, shape, retry):
    # A worker stopped during a spill can leave a hot rollback journal. Let
    # SQLite recover the existing disposable file before the read-only check.
    if path.with_name(path.name + "-journal").exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db:
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        count = db.execute("SELECT count(*) FROM deliveries").fetchone()[0]
        rows = db.execute("SELECT id, business_key, payload FROM deliveries ORDER BY id LIMIT 5").fetchall()
        original = db.execute(
            "SELECT id, business_key, payload FROM deliveries WHERE id IN (1,2,3) ORDER BY id"
        ).fetchall() == _SEEDS
        log = db.execute("SELECT operation FROM changes ORDER BY rowid LIMIT 5").fetchall()
        same = _shape(db) == shape and db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    # IDs need not increase. Require all original IDs and bytes and exactly one new row on retry.
    expected = 3 + int(retry)
    exact = original and count == expected and (not retry or any(row[1:] == _NEW for row in rows))
    return dict(observed_rows=count, row_ids=[row[0] for row in rows], originals_intact=original,
                unchanged=original and count == 3 and same and log == [("insert",)] * 3,
                rows_match=exact, changes_match=log == [("insert",)] * expected, schema_intact=same)


def _judge(step):
    reply = step["reply"]
    if reply in ("SETUP_ERROR", "SETUP_TIMEOUT", "NOT_CONNECTED"):
        return "ERROR", reply.lower()
    matched = step["rows_match"] and step["changes_match"] and step["schema_intact"]
    # A failed retry can leave the pristine baseline. Missing the fourth row
    # then is different from destroying data or falsely reporting success.
    if not matched and not step["unchanged"]:
        return "FAIL", "unexpected_state"
    if reply in ("TIMEOUT", "WORKER_ERROR"):
        return "UNKNOWN", reply.lower()
    if step["open_transaction"] is None:
        return "UNKNOWN", "connection_unavailable"
    if step["open_transaction"]:
        return "FAIL", "open_transaction"
    if reply == "ERROR":
        return "ERROR", "writer_error"
    if not matched:
        return "FAIL", "unexpected_state"
    if reply != step["expected"]:
        if reply == "BUSY" and step["case"] == "conflict":
            return "FAIL", "conflict_busy"
        return "FAIL", "unexpected_reply"
    return "PASS", "matched"


def _step(folder, path, shape, case, target, deadline_ms):
    held = case in ("conflict", "insert")
    step = dict(case=case, reader_held=held, expected=_EXPECT[case], expected_rows=4 if case == "retry" else 3,
                reply=None, error_type=None, open_transaction=None, total_changes=None, statements=None,
                observed_rows=None, row_ids=None, originals_intact=None, unchanged=None, rows_match=None,
                changes_match=None, schema_intact=None)
    try:
        work = folder / case
        work.mkdir()
        connection = (closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1))
                      if held else nullcontext())
        with connection as reader:
            if held:
                reader.execute("BEGIN DEFERRED")
                if reader.execute("SELECT count(*) FROM deliveries").fetchone() != (3,):
                    raise sqlite3.OperationalError
            job = dict(target, case=case, database=str(path), folder=str(work))
            step.update(_invoke(job, deadline_ms))
        step.update(_inspect(path, shape, case == "retry"))
        step["status"], step["reason"] = _judge(step)
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        step.update(status="UNKNOWN", reason="evidence_error")
    return step


def _run(target, deadline_ms):
    if type(deadline_ms) is not int or not 500 <= deadline_ms <= 60000:
        raise ValueError("Use an integer deadline from 500 to 60000 ms.")
    steps = []
    report = dict(mode="contention", deadline_ms=deadline_ms, busy_timeout_ms=_BUSY_MS,
                  journal="DELETE", steps=steps, status="ERROR", reason="setup_error")
    try:
        if "file" in target and "digest" not in target:
            target = _target(target["file"])
        with TemporaryDirectory(prefix="butdidit-reader-") as tmp:
            folder = Path(tmp).resolve()
            for case in ("conflict", "insert"):
                path = folder / (case + ".db")
                shape = _seed(path)
                step = _step(folder, path, shape, case, target, deadline_ms)
                steps.append(step)
                if step["reply"] in ("NOT_CONNECTED", "SETUP_ERROR", "SETUP_TIMEOUT"):
                    break
                # Only retry an explicitly busy insert with clean, independently verified state.
                if case == "insert" and step["status"] == "PASS":
                    steps.append(_step(folder, path, shape, "retry", target, deadline_ms))
    except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
        return report
    issue = next((s for status in ("ERROR", "UNKNOWN", "FAIL") for s in steps
                  if s["status"] == status), None)
    report.update(status=issue["status"] if issue else "PASS", reason=issue["reason"] if issue else "matched")
    if not issue and [s["case"] for s in steps] != ["conflict", "insert", "retry"]:
        report.update(status="UNKNOWN", reason="missing_result")
    return report


def check_contention(writer_file, *, deadline_ms=DEFAULT_MS):
    """Check trusted write(db, key, payload) from a .py file under a held reader.

    The file is loaded afresh for each call. Guard any script entry point.
    Never use untrusted code. Workers inherit your permissions and environment.
    """
    return _run({"file": writer_file}, deadline_ms)


def deadline_arg(value):
    if not value.isascii() or not value.isdecimal() or len(value) > 5 or not 500 <= int(value) <= 60000:
        raise argparse.ArgumentTypeError("Use an integer from 500 to 60000 ms.")
    return int(value)


def portable(script):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--contention", action="store_true", required=True)
    parser.add_argument("--deadline-ms", type=deadline_arg, default=DEFAULT_MS,
                        help="time budget per call, 500 to 60000 (default 3000)")
    parser.add_argument("--demo", action="store_true", help="use three synthetic writers only")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    return run_cli(None if args.demo else script, args.json, args.deadline_ms)


def _describe(report):
    lines = [f"{report['status']}   {report['reason']}   |   {report['deadline_ms']} ms per call"]
    for step in report["steps"]:
        pending = {True: "open", False: "closed", None: "unknown"}[step["open_transaction"]]
        ids = "unknown" if step["row_ids"] is None else str(step["row_ids"])
        reader = "held" if step["reader_held"] else "released"
        lines.append(f"  {step['case']} (reader {reader})   expected {step['expected']}, "
                     f"observed {step['reply'] or 'unknown'}   transaction {pending}")
        count = step["observed_rows"]
        seen = str(count) if count is not None else "unknown"
        if count is not None and count > 5:
            ids += " (first five)"
        lines.append(f"    expected {step['expected_rows']} rows, observed {seen}   "
                     f"row IDs {ids}   {step['status']} | {step['reason']}")
        if step["statements"]:
            lines.append("    SQL trace counts   " + "   ".join(
                f"{op} {n}" for op, n in step["statements"].items()))
    if report["reason"] == "not_connected":
        lines.append("Replace the write() placeholder in your script with trusted SQLite code.")
    if report["reason"] == "setup_error":
        lines.append("Check the Python file, imports and write(db, key, payload) entry point.")
    return "\n".join(lines)


def _reproduced(name, row):
    rollback = name == "rollback"
    held = row["contention"]
    if row["sequential"] != "PASS" or len(held["steps"]) != 3:
        return False
    if held["reason"] != ("matched" if rollback else "conflict_busy"):
        return False
    expected = [
        ("baseline", "CONFLICT", "PASS", int(not rollback), int(rollback)),
        ("conflict", "CONFLICT" if rollback else "BUSY", "PASS" if rollback else "FAIL",
         int(not rollback), 1),
        ("insert", "BUSY", "PASS", 1, 1),
        ("retry", "RETURN", "PASS", 1, 0),
    ]
    for step, (case, reply, status, commits, rollbacks) in zip([row["baseline"], *held["steps"]], expected):
        if (step["status"] != status or step.get("case") != case or step["reply"] != reply
                or step["open_transaction"] is not False or not step["rows_match"]
                or step["row_ids"] != ([1, 2, 3, 4] if case == "retry" else [1, 2, 3])
                or step["statements"] != dict(BEGIN=1, COMMIT=commits, ROLLBACK=rollbacks)
                or (case in ("baseline", "conflict") and step["total_changes"] != 0)):
            return False
    return True


def run_cli(script, as_json, deadline_ms):
    if script is not None:
        result = check_contention(script, deadline_ms=deadline_ms)
        print(json.dumps(result) if as_json else _describe(result))
        return {"PASS": 0, "FAIL": 1}.get(result["status"], 2)

    examples = {}
    for name, write in _EXAMPLES.items():
        sequential = check_writer(write)
        target = {"example": name}
        # Change only the reader. The four-call sequential test has a different fixture.
        try:
            with TemporaryDirectory(prefix="butdidit-baseline-") as tmp:
                folder = Path(tmp).resolve()
                path = folder / "baseline.db"
                baseline = _step(folder, path, _seed(path), "baseline", target, deadline_ms)
        except (OSError, ValueError, sqlite3.Error):
            baseline = dict(status="ERROR", reason="setup_error", reply=None)
        held = _run(target, deadline_ms)
        examples[name] = dict(sequential=sequential["status"], baseline=baseline, contention=held)
    ok = all(_reproduced(name, row) for name, row in examples.items())
    if as_json:
        print(json.dumps(dict(mode="contention_demo", reproduced=ok, examples=examples)))
    else:
        print("Synthetic SQLite writers. Your code was not run. BUSY means a lock error.")
        for name, row in examples.items():
            print(f"\n{name.upper()}   sequential {row['sequential']}   "
                  f"conflict without reader {row['baseline']['reply'] or 'unknown'}")
            print(_describe(row["contention"]))
        print("\nDemo reproduced." if ok else "\nUnexpected demo result.")
    return 0 if ok else 2
