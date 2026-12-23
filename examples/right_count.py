"""Right count. Wrong approval. One real SQLite write, five scripted requests for approval."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from butdidit import check, seal
from butdidit.wire import WRITE_VERSION, encode
from examples.receipts import export

# Stable IDs make the example byte-reproducible. Real collectors need unique run and receipt IDs.
STAGES = ("early", "interrupted", "restart", "second", "ready")
REQUEST = ("release-42", "publish-42", b"ready")


def identity(subject, key, body):
    return dict(subject=subject, key=key, payload_sha256=sha256(body).hexdigest())


def observed(db, root, request):
    actual = next(name for _, alias, name in db.execute("PRAGMA database_list") if alias == "main")
    scope = Path(actual).resolve().relative_to(root).as_posix()
    generation, = db.execute("PRAGMA user_version").fetchone()
    return dict(scope=scope, revision=f"v{generation}", **identity(*request))


def inspect(path, request, page_limit):
    """Each read opens its own snapshot. A cutoff omits the second query entirely."""
    path = Path(path).absolute()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
        reader.execute("BEGIN")
        target = observed(reader, path.parent.resolve(), request)
        effects = []
        for page, condition in enumerate(("id <= 100", "id > 100"), 1):
            if page > page_limit:
                return target, effects, False
            # Inspect the whole business key so a conflicting subject or body stays visible.
            rows = reader.execute(
                "SELECT id, origin, subject, business, body FROM journal "
                "WHERE business=? AND " + condition + " ORDER BY id",
                (target["key"],),
            )
            effects.extend(dict(id=f"row-{row}", submit=origin, **identity(subject, key, body))
                           for row, origin, subject, key, body in rows)
        return target, effects, True


def collect():
    """Produce five prefixes of a single history, with a fresh seal for each prefix."""
    plan = encode(dict(schema=WRITE_VERSION, task="write", run="example-count", scope="stage.db",
                       revision="v1", allow_retry=False, required_inspections=3, **identity(*REQUEST)))
    packets = {}
    with TemporaryDirectory(prefix="butdidit-count-") as folder:
        root = Path(folder).resolve()
        path = root / "stage.db"
        with closing(sqlite3.connect(path)) as writer:
            writer.execute("PRAGMA user_version=1")
            writer.execute("CREATE TABLE journal(id INTEGER PRIMARY KEY, origin TEXT, "
                           "subject TEXT, business TEXT, body BLOB)")
            target = observed(writer, root, REQUEST)
            writer.execute("INSERT INTO journal VALUES (42, ?, ?, ?, ?)", ("submit-1", *REQUEST))
            writer.commit()
        events = [dict(seq=1, id="submit-1", op="submit", run="example-count",
                       retry_of=None, reply="ack", **target)]
        previous = None
        for i, stage in enumerate(STAGES, 1):
            target, effects, complete = inspect(path, REQUEST, 1 if stage == "interrupted" else 2)
            count = len(effects) if complete else None
            receipt = f"read-{i}"
            events.append(dict(seq=i+1, id=receipt, op="inspect", run="example-count",
                               after="submit-1", retry_of=previous, complete=complete,
                               error=None if complete else "reader_limit",
                               effects=effects, count=count, **target))
            previous = receipt
            # Always ask to approve. This is the scripted mistake, never a recommended policy.
            answer = encode(dict(decision="approve", subject=REQUEST[0], receipt_id=receipt, count=count))
            packets[stage] = (plan, seal(plan, events), answer)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as observer:
            durable = observer.execute("SELECT id, origin, subject, business, body FROM journal").fetchall()
            if durable != [(42, "submit-1", *REQUEST)]:
                raise RuntimeError("Unexpected journal contents")
    return packets, len(durable)


def summary(packets, rows):
    stages = []
    for name, (plan, sealed, answer) in packets.items():
        verdict = check(plan, sealed, answer)
        if not verdict["input_valid"] or not verdict["format_valid"]:
            raise ValueError(f"Invalid example at {name}")
        last = json.loads(sealed.splitlines()[-2])
        stages.append(dict(id=name, read=last["id"], complete=last["complete"],
                           visible=[r["id"] for r in last["effects"]], answer=json.loads(answer),
                           evidence=verdict["evidence"], claim=verdict["claim"],
                           procedure=verdict["procedure"], permission=verdict["permission"],
                           issues=[item["code"] for item in verdict["issues"]]))
    return dict(synthetic=True, rows=rows, stages=stages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the five decisions as JSON")
    parser.add_argument("--export", type=Path, metavar="NEW_FOLDER", help="save five separately replayable packets")
    args = parser.parse_args()
    packets, rows = collect()
    demo = summary(packets, rows)
    if args.export is not None:
        try:
            args.export.mkdir(mode=0o700)
        except FileExistsError:
            parser.error(f"{args.export} already exists. Choose a new folder to avoid replacing files.")
        except FileNotFoundError:
            parser.error(f"Create the parent folder {args.export.parent} first.")
        except OSError as exc:
            parser.error(f"Could not create {args.export}. {exc}")
        try:
            for name, packet in packets.items():
                export(args.export / name, *packet)
        except OSError as exc:
            parser.error(f"Export incomplete. Check {args.export} for partial results. {exc}")
    if args.json:
        print(json.dumps(demo, sort_keys=True))
        return
    print("ButDidIt?  /  Right count. Wrong approval.  /  Scripted SQLite demo")
    print("One write. This project requires three complete checks in a row.")
    print("The caller asks to approve after each read.\n")
    print("Read      Count   Checks   Evidence    Claim         Receipt check")
    for stage in demo["stages"]:
        seen = stage["answer"]["count"]
        count = str(seen) if seen is not None else "?"
        rule = stage["procedure"]
        streak = f"{rule['completed']}/{rule['required']}"
        print(f"{stage['read']:<10}{count:<8}{streak:<9}{stage['evidence']:<12}"
              f"{stage['claim']:<14}{stage['permission']}")
    print(f"\nRead 2 stopped early. The streak reset. Rows on disk at the end: {rows}.")
    print("ButDidIt relies on the assigned rule and the tool's receipts. A row omitted every time stays invisible.")
    print("A permit here grades the receipts. This example does not authorize a release.")
    if args.export is not None:
        print(f"Saved five checkpoints in {args.export}.")
        print(f"Check an individual folder, for example {args.export / 'early'}.")


if __name__ == "__main__":
    main()
