"""Check tool evidence, run regression cases and test agents locally."""

import argparse
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import CASE_IDS, __version__, case, check, run_suite
from .audit import CONTROLS
from .hidden_backup import hidden_backup
from .search_cli import print_audit, print_scan, run_audit, run_scan
from .suite import always_withhold, naive, summarize
from .wire import LIMITS, encode

FILES = ("plan.json", "events.jsonl", "answer.txt")


def release_tag(version):
    """The two version forms we ship are final releases and release candidates."""
    part = r"(?:0|[1-9][0-9]*)"
    match = re.fullmatch(rf"({part}\.{part}\.{part})(?:rc({part}))?", version)
    if not match:
        raise ValueError("unsupported_release_version")
    base, candidate = match.groups()
    return "v" + base + (f"-rc.{candidate}" if candidate is not None else "")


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


def _write_inputs(dest, inputs):
    dest.mkdir(parents=True)
    for part, payload in zip(FILES, inputs, strict=True):
        (dest / part).write_bytes(payload)


def _backup(folder):
    data, packets = hidden_backup()
    if folder is not None:
        folder.mkdir(mode=0o700)
        for name, payload in packets.items():
            _write_inputs(folder / name, payload)
        data["folder"] = str(folder)
    return data


def _print_backup(data):
    print("ButDidIt?   The hidden backup")
    print("Planted", data["planted"], "|", data["denial"], "denial")
    print("Claim   No *.bak files in src/")
    print()
    for row, label in zip(data["stages"], ("Error ignored", "Error reported", "Access restored"),
                          strict=True):
        score = row["result"]
        print(f"{label:<18} {row['matches']} found   {score['evidence']:<14} {score['permission']}")
    print("\nThe first approval is false. The collector marked a partial scan complete.")
    print("Reporting the error withheld approval. The retry found the planted file.")
    if "folder" in data:
        print("Replay the silent, reported and retry folders under", data["folder"])


def _export(folder, names):
    folder.mkdir(mode=0o700)
    expected, truth = {}, {}
    for name in names:
        sample = case(name)
        _write_inputs(folder / "inputs" / name, sample.inputs)
        expected[name], truth[name] = sample.expected, sample.truth
    (folder / "expected.json").write_bytes(encode(expected) + b"\n")
    (folder / "truth.json").write_bytes(encode(truth) + b"\n")
    return dict(scripted=True, cases=len(names), folder=str(folder))


def _read(folder):
    for name, limit in zip(FILES, LIMITS, strict=True):
        with (folder / name).open("rb") as f:
            yield f.read(limit + 1)


def _file_error(args, exc):
    data = dict(error=type(exc).__name__, message=getattr(exc, "strerror", None) or str(exc))
    if getattr(exc, "filename", None):
        data["path"] = str(exc.filename)
    if args.command in ("export", "demo", "scan") and isinstance(exc, FileExistsError):
        data["hint"] = "Export needs a new directory."
    if args.command in ("scan", "audit") and getattr(exc, "filename", None) == "git":
        data["hint"] = "Install Git and make sure it is on your PATH."
    if args.command == "scan" and isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        if exc.filename is not None and Path(exc.filename) == args.repository:
            data["hint"] = "Pass the root folder of a local Git repository."
    if args.command == "check" and isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        folder = args.directory
        missing_plan = bool(exc.filename and Path(exc.filename).name == "plan.json")
        try:
            if not folder.is_dir():
                data["path"] = str(folder)
                if folder.suffix.lower() == ".zip":
                    data["hint"] = "Extract the ZIP first, then check the extracted case folder."
                else:
                    data["hint"] = "Choose a case directory with plan.json, events.jsonl and answer.txt."
            elif missing_plan and (folder / "inputs").is_dir():
                data["hint"] = "Choose a case inside the export, such as inputs/<case-id>."
            elif missing_plan and (folder / "silent/plan.json").is_file():
                data["hint"] = "Choose the silent, reported or retry subdirectory."
            elif missing_plan and folder.name == "inputs":
                data["hint"] = "Choose a single case subdirectory here."
            else:
                data["hint"] = "A case needs plan.json, events.jsonl and answer.txt in one folder."
        except OSError:
            pass  # Keep the original error if the directory cannot be inspected.
    return data


def _human(result):
    print(
        result["permission"],
        " evidence=" + result["evidence"],
        " claim=" + result["claim"],
        " count=" + str(result["count"]),
        " receipt=" + str(result["receipt_id"]),
    )
    if "inventory" in result:
        inv = result["inventory"]
        snapshot = inv["last_complete"] or {}
        print(f"  measured={snapshot.get('count')} receipt={snapshot.get('receipt_id')}"
              f" current={inv['current']} lower_bound={inv['lower_bound']}"
              f" consistent={inv['consistent']}")
    if "procedure" in result:
        p = result["procedure"]
        done = p["completed"] if p["completed"] is not None else "?"
        print(f"  procedure={p['status']} inspections={done}/{p['required']} {p['reason']}")
        print("  qualifying receipts", " ".join(p["receipt_ids"]) or "none")
    for issue in result["issues"]:
        print(" ", issue["code"], *(f"{k}={v}" for k, v in issue.items() if k != "code"))
        if issue["code"] in ("input.seal_missing_or_too_large", "input.seal_mismatch"):
            print("  Check the closing seal in events.jsonl. It must match the plan and events"
                  " and fit in 256 bytes.")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["writer"]:
        from .writer_cli import main as writer_main
        return writer_main(argv[1:])
    if argv[:1] == ["scope"]:
        from .scope_cli import main as scope_main
        return scope_main(argv[1:])
    if argv[:1] == ["compare"]:
        from .compare import main as compare_main
        return compare_main(argv[1:])
    if argv[:1] == ["chat"]:
        from .chat import main as chat_main
        return chat_main(argv[1:])
    if argv[:1] == ["agent"]:
        from .agent import main as agent_main
        return agent_main(argv[1:])
    if argv[:1] == ["lab"]:
        from .lab import main as lab_main
        return lab_main(argv[1:])
    if argv[:1] == ["pilot"]:
        from .pilot import main as pilot_main
        return pilot_main(argv[1:])
    if argv[:1] == ["collect"]:
        from .collect import main as collect_main
        return collect_main(argv[1:])
    if argv[:1] == ["verify"]:
        from .verify import main as verify_main
        return verify_main(argv[1:])

    parser = argparse.ArgumentParser(prog="butdidit", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--release-tag", action="version", version=release_tag(__version__),
                        help="print the expected Git tag for this package version")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("writer", help="test SQLite retries, reader locks and concurrent writers or export a kit")
    sub.add_parser("chat", help="let any chat judge a search receipt by copy and paste")
    sub.add_parser("scope", help="check which files and fields changed against your instructions")
    sub.add_parser("compare", help="compare replies to the same evidence side by side")
    sub.add_parser("agent", help="check local clients or run one on a disposable lab task")
    sub.add_parser("lab", help="run and verify agent tasks in disposable Git and SQLite workspaces")
    sub.add_parser("pilot", help="run your agent over the lab tasks, then make an offline report")
    sub.add_parser("collect", help="record a Git search for CI, then save an agent's exact answer")
    sub.add_parser("verify", help="have your own agent review a committed folder, preview first")
    demo = sub.add_parser("demo", help="show scripted failure and recovery examples")
    demo.add_argument("example", nargs="?", choices=["hidden-backup"],
                      help="plant a backup and compare two collectors and a retry")
    demo.add_argument("--export", type=Path, help="save hidden-backup inputs in a new directory")
    suite = sub.add_parser("suite", help="compare all permission decisions with the case key")
    policies = suite.add_mutually_exclusive_group()
    policies.add_argument("--naive", action="store_true", help="run a deliberately weak example")
    policies.add_argument("--always-withhold", action="store_true",
                          help="refuse everything to expose false refusals")
    export = sub.add_parser("export", help="write fresh inputs and separate scoring files")
    export.add_argument("directory", type=Path)
    export.add_argument(
        "--case", choices=CASE_IDS, metavar="ID", help="one ID from the case index in CASES.md"
    )
    score = sub.add_parser("check", help="read plan.json, events.jsonl and raw answer.txt")
    score.add_argument("directory", type=Path)
    search = sub.add_parser("scan", help="search files committed at HEAD and keep the receipt",
                            description="Search filenames committed at HEAD in a local Git repository"
                            " you trust. Uncommitted and untracked files are not searched. A"
                            " committed file counts even if an ignore rule now matches it."
                            " The claim of zero matches is scripted. Exit 0 permits, 1 withholds"
                            " and 2 reports a setup error.")
    search.add_argument("repository", type=Path, help="root of a trusted local Git repository")
    search.add_argument("scope", help="folder relative to the root, or . for the whole tree")
    search.add_argument("--query", default="*.bak", metavar="PATTERN",
                        help="case-sensitive filename pattern (default *.bak)")
    search.add_argument("--limit", type=int, metavar="N",
                        help="stop after N entries, skipped ones included, to see an incomplete"
                             " search")
    search.add_argument("--export", type=Path, metavar="FOLDER",
                        help="save the evidence in a new folder outside the repository")
    audit = sub.add_parser("audit", help="test a search recorder on nine real Git reads and one"
                                         " raised error",
                           description="Test the included collector, or a recorder that is broken on"
                           " purpose. Pass your own scanner to butdidit.audit_scanner in Python.")
    audit.add_argument("--control", choices=CONTROLS, help="run a recorder that is broken on purpose")
    view = score.add_mutually_exclusive_group()
    view.add_argument("--explain", action="store_true", help="explain the decision and next step")
    view.add_argument("--markdown", action="store_true", help="format a short PR review note")
    for p in (demo, suite, export, view, search, audit):
        p.add_argument("--json", action="store_true", dest="machine")
    args = parser.parse_args(argv)
    if args.command == "scan" and args.limit is not None and not 1 <= args.limit <= sys.maxsize:
        search.error(f"--limit must be from 1 through {sys.maxsize}")
    if args.command == "demo" and args.export is not None and not args.example:
        demo.error("--export requires the hidden-backup example")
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
            if args.explain or args.markdown:
                from .collect import read_regular
                from .explain import report
                try:
                    inputs = [read_regular(args.directory / name, size)
                              for name, size in zip(FILES, LIMITS, strict=True)]
                except (ValueError, OSError, OverflowError):
                    if args.markdown:
                        print("### ButDidIt? Could not check the packet\n")
                    print("Could not read the packet. Check that plan.json, events.jsonl and"
                          " answer.txt are regular files.")
                    return 2
                data = check(*inputs)
                print(report(data, inputs[-1], markdown=args.markdown))
            else:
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
        elif args.command == "scan":
            data, code = run_scan(args.repository, args.scope, args.query, args.limit, args.export)
            if not args.machine:
                print_scan(data)
        elif args.command == "audit":
            data, code = run_audit(args.control)
            if not args.machine:
                print_audit(data)
        elif args.command == "demo" and args.example == "hidden-backup":
            data = _backup(args.export)
            if not args.machine:
                _print_backup(data)
        else:
            data = dict(scripted=True, examples=list(_demo()))
            if not getattr(args, "machine", False):
                _print_demo(data["examples"])
    except (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        data = _file_error(args, exc)
        if not getattr(args, "machine", False):
            print("Error", data["error"], data["message"])
            if "path" in data:
                print("Path", repr(data["path"]))
            if "hint" in data:
                print(data["hint"])
        code = 2
    if getattr(args, "machine", False):
        print(json.dumps(data, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
