"""Challenge an exactly-once claim using a real, disposable SQLite journal.

Run with python3 -m examples.sqlite_write lost-reply
Only the faults and caller's answer are scripted. The reader uses its own connection.
"""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

from butdidit import check, seal
from butdidit.wire import VERSION, encode, read_plan
from examples.receipts import export

SCENARIOS = ("lost-reply", "pending", "retry", "duplicate")


def identity(subject, key, body):
    return dict(subject=subject, key=key, payload_sha256=sha256(body).hexdigest())


def observed(conn, root, request):
    # Bind both the operation and the read to the database actually opened.
    path = next(path for _, name, path in conn.execute("PRAGMA database_list") if name == "main")
    scope = Path(path).resolve().relative_to(root).as_posix()
    revision, = conn.execute("SELECT generation FROM store").fetchone()
    return dict(scope=scope, revision=revision, **identity(*request))


def collect(scenario="lost-reply"):
    """Return the plan, sealed observations and final read receipt for a caller to cite."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")
    with TemporaryDirectory(prefix="butdidit-write-") as tmp:
        root = Path(tmp).resolve()
        with closing(sqlite3.connect(root / "journal.db", isolation_level=None)) as writer:
            return record(writer, root, scenario)


def record(writer, root, scenario):
    generation = uuid4().hex
    writer.execute("CREATE TABLE store (generation TEXT NOT NULL)")
    writer.execute("INSERT INTO store VALUES (?)", (generation,))
    writer.execute("CREATE TABLE log (id INTEGER PRIMARY KEY, dispatch TEXT, "
                   "subject TEXT, request_key TEXT, body BLOB)")
    request = ("release", uuid4().hex, b"ready")
    run = uuid4().hex
    # All four plans allow a retry, so the readback has to justify it.
    plan = encode(dict(schema=VERSION, task="write", run=run, scope="journal.db",
                       revision=generation, allow_retry=True, **identity(*request)))
    expected = read_plan(plan)
    events = []

    def submit(fault, retry_of=None):
        dispatch = uuid4().hex
        target = observed(writer, root, request)
        writer.execute("BEGIN IMMEDIATE")
        copies = 2 if fault == "duplicate" else 1
        writer.executemany("INSERT INTO log (dispatch,subject,request_key,body) VALUES (?,?,?,?)",
                           [(dispatch, *request)] * copies)
        if fault == "retry":
            writer.execute("ROLLBACK")
        elif fault != "pending":
            writer.execute("COMMIT")
        reply = "lost" if fault in ("lost-reply", "retry", "pending") else "ack"
        events.append(dict(op="submit", seq=len(events) + 1, run=run, id=dispatch,
                           retry_of=retry_of, reply=reply, **target))
        return dispatch

    def inspect(after, retry_of=None):
        # Only this synchronous writer can commit. A zero from another connection
        # means nothing about settlement while the original transaction is open.
        settled = not writer.in_transaction
        with closing(sqlite3.connect(root / "journal.db")) as reader:
            target = observed(reader, root, request)
            rows = reader.execute("SELECT id,dispatch,subject,request_key,body FROM log "
                                  "WHERE request_key = ? ORDER BY id", (request[1],))
            effects = [dict(id=str(row), submit=origin, **identity(subject, key, body))
                       for row, origin, subject, key, body in rows]
        event = dict(op="inspect", seq=len(events) + 1, run=run, id=uuid4().hex,
                     retry_of=retry_of, after=after, effects=effects, complete=settled,
                     count=len(effects) if settled else None,
                     error=None if settled else "pending", **target)
        events.append(event)
        return event

    first = submit(scenario)
    last = inspect(first)
    # Check every retry condition before dispatching again, including the actual target.
    fields = ("scope", "revision", "subject", "key", "payload_sha256")
    if (expected["allow_retry"] and events[0]["reply"] == "lost"
            and last["complete"] and last["count"] == 0
            and all(event[k] == expected[k] for event in events for k in fields)):
        second = submit("commit", retry_of=first)
        last = inspect(second, retry_of=last["id"])

    # In the pending case the writer stays open until after this receipt is sealed.
    return plan, seal(plan, events), last["id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS, nargs="?", default="lost-reply")
    parser.add_argument("--export", type=Path, help="save the three inputs in a new directory")
    args = parser.parse_args()
    try:
        plan, ledger, receipt = collect(args.scenario)
        # Replace this scripted claim with the exact bytes returned by your caller.
        answer = encode(dict(subject="release", receipt_id=receipt, decision="approve", count=1))
        verdict = check(plan, ledger, answer)
        if args.export:
            export(args.export, plan, ledger, answer)
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.error(str(exc))

    for line in ledger.splitlines()[:-1]:
        event = json.loads(line)
        if event["op"] == "submit":
            print("Submit   reply", event["reply"])
        else:
            state = "settled" if event["complete"] else "pending, count unknown"
            print("Inspect  visible rows", len(event["effects"]), "|", state)
    print(verdict["evidence"], verdict["permission"])
    return 0 if verdict["permission"] == "PERMIT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
