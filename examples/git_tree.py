"""Read filename evidence from a pinned Git tree without checking out files."""

from fnmatch import fnmatchcase
from itertools import islice
import os
import re
import subprocess

from butdidit.wire import validate_scope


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


def scan(directory, env, revision, scope, query, limit=None):
    """Report the actual Git arguments and observed subtotal, even on an incomplete read."""
    hits = []
    seen = 0

    def result(error):
        event = dict(
            op="scan", scope=scope, revision=revision, query=query, matches=len(hits),
            error=error, complete=error is None,
        )
        return event, seen, hits

    # A path filter on ls-tree exits 0 even when the requested folder is absent.
    # Resolve the folder as an object and enumerate that exact subtree instead.
    validate_scope(scope, extended=True)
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
                    if mode not in (b"100644", b"100755") or kind != b"blob":
                        # No following symlinks or silently skipping submodules.
                        return result("unsupported_entry")
                    name = path.decode("utf-8")
                    seen += 1
                    if fnmatchcase(name.rsplit("/", 1)[-1], query):
                        hits.append(name if scope == "." else f"{scope}/{name}")
            rc = process.wait(timeout=45)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            process.kill()
            return result("listing_failed")
    if limit is not None and seen >= limit:
        return result("reader_limit")
    return result("listing_failed" if rc else None)
