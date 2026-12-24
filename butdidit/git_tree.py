"""Read filename evidence from a pinned Git tree without checking out files."""

from fnmatch import fnmatchcase
from itertools import islice
import os
from pathlib import Path
import re
import subprocess
import sys

from .search import SearchResult
from .wire import validate_scope

TREE = re.compile("[0-9a-f]{40}|[0-9a-f]{64}")
UNSUPPORTED = {(b"120000", b"blob"): "symlinks", (b"160000", b"commit"): "submodules"}


def git_environment():
    # Ignore the caller's GIT_DIR, index, replacement objects and credentials.
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_NO_REPLACE_OBJECTS="1",
        GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", LC_ALL="C",
    )
    return env


def pin_head(directory, env):
    result = subprocess.run(
        ["git", "rev-parse", "--show-prefix", "--verify", "HEAD^{tree}"],
        cwd=directory, env=env, capture_output=True, timeout=15,
    )
    # A non-empty prefix means Git silently walked up to a parent repository.
    match = re.fullmatch(rb"\n([0-9a-f]{40}|[0-9a-f]{64})\n", result.stdout)
    if result.returncode or not match:
        raise ValueError("Expected a Git repository root with a readable HEAD tree")
    return match[1].decode("ascii")


def _entries(stream):
    # With -z even tabs and newlines in filenames are unambiguous.
    tail = b""
    while chunk := stream.read1(65536):
        *entries, tail = (tail + chunk).split(b"\0")
        yield from entries
    if tail:
        raise ValueError("Truncated Git entry")


def scan(directory, env, revision, scope, query, limit=None, skipped=None):
    """Report the actual Git arguments and observed subtotal, even on an incomplete read.

    Symlinks and submodules count toward limit but are never followed or matched. Pass a
    dict as skipped to receive their counts by kind. Any skip leaves the scan incomplete.
    """
    hits = []
    read = seen = 0  # Every listed entry, then only the regular files among them.
    skipped = {} if skipped is None else skipped

    def result(error):
        event = dict(
            op="scan", scope=scope, revision=revision, query=query, matches=len(hits),
            error=error, complete=error is None,
        )
        return event, seen, hits

    # A path filter on ls-tree exits 0 even when the requested folder is absent.
    # Resolve the folder as an object and enumerate that exact subtree instead.
    validate_scope(scope, extended=True)
    # A bool or float would otherwise pass for a real cutoff or a failed listing.
    if limit is not None and not (type(limit) is int and 1 <= limit <= sys.maxsize):
        raise ValueError(f"limit must be None or an integer from 1 through {sys.maxsize}")
    target = revision if scope == "." else f"{revision}:{scope}"
    probe = subprocess.run(
        ["git", "cat-file", "-t", target], cwd=directory, env=env, capture_output=True, timeout=15,
    )
    if probe.returncode or probe.stdout != b"tree\n":
        return result("scope_unavailable")

    command = ["git", "ls-tree", "-rz", "--full-tree", target]
    with subprocess.Popen(command, cwd=directory, env=env, stdout=subprocess.PIPE) as process:
        try:
            with process.stdout as output:
                for row in islice(_entries(output), limit):
                    metadata, path = row.split(b"\t", 1)
                    mode, kind, _oid = metadata.split()
                    read += 1
                    if mode not in (b"100644", b"100755") or kind != b"blob":
                        # Later files can still hold a match, so count the skip and go on.
                        label = UNSUPPORTED.get((mode, kind), "other")
                        skipped[label] = skipped.get(label, 0) + 1
                        continue
                    name = path.decode("utf-8")
                    seen += 1
                    if fnmatchcase(name.rsplit("/", 1)[-1], query):
                        hits.append(name if scope == "." else f"{scope}/{name}")
            rc = process.wait(timeout=45)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            process.kill()
            return result("listing_failed")
    if limit is not None and read >= limit:
        return result("reader_limit")
    if rc:
        return result("listing_failed")
    return result("unsupported_entry" if read > seen else None)


def observed(event):
    """Type the reader's own report for the collector."""
    return SearchResult(**{k: v for k, v in event.items() if k != "op"})


def git_head(repo: str | Path) -> str:
    """Return the full tree ID at HEAD. repo must be the root of a trusted local repository."""
    return pin_head(repo, git_environment())


def search_git(
    repo: str | Path, scope: str, revision: str, query: str, *, limit: int | None = None,
) -> SearchResult:
    """Search filenames committed in one Git tree. Never read or change the working copy."""
    if not isinstance(revision, str) or not TREE.fullmatch(revision):
        raise ValueError("Pass the full Git tree ID from git_head(), not a branch or short ID")
    return observed(scan(repo, git_environment(), revision, scope, query, limit)[0])
