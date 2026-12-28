"""The only file mutation path for WriteGate. Requires an exclusive, trusted checkout."""

import os
import stat
import subprocess
from pathlib import Path

from .collect import read_regular
from .git_tree import git_environment
from .scope import INDEX_BYTES, PLAN_BYTES, _git, _matches, _write_guard_reason
from .scope_capture import WRITE_BYTES, _blob_id, _stamp, read_state
from .scope_guard import Preflight, ScopeGuard
from .wire import require

WINDOWS = os.name == "nt"


def _base(repo, revision):
    # A streaming tool may discover hundreds of paths. Pin literal names and Git
    # identities once, independent of the bytes supplied by the tool.
    tree = _git(repo, "ls-tree", "-rz", "--full-tree", revision, limit=INDEX_BYTES)
    files = {}
    for row in tree.split(b"\0"):
        if row:
            header, name = row.split(b"\t", 1)
            mode, kind, oid = header.decode("ascii").split()
            files[name] = mode, oid
    return files


def _visible(repo, path):
    result = subprocess.run(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
         "check-ignore", "--no-index", "-q", "--", path],
        cwd=repo, env=git_environment(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=15,
    )
    require(result.returncode == 1, "creation_not_visible")


def _target(repo, path):
    # These names can change how subsequent Git samples see other targets.
    # Windows can infer executable mode from a filename while fstat
    # reports an ordinary file. Refuse before a create can leave it behind.
    require(not WINDOWS or not path.lower().endswith((".bat", ".cmd", ".com", ".exe")),
            "unsupported_windows_mode")
    node = repo
    for name in path.split("/"):
        stem = name.split(".", 1)[0].upper()
        require(stem not in ("CON", "PRN", "AUX", "NUL")
                and not (stem.startswith(("COM", "LPT")) and len(stem) == 4 and stem[-1].isdigit()),
                "reserved_name")
        require(name.lower() not in (".gitignore", ".gitattributes", ".gitmodules"),
                "git_control_file")
        if node != repo:
            require(not os.path.lexists(node / ".git"), "nested_checkout")
        node /= name
    return node


def _write(target, before, data):
    """No speculative truncation, staging files or writes through a supplied callback."""
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    if before is None:
        flags |= os.O_CREAT | os.O_EXCL
    else:
        flags |= getattr(os, "O_NONBLOCK", 0)
    fd = os.open(target, flags, 0o600)
    with os.fdopen(fd, "r+b") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "not_single_file")
        if before is not None:
            require(_stamp(info) == before[1] and stream.read(WRITE_BYTES + 1) == before[2],
                    "target_changed")
            stream.seek(0)
        require(stream.write(data) == len(data), "short_write")
        stream.truncate()


class Writer:
    def __init__(self, session):
        self.session = session
        self.repo = Path(session._repo).resolve(strict=True)
        rules = session._rules
        self.revision = rules["base"]
        self.expected = _base(self.repo, self.revision)
        self.protected = [name.lower() for name in rules["protect"]]
        self.guarded = {name for name, _ in rules["keep_json"]}
        self.aliases = {name.lower() for name in self.guarded}
        # This first pass decides paths and operation types only. Field
        # decisions must wait until the claimed preimage matches the file.
        self.guard = ScopeGuard(allow=rules["allow"], protect=rules["protect"],
                                review_only=rules["review_only"])

    def _pinned(self):
        require(read_regular(self.session._plan, PLAN_BYTES) == self.session._original,
                "plan_changed")

    def inspect(self, edit, seen):
        # Check the policy even for a proposed no-op. A protected target never
        # needs to be opened to decide that the host won't write it.
        result = self.guard.inspect((edit,))
        if result.decision != "ALLOW":
            return result, None
        name = edit.path
        key = name.lower()
        if _matches(key, self.protected) or (key in self.aliases and name not in self.guarded):
            return Preflight("BLOCK", "protected_alias"), None
        require(key not in seen, "duplicate_target")
        seen.add(key)
        require(len(edit.after) <= WRITE_BYTES and
                (edit.before is None or len(edit.before) <= WRITE_BYTES), "write_too_large")
        _target(self.repo, name)
        before = read_state(self.repo, name)
        require(_blob_id(before, self.revision) == self.expected.get(name.encode()),
                "unexpected_preimage")
        require(edit.before == (None if before is None else before[2]), "stale_edit")
        if before is None:
            _visible(self.repo, name)
        else:
            mode = (self.repo / name).lstat().st_mode
            require(not mode & (stat.S_ISUID | stat.S_ISGID), "special_mode")
        reason = _write_guard_reason(name, edit.before, edit.after, self.session._kept)
        if reason:
            return Preflight("BLOCK", reason), None
        return result, before

    def apply(self, edit, before):
        self._pinned()
        target = _target(self.repo, edit.path)
        require(read_state(self.repo, edit.path) == before, "target_changed")
        if edit.before == edit.after:
            return False
        with self.session.observe_write(edit.path):
            _write(target, before, edit.after)
            after = read_state(self.repo, edit.path)
            mode = "100644" if before is None else before[0]
            require(after is not None and after[0] == mode and after[2] == edit.after,
                    "write_mismatch")
        require(not self.session._dispatch_gap(), "observation_gap")
        self.expected[edit.path.encode()] = _blob_id(after, self.revision)
        return True
