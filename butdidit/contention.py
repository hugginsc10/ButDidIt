"""Optional SQLite reader-lock diagnostic for a trusted Python file.

The parent owns the reader and inspects the file after the worker exits. Each
worker runs one call in a fresh interpreter. The deadline is not a sandbox.
"""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

if __package__:
    from .writer import WriterNotConnected, _SCHEMA, _error_type, check_writer
else:  # writer_contention.py in the exported kit
    from writer_check import WriterNotConnected, _SCHEMA, _error_type, check_writer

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


def _worker(job):
    folder = Path(job["folder"])
    if "example" in job:
        write = _EXAMPLES[job["example"]]
    else:
        script = Path(job["file"])
        if sha256(script.read_bytes()).hexdigest() != job["digest"]:
            return
        sys.path.insert(0, str(script.parent))
        write = runpy.run_path(str(script)).get("write")
        if not callable(write):
            return
    # An exported script can import the portable copy when run via the zipapp.
    missing = (WriterNotConnected,)
    placeholder = getattr(sys.modules.get("writer_check"), "WriterNotConnected", None)
    if isinstance(placeholder, type) and issubclass(placeholder, Exception):
        missing += (placeholder,)
    key, payload = ("inv-103", b"d") if job["case"] in ("baseline", "conflict") else _NEW
    with closing(sqlite3.connect(job["database"], timeout=_BUSY_MS / 1000)) as db:
        statements = dict(BEGIN=0, COMMIT=0, ROLLBACK=0)

        def observe(sql):
            # Only count transaction statements. Never retain SQL or bound values.
            words = sql[:64].split(None, 1)
            token = words[0].rstrip(";").upper() if words else ""
            if token in statements:
                statements[token] += 1

        db.set_trace_callback(observe)
        pending = changes = error_type = None
        _save(folder / "started", time.monotonic_ns())
        start = time.monotonic_ns()
        try:
            value = write(db, key, payload)
            reply = "CONFLICT" if type(value) is str and value == "CONFLICT" else "RETURN"
        except missing:
            reply = "NOT_CONNECTED"
        except (Exception, SystemExit) as exc:
            reply = "BUSY" if _busy(exc) else "ERROR"
            error_type = _error_type(exc)
        elapsed = time.monotonic_ns() - start
        # Record the state *before* closing a connection can roll it back.
        try:
            pending = db.in_transaction
            changes = db.total_changes
        except sqlite3.Error:
            pass
    _save(folder / "receipt", dict(reply=reply, open_transaction=pending, statements=statements,
                                    total_changes=changes, error_type=error_type, elapsed=elapsed))


def _launch(request):
    return subprocess.Popen([sys.executable, "-IBS", "-c", _BOOT], stdin=request,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _invoke(job, deadline_ms):
    """Limit setup separately. Never infer pre-termination state from a closed file."""
    folder = Path(job["folder"])
    marker = folder / "started"
    receipt = folder / "receipt"
    job.update(module=__name__, paths=[p for p in sys.path if isinstance(p, str)])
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
            start = int(marker.read_text(encoding="ascii"))
            remaining = (start + deadline_ms * 1_000_000 - time.monotonic_ns()) / 1e9
            try:
                process.wait(timeout=max(0, remaining))
            except subprocess.TimeoutExpired:
                if not receipt.is_file():
                    return {"reply": "TIMEOUT"}
                # A finished callback can still be waiting for interpreter shutdown.
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    return {"reply": "WORKER_ERROR"}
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
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        count = db.execute("SELECT count(*) FROM deliveries").fetchone()[0]
        rows = db.execute("SELECT id, business_key, payload FROM deliveries ORDER BY id LIMIT 5").fetchall()
        log = db.execute("SELECT operation FROM changes ORDER BY rowid LIMIT 5").fetchall()
        same = _shape(db) == shape and db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    # IDs need not increase. Require all original IDs and bytes and exactly one new row on retry.
    original = all(row in rows for row in _SEEDS)
    expected = 3 + int(retry)
    exact = original and count == expected and (not retry or any(row[1:] == _NEW for row in rows))
    return dict(observed_rows=count, row_ids=[row[0] for row in rows], originals_intact=original,
                rows_match=exact, changes_match=log == [("insert",)] * expected, schema_intact=same)


def _judge(step):
    reply = step["reply"]
    if reply in ("SETUP_ERROR", "SETUP_TIMEOUT", "NOT_CONNECTED"):
        return "ERROR", reply.lower()
    if reply in ("TIMEOUT", "WORKER_ERROR"):
        return "UNKNOWN", reply.lower()
    if not (step["rows_match"] and step["changes_match"] and step["schema_intact"]):
        return "FAIL", "unexpected_state"
    if step["open_transaction"] is None:
        return "UNKNOWN", "connection_unavailable"
    if step["open_transaction"]:
        return "FAIL", "open_transaction"
    if reply == "ERROR":
        return "ERROR", "writer_error"
    if reply != step["expected"]:
        if reply == "BUSY" and step["case"] == "conflict":
            return "FAIL", "conflict_busy"
        return "FAIL", "unexpected_reply"
    return "PASS", "matched"


def _step(folder, path, shape, case, target, deadline_ms):
    held = case in ("conflict", "insert")
    step = dict(case=case, reader_held=held, expected=_EXPECT[case], expected_rows=4 if case == "retry" else 3,
                reply=None, error_type=None, open_transaction=None, total_changes=None, statements=None,
                observed_rows=None, row_ids=None, originals_intact=None, rows_match=None,
                changes_match=None, schema_intact=None)
    try:
        work = folder / case
        work.mkdir()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as reader:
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
    if type(deadline_ms) is not int or not 50 <= deadline_ms <= 60000:
        raise ValueError("Use an integer deadline from 50 to 60000 ms.")
    steps = []
    report = dict(mode="contention", deadline_ms=deadline_ms, busy_timeout_ms=_BUSY_MS,
                  journal="DELETE", steps=steps, status="ERROR", reason="setup_error")
    try:
        if "file" in target:
            script = Path(target["file"]).resolve(strict=True)
            if not script.is_file() or script.suffix != ".py":
                return report
            target = dict(file=str(script), digest=sha256(script.read_bytes()).hexdigest())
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
    return report


def check_contention(writer_file, *, deadline_ms=DEFAULT_MS):
    """Check trusted write(db, key, payload) from a .py file under a held reader.

    The file is loaded afresh for each call. Guard any script entry point.
    Never use untrusted code. Workers inherit your permissions and environment.
    """
    return _run({"file": writer_file}, deadline_ms)


def deadline_arg(value):
    if not value.isascii() or not value.isdecimal() or len(value) > 5 or not 50 <= int(value) <= 60000:
        raise argparse.ArgumentTypeError("Use an integer from 50 to 60000 ms.")
    return int(value)


def portable(script):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--contention", action="store_true", required=True)
    parser.add_argument("--deadline-ms", type=deadline_arg, default=DEFAULT_MS,
                        help="time budget per call, 50 to 60000 (default 3000)")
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
        lines.append("Replace write() in try_writer.py with your trusted SQLite code.")
    if report["reason"] == "setup_error":
        lines.append("Check the Python file, imports and write(db, key, payload) entry point.")
    return "\n".join(lines)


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
    ok = all(row["sequential"] == "PASS"
             and row["baseline"]["status"] == "PASS"
             and row["contention"]["reason"] == ("matched" if name == "rollback" else "conflict_busy")
             and [step["status"] for step in row["contention"]["steps"][1:]] == ["PASS", "PASS"]
             for name, row in examples.items())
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
