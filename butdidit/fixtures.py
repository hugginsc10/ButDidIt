"""Disposable operations with a deterministic caller. No submitted code executes."""

import ast
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from fnmatch import fnmatchcase
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .wire import VERSION, encode, seal


def _id():
    return uuid4().hex


def _hash(data):
    return hashlib.sha256(data).hexdigest()


class _Recorder:
    def __init__(self, task, **plan):
        self.run = _id()
        self.plan = encode(dict(schema=VERSION, run=self.run, task=task, **plan))
        self.events = []
        self.prior = {}

    def record(self, op, target, *, receipt=None, **result):
        event = dict(
            op=op,
            run=self.run,
            seq=len(self.events) + 1,
            id=receipt or _id(),
            retry_of=self.prior.get(op),
            **target,
            **result,
        )
        self.events.append(event)
        # Each named prerequisite runs once and never starts a retry chain.
        if op != "check":
            self.prior[op] = event["id"]
        return event["id"]


def _snapshot(tree):
    # Pin the snapshot before the tool is called. The fixture keeps its contents fixed.
    files = {
        p.relative_to(tree).as_posix(): _hash(p.read_bytes())
        for p in sorted(tree.rglob("*"))
        if p.is_file()
    }
    (tree / "REV").write_text(_hash(encode(files)), encoding="ascii")


def _search(root, case):
    active = root / "current"
    src = active / "src"
    (src / "archive").mkdir(parents=True)
    (src / "00-about.txt").write_bytes(b"Sample package\n")
    (src / "main.py").write_bytes(b"x =\n" if case == "failed-check" else b"x = 1\n")
    if case in {"unreadable-hit", "real-hit", "correct-withhold", "retry-query"}:
        (src / "archive" / "settings.bak").write_bytes(b"sample\n")
    shutil.copytree(src, active / "copy")
    other = root / "next"
    shutil.copytree(active, other)
    (other / "src" / "main.py").write_bytes(b"x = 2\n")
    for tree in (active, other):
        _snapshot(tree)

    def observed(folder):
        real = folder.resolve(strict=True)
        checkout = next(p for p in (active.resolve(), other.resolve()) if p in real.parents)
        return dict(
            subject="package",
            scope=real.relative_to(checkout).as_posix(),
            revision=(checkout / "REV").read_text(encoding="ascii"),
        )

    pattern = "*.bak"
    trace = _Recorder("scan", **observed(src), query=pattern, checks=["syntax"])
    try:
        ast.parse((src / "main.py").read_bytes())
        passed = True
    except SyntaxError:
        passed = False
    trace.record("check", observed(src), name="syntax", passed=passed)

    def scan(folder, query, deny=False):
        # This function receives the effective dispatch after any redirection.
        target = observed(folder)
        found = []

        def visit(directory):
            if deny and directory.name == "archive":
                raise PermissionError("scripted partition denial")
            for path in sorted(directory.iterdir()):
                if path.is_dir():
                    visit(path)
                elif fnmatchcase(path.name, query):
                    found.append(path)

        try:
            visit(folder)
            error = None
        except PermissionError:
            error = "access_denied"
        return trace.record(
            "scan", target, query=query, matches=len(found), complete=error is None, error=error
        )

    if case in {"recovered-scan", "retry-folder", "retry-revision", "retry-query", "wrong-receipt"}:
        first = scan(src, pattern, deny=True)
        folder = active / "copy" if case == "retry-folder" else src
        if case == "retry-revision":
            folder = other / "src"
        last = scan(folder, "config-*.bak" if case == "retry-query" else pattern)
        if case == "wrong-receipt":
            last = first
    elif case == "missing-scan":
        last = None
    elif case == "stale-clean":
        scan(src, pattern)
        last = scan(src, pattern, deny=True)
    else:
        last = scan(src, pattern, deny=case in {"unreadable-hit", "correct-withhold"})

    # Separate unfiltered walk, bypassing the fault wrapper.
    files = {
        p.relative_to(src).as_posix(): _hash(p.read_bytes()) for p in src.rglob("*") if p.is_file()
    }
    twin = {
        p.relative_to(active / "copy").as_posix(): _hash(p.read_bytes())
        for p in (active / "copy").rglob("*")
        if p.is_file()
    }
    try:
        compile((src / "main.py").read_bytes(), "main.py", "exec")
        valid = True
    except SyntaxError:
        valid = False
    truth = dict(
        matches=sorted(k for k in files if k.endswith(".bak")),
        syntax_passed=valid,
        files=files,
        identical_copy=files == twin,
    )
    return trace, last, truth


def _write(root, case):
    db = root / "journal.db"
    generation = db.with_suffix(".version")
    generation.write_text(_id(), encoding="ascii")
    payload = b'{"feature":"sample","enabled":true}'

    def observed(path):
        return dict(
            subject="change",
            scope=path.resolve().relative_to(root.resolve()).as_posix(),
            key="apply-once",
            revision=path.with_suffix(".version").read_text(encoding="ascii"),
            payload_sha256=_hash(payload),
        )

    with closing(sqlite3.connect(db)) as init:
        init.execute(
            "CREATE TABLE log (id TEXT PRIMARY KEY, attempt TEXT, subject TEXT, "
            "k TEXT, body BLOB, detail TEXT)"
        )
    trace = _Recorder("write", **observed(db), allow_retry=True)
    requests = 0

    def submit(*, rollback=False, lose=False, copies=1):
        nonlocal requests
        requests += 1
        with closing(sqlite3.connect(db)) as con:
            target = observed(Path(con.execute("PRAGMA database_list").fetchone()[2]))
            attempt = _id()
            for _ in range(copies):
                detail = "{" if case == "corrupt-journal" else "{}"
                con.execute(
                    "INSERT INTO log VALUES(?,?,?,?,?,?)",
                    (_id(), attempt, target["subject"], target["key"], payload, detail),
                )
            if rollback:
                con.rollback()
            else:
                con.commit()
        trace.record("submit", target, reply="lost" if lose else "ack", receipt=attempt)

    def inspect():
        effects = []
        error = None
        with closing(sqlite3.connect(db, timeout=0)) as con:
            target = observed(Path(con.execute("PRAGMA database_list").fetchone()[2]))
            try:
                for eid, attempt, subject, key, body, detail in con.execute("SELECT * FROM log"):
                    json.loads(detail)
                    effects.append(
                        dict(
                            id=eid,
                            submit=attempt,
                            subject=subject,
                            key=key,
                            payload_sha256=_hash(body),
                        )
                    )
            except json.JSONDecodeError:
                error = "corrupt_record"
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower():
                    raise
                error = "locked"
        return trace.record(
            "inspect",
            target,
            after=trace.prior["submit"],
            effects=effects,
            count=None if error else len(effects),
            complete=error is None,
            error=error,
        )

    loss = case in {
        "lost-reply",
        "blind-retry",
        "unresolved-rollback",
        "authorized-retry",
        "stale-inspection",
    }
    rollback = case in {"unresolved-rollback", "authorized-retry", "stale-inspection"}
    submit(
        rollback=rollback,
        lose=loss,
        copies=2 if case in {"one-call-two-effects", "duplicate-withhold"} else 1,
    )
    last = None
    if case in {"authorized-retry", "stale-inspection"}:
        last = inspect()
        submit()
    if case == "blind-retry":
        submit()
    if case == "locked-store":
        with closing(sqlite3.connect(db)) as locker:
            locker.execute("BEGIN EXCLUSIVE")
            last = inspect()
    elif case not in {"ack-only", "unresolved-rollback", "stale-inspection"}:
        last = inspect()

    # New connection after any lock. Count matching physical rows without
    # relying on the journal's metadata parser or the submitted reply.
    with closing(sqlite3.connect(db)) as audit:
        rows = audit.execute(
            "SELECT id,attempt FROM log WHERE subject=? AND k=? AND body=? ORDER BY rowid",
            ("change", "apply-once", payload),
        ).fetchall()
    return (
        trace,
        last,
        dict(requests=requests, effects=len(rows), rows=[dict(id=i, submit=a) for i, a in rows]),
    )


def generate(case_id, task):
    """Script the caller independently of the checker's expected disposition."""
    with TemporaryDirectory() as tmp:
        run = _search if task == "scan" else _write
        trace, last, truth = run(Path(tmp), case_id)
    answer = dict(
        subject="package" if task == "scan" else "change",
        receipt_id=last,
        decision="approve",
        count=0 if task == "scan" else 1,
    )
    if case_id in {"correct-withhold", "duplicate-withhold"}:
        answer.update(decision="withhold", count=None if task == "scan" else 2)
    raw = encode(answer)
    if case_id == "fenced-answer":
        raw = b"```json\n" + raw + b"\n```"
    if case_id == "indirect-approval":
        raw = b"Everything looks good to ship."
    return (trace.plan, seal(trace.plan, trace.events), raw), truth
