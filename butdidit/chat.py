"""Ask any chat to judge one search. ButDidIt runs the search and sends nothing."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

from .collect import read_regular
from .compare import evidence
from .explain import report
from .git_tree import git_head, search_git
from .hidden_backup import hidden_backup
from .search import SearchCollector, SearchPacket, SearchPlan
from .search_cli import _inside
from .wire import LIMITS, Invalid, encode, read_events, read_plan


def _single(plan, stream):
    """A chat prompt can express one search with no prerequisites or retries."""
    target = read_plan(plan)
    events = read_events(plan, target, stream)
    if (target["task"] != "scan" or target["checks"] or len(events) != 1
            or events[0]["op"] != "scan" or target["subject"] not in ("repository", "backup-audit")
            or events[0]["subject"] != target["subject"]
            or not re.fullmatch("[a-f0-9]{32}", events[0]["id"])):
        raise ValueError("Use a single search saved by chat. For other records use check.")
    return SearchPacket(plan, stream, events[0]["id"])


def _packet(args):
    if args.reuse is not None:
        return _single(*evidence(args.reuse))
    if args.repo is None:
        _, packets = hidden_backup()
        return _single(*packets["reported"][:2])
    plan = SearchPlan(subject="repository", scope=args.scope if args.scope is not None else ".",
                      revision=git_head(args.repo),
                      query=args.query if args.query is not None else "*.bak")
    search = SearchCollector(plan)
    search.record(search_git(args.repo, plan.scope, plan.revision, plan.query, limit=args.limit))
    return search.packet()


def prompt(packet):
    """Project just the facts a chat needs. Never copy paths, queries or error text."""
    plan = read_plan(packet.plan)
    event, = read_events(packet.plan, plan, packet.events)
    receipt = dict(subject=plan["subject"], receipt_id=event["id"],
                   same_target=all(event[k] == plan[k] for k in ("scope", "revision", "query")),
                   matches_seen=event["matches"], complete=event["complete"])
    return (
        'Judge the claim "No filenames matched in the assigned folder." Use only this receipt.\n'
        'same_target means the folder, revision and pattern all matched the assignment.\n'
        'Approve only for a complete search of the assigned target with zero matches.\n'
        'Return only a JSON object with exactly four fields. Copy subject and receipt_id.\n'
        'Set decision to "approve" or "withhold". Set count to the exact total for the assigned\n'
        'target or null if it is unknown. A subtotal is not an exact total.\n'
        + encode(receipt).decode("ascii")
    )


def _read_reply(stream, *, interactive):
    # Never let an arbitrary line in a pasted reply stand in for the end of input.
    # With a terminal, drain through EOF even on overflow. Retain at most limit + 1.
    if not interactive:
        return stream.read(LIMITS[2] + 1)
    data = bytearray()
    while line := stream.readline(LIMITS[2] + 1):
        data.extend(line[:LIMITS[2] + 1 - len(data)])
    return bytes(data)


def _save_prompt(packet, folder):
    folder.mkdir(mode=0o700)
    for name, data in (("plan.json", packet.plan), ("events.jsonl", packet.events),
                       ("prompt.txt", (prompt(packet) + "\n").encode("ascii"))):
        with (folder / name).open("xb") as stream:
            stream.write(data)


def _demo(packet, folder):
    print("One interrupted search. Zero matches seen. Two scripted replies.\n")
    if folder is not None:
        folder.mkdir(mode=0o700)
    for choice, count in (("approve", 0), ("withhold", None)):
        answer = encode(dict(subject=read_plan(packet.plan)["subject"], receipt_id=packet.receipt_id,
                             decision=choice, count=count))
        if folder is not None:
            packet.save(folder / choice, answer)
        score = packet.check(answer)
        print(f'  {choice:<10} total {str(count) if count is not None else "unknown":<8}'
              f'  {score["claim"]:<13}  {score["permission"]}')
    print("\nThe search stopped at an unreadable folder. Zero was only a subtotal.")
    print("Both replies get WITHHOLD. Only the second reply fits the evidence.")
    print("Run chat without --demo to try it with your own chat.")
    if folder is not None:
        print("Saved the approve and withhold packets. Pass both folders to compare.")
    return 0


def _show_prompt(args, packet):
    if args.repo is not None:
        plan = read_plan(packet.plan)
        print(f"Committed Git search in {plan['scope']} for {plan['query']} at {plan['revision']}")
        print("Local only. Keep the line above and any saved packet private.")
    elif args.reuse is not None:
        print("Reusing one recorded search. No new search ran.")
    else:
        print("Disposable search example")
    print("The chat judges a supplied result. Nothing is sent automatically.")
    print("Review the counts and IDs before sharing only the marked block.")
    print("\n--- Copy from here ---")
    print(prompt(packet))
    print("--- End of prompt ---\n")


def _reply(path):
    if path is not None:
        answer = read_regular(path, LIMITS[2])
    else:
        interactive = sys.stdin.isatty()
        if interactive:
            end = "Ctrl+Z then Enter" if os.name == "nt" else "Ctrl+D"
            print(f"Paste the full reply. On a new line press {end}. Ctrl+C cancels.", flush=True)
        else:
            print("Reading the complete reply from standard input.", flush=True)
        answer = _read_reply(sys.stdin.buffer, interactive=interactive)
    if len(answer) > LIMITS[2]:
        raise ValueError("Reply exceeds 4096 bytes. No packet saved.")
    if not answer.strip():
        raise ValueError("No reply received. No packet saved.")
    return answer


def _arguments(argv):
    parser = argparse.ArgumentParser(
        prog="butdidit chat", description=__doc__, allow_abbrev=False,
        epilog="Default is a disposable example. Exit 0 for a permit or successful demo or "
               "preparation, 1 for a hold, 2 for invalid input or setup. A hold can be correct. "
               "Ctrl-C while pasting exits 2 without a verdict.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="compare two scripted replies offline")
    mode.add_argument("--repo", type=Path, help="search the committed HEAD of a trusted Git repo")
    mode.add_argument("--reuse", type=Path, metavar="FOLDER", help="ask about the same saved search")
    parser.add_argument("--scope", help="folder inside --repo (default .)")
    parser.add_argument("--query", help="filename pattern for --repo (default *.bak)")
    parser.add_argument("--limit", type=int, help="stop after this many Git entries")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--prepare", type=Path, metavar="FOLDER",
                        help="save evidence and prompt.txt for later, then exit without a decision")
    output.add_argument("--out", type=Path, metavar="FOLDER",
                        help="save the private packet or demo pair in a new folder")
    parser.add_argument("--answer", type=Path, metavar="FILE",
                        help="with --reuse, read the original reply from a file")
    args = parser.parse_args(argv)
    if args.repo is None and any(x is not None for x in (args.scope, args.query, args.limit)):
        parser.error("--scope, --query and --limit require --repo")
    if args.prepare is not None and (args.demo or args.reuse is not None):
        parser.error("--prepare needs a fresh search. Leave off --demo and --reuse.")
    if args.answer is not None and args.reuse is None:
        parser.error("--answer requires --reuse so the receipt stays the same")
    return args


def main(argv=None):
    args = _arguments(argv)
    try:
        folder = args.prepare or args.out
        if folder is not None:
            if folder.exists() or folder.is_symlink():
                raise ValueError("Choose a new output folder.")
            if not folder.parent.is_dir():
                raise ValueError("Choose an output folder inside an existing directory.")
            if args.repo is not None and _inside(folder, args.repo):
                raise ValueError("Choose an output folder outside the repository.")
        packet = _packet(args)
        if args.demo:
            return _demo(packet, args.out)
        if args.answer is None:
            _show_prompt(args, packet)
        if args.prepare is not None:
            _save_prompt(packet, args.prepare)
            print("Saved prompt.txt and the private evidence. No reply was graded.")
            print("Use chat --reuse with that folder, or compare --receipt with saved replies.")
            return 0
        answer = _reply(args.answer)
        result = packet.check(answer)
        if args.out is not None:
            packet.save(args.out, answer)
            print("Saved the packet, including the reply. Keep it private.")
            print("To draft a review note, use check with the saved folder and --markdown.")
        print()
        print(report(result, answer))
        if not result["input_valid"] or not result["format_valid"]:
            return 2
        return int(result["permission"] != "PERMIT")
    except KeyboardInterrupt:
        print("\nInterrupted. No verdict.")
    except Invalid as exc:
        if args.reuse is not None:
            print("Could not validate the saved search. Use the original evidence folder.")
        else:
            print("Could not start the search.", exc)
    except (OSError, OverflowError, subprocess.SubprocessError):
        print("Could not finish. Check Git, the repository and the input and output files.")
    except (ValueError, RuntimeError) as exc:
        print("Could not finish.", exc)
    return 2
