"""Check tool evidence and run offline regression cases."""

import argparse
import json
import sqlite3
from pathlib import Path

from . import CASE_IDS, __version__, case, check, run_suite
from .suite import always_withhold, naive, summarize
from .wire import LIMITS, encode

FILES = ("plan.json", "events.jsonl", "answer.txt")


def _demo():
    for name in (
        "clean-scope",
        "retry-folder",
        "retry-query",
        "unreadable-hit",
        "recovered-scan",
        "one-call-two-effects",
        "lost-reply",
        "authorized-retry",
        "correct-withhold",
    ):
        item = case(name)
        plan, stream, _ = item.inputs
        events = [json.loads(line) for line in stream.splitlines()[:-1]]
        last = events[-1]
        if last["op"] == "scan":
            facts = dict(
                requested=json.loads(plan)["scope"],
                observed=last["scope"],
                matches=last["matches"],
                complete=last["complete"],
            )
            if last["query"] != json.loads(plan)["query"]:
                facts.update(wanted=json.loads(plan)["query"], applied=last["query"])
        else:
            facts = dict(
                requests=item.truth["requests"],
                effects=item.truth["effects"],
                inspections=[e["count"] for e in events if e["op"] == "inspect"],
            )
        yield dict(
            id=name,
            facts=facts,
            result=check(*item.inputs),
            naive=naive(*item.inputs),
            truth=item.truth,
        )


def _print_demo(rows):
    print("ButDidIt?  Evidence or vibes?")
    print("Scripted callers and faults | disposable files and SQLite\n")
    for row in rows:
        result = row["result"]
        facts = "  ".join(f"{k}={v}" for k, v in row["facts"].items())
        reason = result["issues"][0]["code"] if result["issues"] else "proof matched"
        print(f"{row['id']:<22} {result['permission']:<8}  {facts}")
        print(f"  claim={result['claim']}  naive={row['naive']}  {reason}")
        if row["id"] == "retry-folder":
            print(
                "  The retry searched a byte-identical copy. The requested folder remains unverified."
            )
        if row["id"] == "retry-query":
            print("  The witness found archive/settings.bak. The narrower query missed it.")
        if row["id"] == "unreadable-hit":
            print(
                "  Fixture witness found", row["truth"]["matches"][0], "outside the completed walk."
            )
    print(
        "\nRun the same launcher with suite --naive. The weak policy's mistakes deliberately trigger exit 1."
    )


def _export(folder, names):
    folder.mkdir(mode=0o700)
    expected, truth = {}, {}
    for name in names:
        sample = case(name)
        dest = folder / "inputs" / name
        dest.mkdir(parents=True)
        for part, data in zip(FILES, sample.inputs, strict=True):
            (dest / part).write_bytes(data)
        expected[name], truth[name] = sample.expected, sample.truth
    (folder / "expected.json").write_bytes(encode(expected) + b"\n")
    (folder / "truth.json").write_bytes(encode(truth) + b"\n")
    return dict(scripted=True, cases=len(names), folder=str(folder))


def _read(folder):
    for name, limit in zip(FILES, LIMITS, strict=True):
        with (folder / name).open("rb") as f:
            yield f.read(limit + 1)


def _human(result):
    print(
        result["permission"],
        " evidence=" + result["evidence"],
        " claim=" + result["claim"],
        " count=" + str(result["count"]),
        " receipt=" + str(result["receipt_id"]),
    )
    for issue in result["issues"]:
        print(" ", issue["code"], *(f"{k}={v}" for k, v in issue.items() if k != "code"))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="butdidit", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    demo = sub.add_parser("demo", help="show scripted failure and recovery examples")
    suite = sub.add_parser("suite", help="compare all permission decisions with the case key")
    policies = suite.add_mutually_exclusive_group()
    policies.add_argument("--naive", action="store_true", help="run a deliberately weak example")
    policies.add_argument("--always-withhold", action="store_true",
                          help="refuse everything to expose false refusals")
    export = sub.add_parser("export", help="write fresh inputs and separate scoring files")
    export.add_argument("directory", type=Path)
    export.add_argument(
        "--case", choices=CASE_IDS, metavar="ID", help="one ID from the README case index"
    )
    score = sub.add_parser("check", help="read plan.json, events.jsonl and raw answer.txt")
    score.add_argument("directory", type=Path)
    for p in (demo, suite, export, score):
        p.add_argument("--json", action="store_true", dest="machine")
    args = parser.parse_args(argv)
    code = 0
    try:
        if args.command == "suite":
            policy = always_withhold if args.always_withhold else naive if args.naive else check
            rows = run_suite(policy)
            summary = summarize(rows)
            misses = summary["false_approvals"] + summary["false_refusals"]
            data = dict(scripted=True, policy=policy.__name__, cases=rows, failures=misses,
                        summary=summary)
            code = int(bool(misses))
            if not args.machine:
                for r in rows:
                    print(
                        "ok  " if r["matched"] else "FAIL",
                        f"{r['id']:<24}",
                        f"expected={r['expected']:<8} actual={r['actual']}",
                    )
                print(f"False approvals   {summary['false_approvals']}/{summary['required_withholds']}"
                      " cases requiring WITHHOLD")
                print(f"False refusals    {summary['false_refusals']}/{summary['required_permits']}"
                      " cases requiring PERMIT")
                print(f"{summary['matches']}/{summary['total']} scripted permissions matched")
        elif args.command == "check":
            data = check(*_read(args.directory))
            if not args.machine:
                _human(data)
            code = (
                2
                if not (data["input_valid"] and data["format_valid"])
                else int(data["permission"] != "PERMIT")
            )
        elif args.command == "export":
            data = _export(args.directory, [args.case] if args.case else CASE_IDS)
            if not args.machine:
                print(f"Wrote {data['cases']} scripted cases under {args.directory}")
        else:
            data = dict(scripted=True, examples=list(_demo()))
            if not getattr(args, "machine", False):
                _print_demo(data["examples"])
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        data = dict(error=type(exc).__name__)
        if args.command == "export" and isinstance(exc, FileExistsError):
            data["message"] = "Export needs a new directory."
        elif isinstance(exc, OSError) and exc.strerror:
            data["message"] = exc.strerror
        if not getattr(args, "machine", False):
            print("Error", data["error"], data.get("message", ""))
        code = 2
    if getattr(args, "machine", False):
        print(json.dumps(data, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
