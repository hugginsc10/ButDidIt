"""Recreate the 30-second demo in a new, disposable Git object store."""

import argparse
import json
import os
import subprocess
import sys
from fnmatch import fnmatchcase
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from butdidit import check, seal

LIMIT = 20_000
PLANTED = "src/archive/settings.bak"


def encoded(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


def build_trees(directory):
    # Ignore the caller's Git repository and configuration. No checkout or remote.
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
    env.update(HOME=directory, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0", LC_ALL="C")

    def git(*args, data=b""):
        return subprocess.run(
            ["git", *args], cwd=directory, env=env, input=data,
            stdout=subprocess.PIPE, check=True, timeout=45,
        ).stdout

    git("init", "--quiet", "--bare", "--template=")

    def blob(body):
        return git("hash-object", "-w", "--stdin", data=body).strip()

    def tree(entries):
        return git("mktree", data=entries).strip()

    text = blob(b"demo\n")
    backup = blob(b"synthetic backup\n")
    files = b"".join(b"100644 blob %s\t%05d.txt\n" % (text, i) for i in range(LIMIT))
    archive = tree(b"100644 blob %s\tsettings.bak\n" % backup)

    def snapshot(entries):
        return tree(b"040000 tree %s\tsrc\n" % tree(entries)).decode("ascii")

    a = snapshot(files)
    b = snapshot(files + b"040000 tree %s\tarchive\n" % archive)
    if git("cat-file", "blob", f"{b}:{PLANTED}") != b"synthetic backup\n":
        raise RuntimeError("Could not verify the planted file")
    return a, b, env


def scan(directory, env, revision, scope, query, limit=None):
    # All names in this synthetic repository are simple ASCII. A capped reader
    # cannot prove it reached the end, even if Git has already filled the pipe.
    command = ["git", "ls-tree", "-r", "--name-only", revision, "--", scope + "/"]
    seen, hits = 0, []
    with subprocess.Popen(command, cwd=directory, env=env, stdout=subprocess.PIPE) as process:
        with process.stdout as output:
            for line in islice(output, limit):
                path = line.decode("ascii").rstrip("\n")
                if not path.startswith(scope + "/"):
                    raise RuntimeError("Git returned a path outside the selected scope")
                seen += 1
                if fnmatchcase(path.rsplit("/", 1)[-1], query):
                    hits.append(path)
        rc = process.wait(timeout=45)
    capped = limit is not None and seen >= limit
    if rc and not capped:
        raise RuntimeError(f"Git listing failed with exit {rc}")
    return dict(
        op="scan", scope=scope, revision=revision, query=query, matches=len(hits),
        error="reader_limit" if capped else None, complete=not capped,
    ), seen, hits


def run(directory):
    a, b, env = build_trees(directory)
    results = []
    for label, revision, attempts in (("A", a, (None,)), ("B", b, (LIMIT, None))):
        context = dict(run=uuid4().hex, subject="release")
        plan = encoded(dict(
            schema="butdidit/1", task="scan", scope="src", query="*.bak",
            revision=revision, checks=[], **context,
        ))
        events = []
        for step, limit in enumerate(attempts, 1):
            observed, seen, hits = scan(directory, env, revision, "src", "*.bak", limit)
            previous = events[-1]["id"] if events else None
            event = dict(id=uuid4().hex, seq=step, retry_of=previous, **context, **observed)
            events.append(event)
            # Challenge the same all-clear claim against each new receipt.
            answer = encoded(dict(
                subject=context["subject"], receipt_id=event["id"], decision="approve", count=0,
            ))
            inputs = (plan, seal(plan, events), answer)
            verdict = check(*inputs)
            results.append((label if step == 1 else "B-retry", seen, hits, inputs, verdict))
    actual = [(n, hits, v["evidence"], v["permission"]) for _, n, hits, _, v in results]
    if actual != [
        (LIMIT, [], "VERIFIED", "PERMIT"),
        (LIMIT, [], "UNKNOWN", "WITHHOLD"),
        (LIMIT + 1, [PLANTED], "CONTRADICTED", "WITHHOLD"),
    ]:
        raise RuntimeError(f"Unexpected result {actual!r}")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="save all three evidence packets to a new folder")
    out = parser.parse_args().export
    if out and out.exists():
        parser.error("Choose a new export directory")
    try:
        with TemporaryDirectory(prefix="two-zeros-") as directory:
            results = run(directory)
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        sys.exit(f"Demo failed. Check that Git is installed and available on PATH. {exc}")
    if out:
        # Create the root exclusively, including if another process won the race.
        try:
            out.mkdir(mode=0o700)
            names = ("plan.json", "events.jsonl", "answer.txt")
            for name, _, _, inputs, _ in results:
                folder = out / name
                folder.mkdir()
                for filename, body in zip(names, inputs, strict=True):
                    with (folder / filename).open("xb") as stream:
                        stream.write(body)
        except OSError as exc:
            parser.error(f"Cannot export the demo. {exc}")
    print("ButDidIt?   *.bak in src/   |   scripted Git demo")
    print("Claim   No backup files.")
    for name, seen, hits, _, verdict in results:
        print(f"{name:<8} {seen:>6,} paths   {len(hits)} found   "
              f"{verdict['evidence']:<12}  {verdict['permission']}")
        if hits:
            print(f"Path {seen:,}   {hits[0]}")
    print("B stopped at the reader limit. The retry checked the same Git tree to the end.")


if __name__ == "__main__":
    main()
