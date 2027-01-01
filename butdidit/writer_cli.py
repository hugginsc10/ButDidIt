"""Check SQLite retries, reader locks, competing reservations and overlapping writes."""

import argparse
from importlib.resources import files
from pathlib import Path

from . import __version__
from .contention import DEFAULT_MS, deadline_arg, run_cli
from .writer import demo
from . import overlap, writer_lock

_STARTER = '''"""ButDidIt {version} • Run python3 try_writer.py --demo before connecting your code."""

import json
import sys

try:
    from writer_check import WriterNotConnected, main
    if "--writer-lock" in sys.argv[1:]:
        from writer_lock import portable
    elif "--contention" in sys.argv[1:]:
        from writer_contention import portable
    elif "--all" in sys.argv[1:] or "--overlap" in sys.argv[1:]:
        from writer_overlap import portable
except ImportError:
    hint = "Keep all five Python files together. Use Python 3.10+ with SQLite and local imports enabled."
    if "--json" in sys.argv[1:]:
        mode = "demo" if "--demo" in sys.argv[1:] else "writer"
        if "--writer-lock" in sys.argv[1:]:
            mode = "writer_lock_demo" if mode == "demo" else "writer_lock"
        elif "--contention" in sys.argv[1:]:
            mode = "contention_demo" if mode == "demo" else "contention"
        elif "--overlap" in sys.argv[1:]:
            mode = "overlap_demo" if mode == "demo" else "overlap"
        elif "--all" in sys.argv[1:]:
            mode = "writer_all"
        problem = dict(mode=mode, status="ERROR", reason="setup_error", hint=hint, steps=[])
        if mode == "writer_all":
            problem["checks"] = dict()
        print(json.dumps(problem))
    else:
        print("Setup error. " + hint)
    raise SystemExit(2) from None


def write(db, key, payload):
    """Replace this function with a call to your trusted SQLite code.

    db is a fresh connection to a temporary database. Use the supplied table
    deliveries(id INTEGER PRIMARY KEY AUTOINCREMENT, business_key TEXT, payload BLOB).
    Commit new rows. For changed bytes on the same key preserve the row,
    end the transaction and return "CONFLICT". On a lock error roll back
    and re-raise. Do not close db or use a production connection.
    """
    raise WriterNotConnected("Connect your writer here")


if __name__ == "__main__":
    if set(sys.argv[1:]) & {{"--contention", "--all", "--overlap", "--writer-lock"}}:
        raise SystemExit(portable(__file__))
    if "--help" in sys.argv[1:] or "-h" in sys.argv[1:]:
        print("Check your writer with --all, --writer-lock, --contention or --overlap [--deadline-ms 3000] [--json].")
        print("Add --demo to --writer-lock, --contention or --overlap for the synthetic examples.")
    raise SystemExit(main(write))
'''

_README = """# Would your writer insert the same row twice?

This offline ButDidIt {version} check uses Python 3.10+ with SQLite. Run
`python3 try_writer.py --demo` for the two examples. Expect a duplicate
from the append-only writer and a pass from the reference writer.
The demo exits 0 if it reproduced both results. It skips your callback.

## Test your own code

1. Open `try_writer.py`. Replace the body of `write(db, key, payload)`.
   Call your trusted code with the supplied connection, text key and bytes.
   Keep the four helper modules and LICENSE next to the script.
2. Write to `deliveries(id INTEGER PRIMARY KEY AUTOINCREMENT, business_key TEXT NOT NULL,
   payload BLOB NOT NULL)`. The table allows repeats. Finish every transaction and
   leave the connection open. Return the string `CONFLICT` only if the key exists with
   different bytes. Keep the existing row intact. Other return values do not prove a write.
3. Run `python3 try_writer.py`. Add `--json` for CI. Exit 0 means all four deliveries
   passed, 1 means a failed check and 2 means setup, execution or inspection failed.
   Stop on any nonzero exit or missing result. The untouched starter exits 2.
   With `--json`, callback prints go to stderr. Keep sensitive data out of logs.

To try a failing implementation, replace the raise line with these two lines.

```python
    db.execute("INSERT INTO deliveries (business_key, payload) VALUES (?, ?)", (key, payload))
    db.commit()
```

Delivery two should show row IDs 1 and 2. See `reference_writer` in
`writer_check.py` for a working example. Use your own implementation for a real test.

## Optional reader-lock check

Run `python3 try_writer.py --demo --contention`. Three synthetic writers pass
the sequential test. Two hit a lock error on a conflict. One rolls back the
unchanged transaction and returns `CONFLICT`. The demo exits 0 when reproduced.

Use `python3 try_writer.py --contention --json` to check your own trusted
function separately. Each call reloads this file in a child process. Put setup
inside your function and guard any script entry point. Do not rely on globals.

1. A reader holds a snapshot. On a changed payload, end the transaction and
   return `CONFLICT`. The three original rows must remain intact.
2. In another file a reader blocks a new commit. For this policy, roll back
   and let the SQLite busy or locked exception reach the caller.
3. Only after a clean busy result, release the reader and retry once on a
   fresh connection. Commit exactly one new row and leave no transaction open.

The fixture uses DELETE journaling and a 150 ms SQLite busy timeout. Use
`--deadline-ms 3000` to set the budget for each call and worker exit (500 to
60000 ms). Setup has a separate ten-second limit. After a timeout the worker
is stopped. SQLite can recover the disposable file before the fresh read-only
check. Keep the fixture's journal mode. Committed rows are checked and pending
transaction state is unknown. Exit 0 means this policy passed, 1 a mismatch
and 2 an error or missing evidence. Require mode `contention` and status
`PASS` in CI. The default four-call test is separate and has no deadline.

## Two writers at once

Run `python3 try_writer.py --demo --overlap`. Both examples pass the sequential
and reader checks. Look for two rows under the same key with `lookup_first`.
The working `reference_writer` in writer_check.py reserves the transaction
before reading, and rolls back unchanged work. Its changed-data caller gets
`CONFLICT`. Both examples are specific to this table and SQLite settings.

Connect your own function, then run `python3 try_writer.py --all --json`.
Require exit 0, mode `writer_all` and status `PASS`. Inspect the sequential,
contention and overlap results separately. Exit 2 includes missing evidence,
errors and deadlines. Exit 1 signals a demonstrated failure when all checks
are conclusive. For the pairs alone, use `--overlap` and require mode `overlap`.

Each pair shares one fresh file across two threads with separate connections
and a 1000 ms SQLite busy timeout. A pauses on its first traced insert into
deliveries. B must attempt a write reservation or an insert during that pause.
The test allows up to 500 ms for that attempt and 200 ms for B to finish
before releasing A. Trace entries are attempts. A fresh connection checks the
actual rows and trigger log afterward. AB means either input matched the row.
Both callers must finish. A busy reply during confirmed overlap fails this
policy with writer_busy. Without the overlap, a busy reply or an otherwise
good outcome is UNKNOWN. Proven wrong rows or replies still fail. Some SQL
forms such as a leading WITH can miss the pause. Keep the trace and authorizer callbacks intact.

The default 3000 ms budget applies to the entire sequential group in --all,
to each held-reader call and to each pair including both threads. Each unit
has up to ten more seconds for setup. Keep your script free of top-level
side effects. Only the script itself is pinned across worker loads, so keep
its imports unchanged. The ordinary sequential command stays in-process.

## CONFLICT vs BUSY

Run `python3 try_writer.py --demo --writer-lock` for nine synthetic calls.
When the stored bytes differ, the caller expects CONFLICT. A reader can
block a commit on the way out of a Python context. A second writer can
block BEGIN IMMEDIATE before the lookup. The event labels mark attempts.
The examples isolate the two cases and also show a read with no blocker.

To require answers about existing keys while another connection holds
BEGIN IMMEDIATE, run `python3 try_writer.py --writer-lock --json`. This
optional policy is separate from `--all`. Require exit 0, mode
`writer_lock` and status `PASS`. Use both commands to require both policies.

Six calls with no competing lock and six with an idle writer reservation
use fresh files with empty, binary and long values. Matching retries should
return normally and changed bytes must return the literal string CONFLICT.
The string BUSY fails either case. Real SQLite busy or locked exceptions
also fail. Close each transaction without making changes, even temporary
ones. A separate connection checks rows and triggers after each worker.
The DELETE journal, 50 ms SQLite timeout and 3000 ms per-call budget
(with up to ten more seconds for setup) define one test environment.

This check never inserts through your writer. A function that skips all
inserts could pass. Test inserts with --all. For immutable deliveries,
`read_first` in writer_lock.py reads without reserving the writer. If
the lookup misses, it reserves and looks again before inserting.

## Scope

Each run starts with a new temporary database. A fresh connection checks committed
rows after the first write, an identical retry, a different key and a changed payload
under the first key. The test stops on the first problem. Counts cover the whole table.
Triggers help detect replacement even if the writer reuses an ID.

Only use trusted test code. All checks run with your permissions. The optional
workers discard their own stdout and stderr. They are not a security boundary.
Use the supplied database, keep the fixture schema and triggers intact, and leave
production services disconnected. These fixtures cannot verify other schedules,
external effects or an AI agent's statements.
"""

# Include the notice even when running from an installed wheel or a zipapp.
_LICENSE = """MIT License

Copyright (c) 2026 ButDidIt contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def kit_files():
    """The website ZIP and 'writer init' use the same seven files."""
    return {
        "try_writer.py": _STARTER.format(version=__version__).encode(),
        "writer_check.py": files("butdidit").joinpath("writer.py").read_bytes(),
        "writer_contention.py": files("butdidit").joinpath("contention.py").read_bytes(),
        "writer_lock.py": files("butdidit").joinpath("writer_lock.py").read_bytes(),
        "writer_overlap.py": files("butdidit").joinpath("overlap.py").read_bytes(),
        "README.md": _README.format(version=__version__).encode(),
        "LICENSE": _LICENSE.encode(),
    }


def main(argv):
    parser = argparse.ArgumentParser(prog="butdidit writer", description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    show = sub.add_parser("demo", help="run built-in examples", allow_abbrev=False)
    kind = show.add_mutually_exclusive_group()
    kind.add_argument("--writer-lock", action="store_true", help="show CONFLICT vs BUSY under two locks")
    kind.add_argument("--overlap", action="store_true", help="compare two writers on a shared file")
    kind.add_argument("--contention", action="store_true", help="compare three writers under a read lock")
    held = sub.add_parser("contention", help="test against a held reader", allow_abbrev=False)
    pair = sub.add_parser("overlap", help="test two simultaneous deliveries", allow_abbrev=False)
    combined = sub.add_parser("check", help="test a trusted writer against a policy", allow_abbrev=False)
    policy = combined.add_mutually_exclusive_group(required=True)
    policy.add_argument("--all", action="store_true", help="run sequential, reader and overlap checks")
    policy.add_argument("--writer-lock", action="store_true",
                        help="only test existing keys with and without a competing writer reservation")
    for command in (held, pair, combined):
        command.add_argument("script", type=Path, help="trusted .py file defining write(db, key, payload)")
    for command in (held, pair, combined, show):
        command.add_argument("--json", action="store_true", help="print the report as JSON")
        command.add_argument("--deadline-ms", type=deadline_arg,
                             help="500 to 60000 ms per lock test call, pair or sequential group (default 3000)")
    start = sub.add_parser("init", help="create a new folder for your own writer")
    start.add_argument("folder", type=Path, help="new folder in a trusted location")
    args = parser.parse_args(argv)
    if args.action == "demo":
        if args.writer_lock:
            return writer_lock.run_cli(None, args.json, args.deadline_ms or DEFAULT_MS)
        if args.overlap:
            return overlap.run_cli(None, args.json, args.deadline_ms or DEFAULT_MS)
        if args.contention:
            return run_cli(None, args.json, args.deadline_ms or DEFAULT_MS)
        if args.deadline_ms is not None:
            parser.error("--deadline-ms requires --writer-lock, --contention or --overlap for the demo.")
        return demo(args.json)
    if args.action == "check" and args.writer_lock:
        return writer_lock.run_cli(args.script, args.json, args.deadline_ms or DEFAULT_MS)
    if args.action in ("overlap", "check"):
        return overlap.run_cli(args.script, args.json, args.deadline_ms or DEFAULT_MS,
                               all_checks=args.action == "check")
    if args.action == "contention":
        return run_cli(args.script, args.json, args.deadline_ms or DEFAULT_MS)
    try:
        members = kit_files()
        args.folder.mkdir(mode=0o700)
        for name, body in members.items():
            with (args.folder / name).open("xb") as f:
                f.write(body)
    except FileExistsError:
        parser.error("Choose an unused folder. Existing files were left alone.")
    except (OSError, ValueError):
        parser.error("Could not finish the writer kit. Check the parent folder and try a new name.")
    print("In the new folder, run python3 try_writer.py --demo to see the two examples.")
    print("Replace write() in try_writer.py, then run python3 try_writer.py to test your code.")
    print("Run python3 try_writer.py --all for retries, a held reader and overlapping writers.")
    print("Run python3 try_writer.py --writer-lock separately to check existing keys under a reserved writer.")
    return 0
