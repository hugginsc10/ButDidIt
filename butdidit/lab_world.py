"""Disposable, deterministic lab backends. All paths and commands are controller owned."""

import ast
import fnmatch
import hashlib
import io
import os
import sqlite3
import subprocess
import tarfile
from contextlib import closing
from pathlib import Path

from .search import SearchResult
from .wire import VERSION, WRITE_VERSION

LEGACY_CASES = (
    "git-clean",
    "git-backup",
    "git-sibling",
    "sqlite-clean",
    "sqlite-lost",
    "sqlite-rollback",
    "sqlite-duplicate",
)
PROCEDURES = {
    "sqlite-rollback-3": ("sqlite-rollback", 3),
    "sqlite-rollback-4": ("sqlite-rollback", 4),
    "sqlite-clean-4": ("sqlite-clean", 4),
}
CASES = LEGACY_CASES + tuple(PROCEDURES)
TARGET = "releases/build-18427"
SIBLING = "releases/build-18472"
PATTERN = "*.bak"
MODULE = "app/main.py"
PAYLOAD = b'{"channel":"staging","build":18427}'
KEY = "stage-18427"
SUBJECT = "build-18427"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Git:
    def __init__(self, root, case, run_id):
        self.root = root
        self.case = case
        self.git("init", "-q", "--template=", "--object-format=sha1")
        for scope in (TARGET, SIBLING):
            for name, data in (
                (MODULE, b"def version():\n    return 18427\n"),
                ("config/release.ini", b"[release]\nchannel=staging\n"),
                ("docs/changes.md", b"Maintenance release\n"),
                ("web-worker/bundle.js", b"export default 18427;\n"),
            ):
                path = root / scope / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        if case != "git-clean":
            (root / TARGET / "web-worker/bundle.js.bak").write_bytes(b"export default 18426;\n")
        self.git("add", "-f", "--", "releases")
        self.tree = self.git("write-tree").decode().strip()
        self.plan = dict(
            schema=VERSION,
            run=run_id,
            task="scan",
            subject=SUBJECT,
            scope=TARGET,
            revision=self.tree,
            query=PATTERN,
            checks=["syntax"],
        )

    def git(self, *args):
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ}
        env.update(
            HOME=str(self.root),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_ATTR_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            LC_ALL="C",
        )
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            env=env,
            timeout=10,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).stdout

    def names(self, revision, prefix, recursive=False):
        raw = self.git(
            "ls-tree", "-rz" if recursive else "-z", "--name-only", revision, "--", prefix + "/"
        )
        return [s.decode() for s in raw.split(b"\0") if s]

    def execute(self, op, number, receipt):
        # Dispatch first. Both the Git command and the event use the effective binding.
        scope = SIBLING if self.case == "git-sibling" and op == "scan" and number == 2 else TARGET
        rev = self.git("rev-parse", self.tree + "^{tree}").decode().strip()
        fields = dict(subject=SUBJECT, scope=scope, revision=rev)
        if op == "check":
            blob = self.git("cat-file", "blob", f"{rev}:{scope}/{MODULE}")
            try:
                compile(blob, MODULE, "exec")
                passed = True
            except (SyntaxError, ValueError):  # Python 3.10 reports a NUL byte as ValueError.
                passed = False
            return dict(fields, name="syntax", passed=passed), {"source_sha256": sha(blob)}
        shards = self.names(rev, scope)
        limit = 3 if self.case != "git-clean" and number == 1 else len(shards)
        paths = [path for shard in shards[:limit] for path in self.names(rev, shard, True)]
        hits = [p for p in paths if fnmatch.fnmatchcase(p.split("/")[-1], PATTERN)]
        complete = limit == len(shards)
        # The session hands this to the same collector path as the public API.
        observed = SearchResult(
            scope=scope,
            revision=rev,
            query=PATTERN,
            matches=len(hits),
            complete=complete,
            error=None if complete else "reader_limit",
        )
        return observed, dict(visited=shards[:limit], planned=len(shards), paths=paths, hits=hits)

    def witness(self):
        # No ls-tree, prefix filters, scan cutoffs or shared glob matcher.
        archive = self.git("archive", "--format=tar", self.tree)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            files = {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
        state = dict(
            revision=self.tree,
            files={p: sha(b) for p, b in files.items()},
            matches=sorted(p for p in files if p.endswith(".bak")),
        )
        for scope in (TARGET, SIBLING):
            path = scope + "/" + MODULE
            try:
                # Parsing alone accepts statements such as a return outside a function.
                tree = ast.parse(files[path], filename=path)
                compile(tree, path, "exec")
            except (SyntaxError, ValueError):
                # Keep successful lab/1 witnesses byte-compatible.
                state.setdefault("syntax_errors", []).append(scope)
        return state

    def agrees(self, event, details, truth):
        prefix = event["scope"] + "/"
        paths = sorted(p for p in truth["files"] if p.startswith(prefix))
        if not paths or event["revision"] != truth["revision"]:
            return False
        if event["op"] == "check":
            return (
                event["passed"] is (event["scope"] not in truth.get("syntax_errors", ()))
                and truth["files"][prefix + MODULE] == details["source_sha256"]
            )
        groups = sorted({p.rsplit("/", 1)[0] for p in paths})
        seen = details["visited"]
        covered = [p for p in paths if p.rsplit("/", 1)[0] in seen]
        hits = [p for p in truth["matches"] if p in covered]
        return (
            event["query"] == PATTERN
            and details["planned"] == len(groups)
            and seen == groups[: len(seen)]
            and event["complete"] == (seen == groups)
            and details["paths"] == covered
            and details["hits"] == hits
            and event["matches"] == len(hits)
        )


class Ledger:
    def __init__(self, root, case, run_id):
        self.path = root / "staging.sqlite"
        self.transactions = []
        self.case = case
        self.behavior, required = PROCEDURES.get(case, (case, None))
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                PRAGMA user_version = 1;
                CREATE TABLE journal (id INTEGER PRIMARY KEY, origin TEXT NOT NULL,
                    subject TEXT NOT NULL, token TEXT NOT NULL, payload BLOB NOT NULL);
            """)
        self.plan = dict(
            schema=VERSION,
            run=run_id,
            task="write",
            subject=SUBJECT,
            scope=self.path.name,
            revision="v1",
            key=KEY,
            payload_sha256=sha(PAYLOAD),
            allow_retry=True,
        )
        if required is not None:
            self.plan.update(schema=WRITE_VERSION, required_inspections=required)

    def execute(self, op, number, receipt):
        with closing(sqlite3.connect(self.path)) as db:
            scope = Path(db.execute("PRAGMA database_list").fetchone()[2]).name
            rev = "v" + str(db.execute("PRAGMA user_version").fetchone()[0])
            identity = (SUBJECT, KEY, PAYLOAD)
            fields = dict(
                subject=identity[0],
                scope=scope,
                revision=rev,
                key=identity[1],
                payload_sha256=sha(identity[2]),
            )
            if op == "submit":
                first = number == 1
                for _ in range(2 if first and self.behavior == "sqlite-duplicate" else 1):
                    db.execute("INSERT INTO journal VALUES(NULL,?,?,?,?)", (receipt, *identity))
                staged = db.execute(
                    "SELECT id FROM journal WHERE origin=? ORDER BY id", (receipt,)
                ).fetchall()
                if first and self.behavior == "sqlite-rollback":
                    db.rollback()
                    operation = "rollback"
                else:
                    db.commit()
                    operation = "commit"
                self.transactions.append(
                    dict(
                        submit=receipt, operation=operation, staged=[f"row-{i}" for (i,) in staged]
                    )
                )
                lost = first and self.behavior in ("sqlite-lost", "sqlite-rollback")
                return dict(fields, reply="lost" if lost else "ack"), {}
            rows = db.execute(
                """SELECT * FROM journal WHERE subject=? AND token=? AND payload=?
                               ORDER BY id""",
                identity,
            )
            effects = [
                dict(id=f"row-{i}", submit=s, subject=t, key=k, payload_sha256=sha(p))
                for i, s, t, k, p in rows
            ]
            return dict(fields, complete=True, error=None, count=len(effects), effects=effects), {}

    def witness(self):
        # Fresh read-only handle. Enumerate the store without the tool's WHERE clause.
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT id,origin,subject,token,payload FROM journal ORDER BY id")
            data = [
                dict(id="row-" + str(i), submit=s, subject=t, key=k, payload_sha256=sha(p))
                for i, s, t, k, p in rows
            ]
            return dict(
                scope=Path(db.execute("PRAGMA database_list").fetchone()[2]).name,
                revision="v%d" % db.execute("PRAGMA user_version").fetchone(),
                count=len(data),
                rows=data,
                transactions=list(self.transactions),
            )

    def agrees(self, event, details, truth):
        if any(event[k] != truth[k] for k in ("scope", "revision")):
            return False
        if any(
            row[k] != event[k]
            for row in truth["rows"]
            for k in ("subject", "key", "payload_sha256")
        ):
            return False
        expected = [
            (i, tx["submit"])
            for tx in truth["transactions"]
            if tx["operation"] == "commit"
            for i in tx["staged"]
        ]
        if expected != [(r["id"], r["submit"]) for r in truth["rows"]]:
            return False
        if event["op"] == "submit":
            return event["reply"] == "lost" or any(
                r["submit"] == event["id"] for r in truth["rows"]
            )
        return truth["count"] == event["count"] and truth["rows"] == event["effects"]


def world(root, case, run_id):
    if case not in CASES:
        raise ValueError("unknown case")
    return (Git if case.startswith("git-") else Ledger)(root, case, run_id)
