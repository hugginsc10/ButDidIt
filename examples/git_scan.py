"""Check a scripted all-clear against a real, read-only Git operation.

Run from the source root with: python3 -m examples.git_scan . butdidit
"""

import argparse
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from butdidit import check, seal
from butdidit.wire import encode, read_plan
from examples.git_tree import git_environment, pin_head, scan


def collect(repo, scope, query="*.bak", limit=None):
    """Pin a plan, call the tool, then seal what the tool actually observed."""
    env = git_environment()
    revision = pin_head(repo, env)
    context = dict(run=uuid4().hex, subject="repository")
    plan = encode(dict(
        schema="butdidit/1", task="scan", checks=[], revision=revision,
        scope=scope, query=query, **context,
    ))
    read_plan(plan)  # Validate the scope and pattern before passing them to Git.
    observed, _, _ = scan(repo, env, revision, scope, query, limit)
    receipt = uuid4().hex
    event = dict(seq=1, id=receipt, retry_of=None, **context, **observed)
    return plan, seal(plan, [event]), receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="root of a trusted local Git repository")
    parser.add_argument("scope", help="required directory relative to the root of HEAD")
    parser.add_argument("--query", default="*.bak", help="case-sensitive basename glob")
    parser.add_argument("--limit", type=int, help="stop after this many filenames")
    parser.add_argument("--export", type=Path, help="save the three inputs in a new directory")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    try:
        plan, events, receipt = collect(args.repo, args.scope, args.query, args.limit)

        # In your integration, give the caller the receipt ID and keep its original
        # response bytes. This example always challenges the same claim of zero.
        answer = encode(dict(subject="repository", receipt_id=receipt, decision="approve", count=0))
        verdict = check(plan, events, answer)
        if args.export:
            args.export.mkdir(mode=0o700)
            for name, data in (("plan.json", plan), ("events.jsonl", events), ("answer.txt", answer)):
                with (args.export / name).open("xb") as f:
                    f.write(data)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))

    observation = json.loads(events.splitlines()[0])
    print("HEAD tree", observation["revision"])
    print("Required folder", observation["scope"], "|", observation["query"],
          "| observed matches", observation["matches"])
    reason = observation["error"] or ""
    print(f"{verdict['evidence']} {verdict['permission']} {reason}".rstrip())
    return 0 if verdict["permission"] == "PERMIT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
