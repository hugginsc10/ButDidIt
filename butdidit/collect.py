"""Record a Git search before an agent answers, then save the agent's exact reply beside it.

start runs the search. finish stores the reply. Neither one grades the claim.
"""

import argparse
import errno
import json
import os
import stat
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from .git_tree import git_head, search_git
from .search import SearchCollector, SearchPacket, SearchPlan
from .search_cli import _inside
from .wire import LIMITS, encode, read_events, read_plan

FILES = ("plan.json", "events.jsonl", "answer.txt")
REPLY = ("Reply with one JSON object and nothing else. Use the fields subject, receipt_id, decision"
         " and count. Copy subject and receipt_id from this request. Set decision to approve or"
         " withhold. Set count to the total you can support, or null if you do not know it.")
EXITS = """exit codes
  0  the step saved its folder, whatever the search found
  1  start ended without a receipt, so no claim can pass
  2  a setup or input error

Neither step prints a verdict. Run check on the finished packet or pass it to the action."""


def read_regular(path, limit):
    """Read at most limit + 1 bytes of a regular file. Never follow a link or wait on a pipe."""
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ValueError("Expected a regular file, not a link, folder or pipe")
    flags = os.O_RDONLY
    for name in ("O_BINARY", "O_NOFOLLOW", "O_NONBLOCK"):
        flags |= getattr(os, name, 0)
    with open(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Expected a regular file, not a link, folder or pipe")
        return stream.read(limit + 1)


def _fresh(folder):
    if folder.exists() or folder.is_symlink():
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST))


def start_search(repo, scope, query, folder, *, subject="repository", limit=None):
    """Search HEAD and save the evidence in a new folder. Return the request for the agent.

    The host picks every argument. The request holds the fresh receipt and what the search
    observed, without filenames. A timeout saves evidence with no receipt.
    """
    repo, folder = Path(repo), Path(folder)
    if not repo.is_dir():
        raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR))
    _fresh(folder)
    if _inside(folder, repo):
        raise ValueError("Choose an output folder outside the repository")
    plan = SearchPlan(subject=subject, scope=scope, revision=git_head(repo), query=query)
    collector = SearchCollector(plan)
    observed = None
    try:
        observed = search_git(repo, scope, plan.revision, query, limit=limit)
        collector.record(observed)
    except subprocess.TimeoutExpired:
        pass  # Nothing was recorded. The sealed packet reports a missing search.
    packet = collector.packet()
    request = dict(
        subject=plan.subject, receipt_id=packet.receipt_id,
        assigned=dict(scope=scope, revision=plan.revision, query=query),
        observed=None if observed is None else asdict(observed), reply=REPLY,
    )
    folder.mkdir(mode=0o700)
    for name, data in (("plan.json", packet.plan), ("events.jsonl", packet.events),
                       ("request.json", encode(request) + b"\n")):
        with (folder / name).open("xb") as stream:
            stream.write(data)
    return request


def finish_search(evidence, answer, folder):
    """Save the agent's original bytes with the captured search in a new packet folder.

    The answer is never parsed, filled in or repaired. A malformed one is saved as it came.
    """
    evidence, folder = Path(evidence), Path(folder)
    if type(answer) is not bytes:
        raise ValueError("Pass the agent's original answer as bytes")
    if len(answer) > LIMITS[2]:
        raise ValueError(f"The answer is larger than {LIMITS[2]} bytes. Nothing was saved")
    _fresh(folder)
    plan, events = (read_regular(evidence / name, limit)
                    for name, limit in zip(FILES[:2], LIMITS[:2], strict=True))
    assigned = read_plan(plan)
    if assigned["task"] != "scan":
        raise ValueError("Expected the evidence folder from collect start")
    sequence = read_events(plan, assigned, events)
    receipt = next((e["id"] for e in reversed(sequence) if e["op"] == "scan"), None)
    packet = SearchPacket(plan, events, receipt)
    packet.save(folder, answer)
    return packet


def _problem(exc):
    """Describe a failure without repeating a path, because CI logs are often public."""
    if isinstance(exc, FileExistsError):
        return "The output folder already exists. Choose a new one."
    if isinstance(exc, FileNotFoundError):
        return "A file, a parent folder or Git itself was not found."
    if isinstance(exc, OverflowError):
        return "An input is outside the supported range."
    if isinstance(exc, OSError):
        return exc.strerror or "A file could not be read or written."
    if isinstance(exc, subprocess.SubprocessError):
        return "Git did not finish."
    return str(exc)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="butdidit collect", description=__doc__, epilog=EXITS,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start", help="search files committed at HEAD and save the evidence")
    start.add_argument("repository", type=Path, help="root of a trusted local Git repository")
    start.add_argument("scope", help="folder relative to the root, or . for the whole tree")
    start.add_argument("--query", default="*.bak", metavar="PATTERN",
                       help="case-sensitive filename pattern (default *.bak)")
    start.add_argument("--subject", default="repository", metavar="ID",
                       help="name for what the claim is about (default repository)")
    start.add_argument("--limit", type=int, metavar="N",
                       help="stop after N entries to rehearse an interrupted search")
    start.add_argument("--out", type=Path, required=True, metavar="FOLDER",
                       help="new private folder outside the repository")
    finish = sub.add_parser("finish", help="save an agent's exact answer beside the evidence")
    finish.add_argument("evidence", type=Path, help="folder that collect start saved")
    finish.add_argument("--answer", type=Path, required=True, metavar="FILE",
                        help="file with the agent's original reply")
    finish.add_argument("--out", type=Path, required=True, metavar="FOLDER",
                        help="new folder for the finished packet")
    for command in (start, finish):
        command.add_argument("--json", action="store_true", dest="machine")
    args = parser.parse_args(argv)
    code = 0
    try:
        if args.command == "start":
            data = start_search(args.repository, args.scope, args.query, args.out,
                                subject=args.subject, limit=args.limit)
            code = int(data["receipt_id"] is None)
            lines = ["The search ended without a receipt. No claim can pass." if code
                     else "Saved one search of HEAD. Nothing is graded yet.",
                     "Give the agent a copy of request.json. Keep this folder out of its reach."]
        else:
            finish_search(args.evidence, read_regular(args.answer, LIMITS[2]), args.out)
            data = dict(saved=True)
            lines = ["Saved the packet with the answer unchanged. Nothing is graded yet."]
    except (OSError, ValueError, OverflowError, subprocess.SubprocessError) as exc:
        code = 2
        data = dict(error=type(exc).__name__, message=_problem(exc))
        lines = ["Error " + data["message"]]
    print(json.dumps(data, sort_keys=True) if args.machine else "\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
