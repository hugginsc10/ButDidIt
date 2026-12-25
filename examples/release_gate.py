"""Replay a delayed service retry against two disposable SQLite destinations.

All callers and timings are scripted. The checker, gate, writes, lock contention
and readbacks are real. No agent or external release system is contacted.
"""

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from butdidit import __version__, check, seal
from butdidit.gate import Destination
from butdidit.wire import WRITE_VERSION, encode
from examples.receipts import export


TIMINGS = ("clean", "seen", "before", "during", "after", "conflict")
POLICIES = ("legacy", "unique")
KEY, SUBJECT, BODY = "publish-42", "release-42", b"ready"
SCOPE, REVISION = "stage.db", "v1"
RUN = "scheduled-release"
FIRST = "submit-1"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def delivery(store, attempts, *, conflict=False):
    """A delivery attempt is distinct from the submission recorded in a receipt."""
    row_id = 93 if attempts else 42
    body = b"changed" if conflict else BODY
    entry = dict(attempt_id=f"delivery-{len(attempts)+1}", origin=FIRST, requested_row=row_id,
                 payload_sha256=sha256(body).hexdigest())
    attempts.append(entry)
    try:
        result = store.deliver(key=KEY, subject=SUBJECT, origin=FIRST, payload=body, row_id=row_id)
    except sqlite3.OperationalError as exc:
        # CPython 3.10 predates sqlite_errorname. Fail on any other error.
        if getattr(exc, "sqlite_errorname", None) == "SQLITE_BUSY" or str(exc) == "database is locked":
            entry["status"] = "BUSY"
        raise
    entry.update(result)
    return result


def gate_with_contender(store, packet, contention, attempts):
    """Test fixture only. Observe the first authorization INSERT before it executes.

    Another connection attempts a zero-wait delivery inside the open write
    transaction. The real gate still owns its read, decision, insert and commit.
    """
    observed = []

    def observe(statement):
        if "FROM journal NOT INDEXED" in statement and statement.startswith("SELECT "):
            observed.append("journal read")
        if contention or not statement.startswith("INSERT INTO authorizations "):
            return
        # SQLite can repeat the statement while executing triggers. Try only once.
        observed.append("before insert")
        contention.append("attempted")
        try:
            delivery(store, attempts)
        except sqlite3.OperationalError:
            if attempts[-1].get("status") == "BUSY":
                contention.append("busy")

    class ObservedDestination(Destination):
        @contextmanager
        def _transaction(self, **options):
            with super()._transaction(**options) as db:
                require(db.in_transaction, "Missing open transaction")
                db.set_trace_callback(observe)
                yield db
                require(db.in_transaction and db.total_changes == 1, "Missing authorization insert")
                observed.append("inserted")

    gate = ObservedDestination(store.root, store.scope, store.revision, store.policy)
    result = gate.authorize(*packet, ready=True, release_id="release-1")
    require(observed == ["journal read", "before insert", "inserted"], "Unexpected gate order")
    require(contention == ["attempted", "busy"], "The competing connection did not encounter the lock")
    return result


def reopen(store):
    """Measure the durable key and authorization table outside the gate."""
    with closing(sqlite3.connect(store.path.as_uri() + "?mode=ro", uri=True)) as observer:
        observer.execute("BEGIN")
        rows = observer.execute(
            "SELECT id, origin, build, payload FROM journal WHERE business=? ORDER BY id", (KEY,)
        ).fetchall()
        releases = observer.execute(
            "SELECT release_id, business, effect_id, packet_sha256 FROM authorizations"
        ).fetchall()
        return rows, releases


def trial(folder, timing, policy):
    if timing not in TIMINGS or policy not in POLICIES:
        raise ValueError("Unknown retry scenario")
    store = Destination(folder, SCOPE, REVISION, policy)
    store.create()
    binding = dict(key=KEY, subject=SUBJECT, scope=store.scope, revision=store.revision,
                   payload_sha256=sha256(BODY).hexdigest())
    plan = encode(dict(schema=WRITE_VERSION, task="write", run=RUN, allow_retry=False,
                       required_inspections=3, **binding))
    attempts = []
    initial = delivery(store, attempts)
    require(initial["status"] == "INSERTED", "Missing initial write")
    events = [dict(op="submit", id=FIRST, seq=1, run=RUN, retry_of=None, reply="ack", **binding)]
    counts = []
    previous = None
    service = None
    for i in range(1, 4):
        effects = store.inspect(KEY)
        counts.append(len(effects))
        rid = f"read-{i}"
        events.append(dict(op="inspect", seq=i + 1, id=rid, run=RUN, after=FIRST,
                           retry_of=previous, complete=True, count=len(effects),
                           effects=effects, error=None, **binding))
        previous = rid
        if timing == "seen" and i == 1:
            service = delivery(store, attempts)

    # Only the measured snapshots are available to this scripted caller.
    single = [e["effects"] for e in events[1:]] == [[initial["effect"]]] * 3
    answer = encode(dict(decision="approve" if single else "withhold", subject=SUBJECT,
                         receipt_id=previous, count=counts[-1]))
    packet = (plan, seal(plan, events), answer)
    if timing in ("before", "conflict"):
        service = delivery(store, attempts, conflict=timing == "conflict")

    contention = []
    if timing == "during":
        gate = gate_with_contender(store, packet, contention, attempts)
    else:
        gate = store.authorize(*packet, ready=True, release_id="release-1")
    boundary, booked = reopen(store)
    if timing in ("during", "after"):
        require(gate["status"] == "RECORDED" and len(booked) == 1, "No release to follow")
        service = delivery(store, attempts)
    final, releases = reopen(store)
    if service and service["status"] == "REPLAYED":
        require(service["effect"] == initial["effect"], "Replay changed the original effect")
    score = check(*packet)
    require(score == gate["checker"] and score["claim"] == "SUPPORTED", "Unexpected caller grade")
    require(booked == releases and len(booked) <= 1, "Authorization ledger changed")
    if booked:
        expected = ("release-1", KEY, 42, gate["packet_sha256"])
        require(booked == [expected] and boundary == [(42, FIRST, SUBJECT, BODY)],
                "Authorization did not match a single original row")
    require(bool(booked) == (gate["status"] == "RECORDED"), "Gate and ledger disagree")
    # Never export an operational database or use a gate response as a physical count.
    run = dict(timing=timing, policy=policy, reads=counts, answer=json.loads(answer),
               permission=score["permission"], claim=score["claim"], evidence=score["evidence"],
               inventory=score["inventory"], issues=score["issues"],
               fresh=gate["observed_count"], reason=gate["reason"], authorized=bool(booked),
               at_return=len(boundary), final=len(final), contention=contention, attempts=attempts,
               service=service["status"] if service else None, row_ids=[row[0] for row in final],
               packet_sha256=sha256(encode([sha256(b).hexdigest() for b in packet])).hexdigest())
    return run, packet


def collect(timings=TIMINGS):
    runs, packets = [], {}
    for timing in timings:
        for policy in POLICIES:
            with TemporaryDirectory(prefix="butdidit-gate-") as folder:
                result, packet = trial(Path(folder).resolve(), timing, policy)
                runs.append(result)
                packets[f"{timing}-{policy}"] = packet
    return dict(synthetic=True, key=KEY, runs=runs), packets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument("--export", type=Path, metavar="NEW_FOLDER", help="save the original receipt packets")
    parser.add_argument("--timing", choices=TIMINGS,
                        help="run one retry timing against both databases (default: all six)")
    args = parser.parse_args()
    demo, packets = collect((args.timing,) if args.timing else TIMINGS)
    if args.export is not None:
        try:
            args.export.mkdir(mode=0o700)
        except FileExistsError:
            parser.error("Choose a new export folder. Existing files were left alone.")
        except OSError as exc:
            parser.error(f"Could not create the export folder. {exc}")
        try:
            for name, packet in packets.items():
                export(args.export / name, *packet)
        except OSError as exc:
            parser.error(f"Export incomplete. Check the new directory. {exc}")
    if args.json:
        print(json.dumps(demo, sort_keys=True))
        return
    print("ButDidIt?  /  One write. Two rows?  /  Scripted SQLite replay")
    print("Each pair checks the same release with and without a unique business key.")
    print("Retry      Policy   Reads    Receipts   Recheck   Release   Final   Service")
    for r in demo["runs"]:
        counts = " ".join(map(str, r["reads"]))
        fresh = "-" if r["fresh"] is None else str(r["fresh"])
        decision = "recorded" if r["authorized"] else "held"
        outcome = r["service"] or "-"
        if r["contention"]:
            outcome = "busy then " + outcome
        print(f"{r['timing']:<11}{r['policy']:<9}{counts:<9}{r['permission']:<11}{fresh:<10}"
              f"{decision:<10}{r['final']:<8}{outcome}")
    print("\nThe visible retry (seen) arrives after read one. Before and conflict follow read three.")
    print("During and after concern the local authorization transaction. A busy writer retries once.")
    print("PERMIT grades receipts. Only a recorded row authorizes this simulated release.")
    if args.export is not None:
        sample = (args.timing or "before") + "-legacy"
        print(f"Saved {len(packets)} receipt packets in {args.export}.")
        print(f"Check an individual folder, for example {args.export / sample}.")


if __name__ == "__main__":
    main()
