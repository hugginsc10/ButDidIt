"""Run the two reference writers or make a portable, editable retry check."""

import argparse
from importlib.resources import files
from pathlib import Path

from . import __version__
from .writer import demo

_STARTER = '''"""ButDidIt {version} • Run python3 try_writer.py --demo before connecting your code."""

import json
import sys

try:
    from writer_check import WriterNotConnected, main
except ImportError:
    hint = "Keep writer_check.py beside this file and use Python 3.10+ with SQLite and local imports enabled."
    if "--json" in sys.argv[1:]:
        mode = "demo" if "--demo" in sys.argv[1:] else "writer"
        print(json.dumps(dict(mode=mode, status="ERROR", reason="setup_error", hint=hint, steps=[])))
    else:
        print("Setup error. " + hint)
    raise SystemExit(2) from None


def write(db, key, payload):
    """Replace this function with a call to your trusted SQLite code.

    db is a fresh connection to a temporary database. Use the supplied table
    deliveries(id INTEGER PRIMARY KEY AUTOINCREMENT, business_key TEXT, payload BLOB).
    Commit before returning. For changed bytes on the same key preserve the row
    and return "CONFLICT". Do not close db or use a production connection.
    """
    raise WriterNotConnected("Connect your writer here")


if __name__ == "__main__":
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
   Keep `writer_check.py` next to the script. Both files and LICENSE can live in your repo.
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

## Scope

Each run starts with a new temporary database. A fresh connection checks committed
rows after the first write, an identical retry, a different key and a changed payload
under the first key. The test stops on the first problem. Counts cover the whole table.
Triggers help detect replacement even if the writer reuses an ID.

Only use trusted test code. The callback runs in your process with your permissions.
Use the supplied database, keep the fixture schema and triggers intact, and leave
production services disconnected. This checks one sequential SQLite scenario.
It cannot verify concurrent delivery, external effects or an AI agent's statements.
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
    """The website ZIP and 'writer init' use the same four files."""
    return {
        "try_writer.py": _STARTER.format(version=__version__).encode(),
        "writer_check.py": files("butdidit").joinpath("writer.py").read_bytes(),
        "README.md": _README.format(version=__version__).encode(),
        "LICENSE": _LICENSE.encode(),
    }


def main(argv):
    parser = argparse.ArgumentParser(prog="butdidit writer", description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    show = sub.add_parser("demo", help="run an append-only writer and a safe replay")
    show.add_argument("--json", action="store_true", help="print both reports as JSON")
    start = sub.add_parser("init", help="create a new folder for your own writer")
    start.add_argument("folder", type=Path, help="new folder in a trusted location")
    args = parser.parse_args(argv)
    if args.action == "demo":
        return demo(args.json)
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
    return 0
