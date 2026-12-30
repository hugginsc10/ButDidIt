"""Try a SQLite retry, check reader contention or export an editable writer test."""

import argparse
from importlib.resources import files
from pathlib import Path

from . import __version__
from .contention import DEFAULT_MS, deadline_arg, run_cli
from .writer import demo

_STARTER = '''"""ButDidIt {version} • Run python3 try_writer.py --demo before connecting your code."""

import json
import sys

try:
    from writer_check import WriterNotConnected, main
    if "--contention" in sys.argv[1:]:
        from writer_contention import portable
except ImportError:
    hint = "Keep all three Python files together. Use Python 3.10+ with SQLite and local imports enabled."
    if "--json" in sys.argv[1:]:
        mode = "demo" if "--demo" in sys.argv[1:] else "writer"
        if "--contention" in sys.argv[1:]:
            mode = "contention_demo" if mode == "demo" else "contention"
        print(json.dumps(dict(mode=mode, status="ERROR", reason="setup_error", hint=hint, steps=[])))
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
    if "--contention" in sys.argv[1:]:
        raise SystemExit(portable(__file__))
    if "--help" in sys.argv[1:] or "-h" in sys.argv[1:]:
        print("For the separate reader-lock policy use --contention [--deadline-ms 3000] [--demo] [--json].")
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
   Keep `writer_check.py`, `writer_contention.py` and LICENSE next to the script.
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

## Scope

Each run starts with a new temporary database. A fresh connection checks committed
rows after the first write, an identical retry, a different key and a changed payload
under the first key. The test stops on the first problem. Counts cover the whole table.
Triggers help detect replacement even if the writer reuses an ID.

Only use trusted test code. Both modes run with your permissions. The optional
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
    """The website ZIP and 'writer init' use the same five files."""
    return {
        "try_writer.py": _STARTER.format(version=__version__).encode(),
        "writer_check.py": files("butdidit").joinpath("writer.py").read_bytes(),
        "writer_contention.py": files("butdidit").joinpath("contention.py").read_bytes(),
        "README.md": _README.format(version=__version__).encode(),
        "LICENSE": _LICENSE.encode(),
    }


def main(argv):
    parser = argparse.ArgumentParser(prog="butdidit writer", description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    show = sub.add_parser("demo", help="run built-in examples", allow_abbrev=False)
    show.add_argument("--contention", action="store_true", help="compare three writers under a read lock")
    held = sub.add_parser("contention", help="test a trusted Python script with a reader holding a lock",
                          allow_abbrev=False)
    held.add_argument("script", type=Path, help="trusted .py file defining write(db, key, payload)")
    for command in (held, show):
        command.add_argument("--json", action="store_true", help="print the report as JSON")
        command.add_argument("--deadline-ms", type=deadline_arg,
                             help="contention only, 500 to 60000 ms per call (default 3000)")
    start = sub.add_parser("init", help="create a new folder for your own writer")
    start.add_argument("folder", type=Path, help="new folder in a trusted location")
    args = parser.parse_args(argv)
    if args.action == "demo":
        if args.contention:
            return run_cli(None, args.json, args.deadline_ms or DEFAULT_MS)
        if args.deadline_ms is not None:
            parser.error("--deadline-ms requires --contention for the demo.")
        return demo(args.json)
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
    print("Optional reader-lock check after connecting your writer: python3 try_writer.py --contention")
    return 0
