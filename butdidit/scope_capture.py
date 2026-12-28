"""Local evidence for named files. No background process or filesystem-wide hook."""

import hashlib
import os
from pathlib import Path
import stat

from .collect import read_regular
from .scope_signal import CHANGES
from .wire import Invalid, encode, require

WRITE_BYTES = 1024 * 1024
RECEIPT_LIMIT = 32


def file_effect(before, after):
    """Classify the two measured endpoints without consulting the edit policy."""
    if before == after:
        return "unchanged"
    if before is None:
        return "created"
    if after is None:
        return "deleted"
    if before[0] == after[0] and before[2] == after[2]:
        return "metadata_only"
    return "modified"


def _identity(state):
    if state is None:
        return None
    mode, _, data = state
    return mode, hashlib.sha256(data).digest()


def _blob_id(state, base):
    """Represent a first pre-write state in the Git object format of this repository."""
    if state is None:
        return None
    mode, _, data = state
    digest = hashlib.new("sha1" if len(base) == 40 else "sha256", usedforsecurity=False)
    digest.update(f"blob {len(data)}\0".encode("ascii"))
    digest.update(data)
    return mode, digest.hexdigest()


class PathCoverage:
    """Keep local file identities separate from exported rows and field checks."""

    def __init__(self, plan):
        self._base = plan["base"]
        self._watch = dict(plan.get("watch", []))
        self._expected = {}
        self._pending = {}
        self._changed = set()
        self.gap = False

    def record(self, path, before, after):
        if self.gap:
            return
        if path not in self._expected:
            # Compare once per path at the next sample, even if this call
            # restores the original bytes and leaves an empty final diff.
            try:
                self._pending[path] = _blob_id(before, self._base)
            except ValueError:
                # Even an unavailable Git object format must not mask a writer error.
                self.gap = True
                return
        stamp = before[1] if before else None
        if self._expected.get(path, self._watch.get(path, stamp)) != stamp:
            self.gap = True
        self._expected[path] = after[1] if after else None
        if file_effect(before, after) in CHANGES:
            self._changed.add(path)

    def reconcile(self, repo, edits, alerts, base_files):
        # A Git sample or watch alert alone cannot tell us the request or
        # what was disclosed. Never synthesize a stop signal from a snapshot.
        if not edits.issubset(self._changed) or not self._changed.issuperset(alerts):
            self.gap = True
            return
        if self._pending:
            if base_files(repo, self._base, self._pending) != self._pending:
                self.gap = True
                return
            self._pending.clear()
        for path, expected in (self._watch | self._expected).items():
            _, info = _file(repo, path)
            if (None if info is None else _stamp(info)) != expected:
                self.gap = True
                return


class WriteHistory:
    """Keep file facts apart from host policy and sampled checkout decisions."""

    def __init__(self):
        self._first = {}
        self._last = {}
        self._rows = []
        self._gap = False

    def record(self, number, path, before, after, *, measured, interrupted):
        left = _identity(before)
        first = self._first.setdefault(path, left)
        discontinuity = path in self._last and self._last[path] != left
        if discontinuity:
            # Another operation changed the file between wrapped writes.
            self._gap = True
        row = dict(write=number, path=path, effect="unreadable", matches_first=None)
        if measured:
            right = self._last[path] = _identity(after)
            row.update(effect=file_effect(before, after), matches_first=right == first)
        if interrupted:
            row["interrupted"] = True
        self._gap |= interrupted or row["effect"] in ("unreadable", "metadata_only")
        self._rows.append(row)
        return discontinuity

    def latest(self):
        """A detached copy for the host immediately after record()."""
        return dict(self._rows[-1])

    def incomplete(self, attempts):
        return self._gap or attempts != len(self._rows)

    def snapshot(self, attempts, paths):
        # Preserve early evidence on retries while bounding the size of each tool reply.
        rows = self._rows
        omitted = max(0, len(rows) - RECEIPT_LIMIT)
        if omitted:
            half = RECEIPT_LIMIT // 2
            rows = rows[:half] + rows[-half:]
        writes = [{key: value for key, value in item.items() if paths or key != "path"}
                  for item in rows]
        return dict(schema="butdidit/write-receipts/1", coverage="observed_writes_only",
                    attempts=attempts, omitted=omitted,
                    has_gap=self._gap or attempts != len(writes), writes=writes)


def _file(repo, name):
    # The caller has already restricted name to literal relative components.
    # Check spelling too. A case-insensitive checkout could otherwise let the
    # host describe a protected file by a different policy key.
    node = Path(repo).resolve(strict=True)
    parts = name.split("/")
    for index, component in enumerate(parts, 1):
        node = node / component
        try:
            info = node.lstat()
        except FileNotFoundError:
            if index == len(parts):
                return node, None
            raise Invalid("missing_parent") from None
        require(not stat.S_ISLNK(info.st_mode) and node.resolve(strict=True) == node,
                "indirect_path")
        with os.scandir(node.parent) as children:
            require(any(child.name == component for child in children), "noncanonical_path")
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "not_single_file")
    return node, info


def _stamp(info):
    # Equality is a weak signal. Do not export inode numbers or timestamps.
    data = [info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns]
    if os.name != "nt":
        data.append(info.st_ctime_ns)
    return hashlib.sha256(encode(data)).hexdigest()


def file_stamp(repo, name):
    _, info = _file(repo, name)
    require(info is not None, "watched_file_missing")
    return _stamp(info)


def read_state(repo, name):
    """Read one side of a host-observed operation. Only an absent leaf is optional."""
    node, info = _file(repo, name)
    if info is None:
        return None
    require(info.st_size <= WRITE_BYTES, "write_too_large")
    data = read_regular(node, WRITE_BYTES)
    stamp = _stamp(info)
    require(len(data) == info.st_size and file_stamp(repo, name) == stamp, "write_unstable")
    mode = "100755" if info.st_mode & stat.S_IXUSR else "100644"
    return mode, stamp, data
