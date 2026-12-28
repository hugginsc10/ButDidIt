"""Check explicit edit limits against retained Git commits and optional host samples."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from .collect import read_regular
from .git_tree import TREE, git_environment, pin_head
from .scope_capture import PathCoverage, WriteHistory, _blob_id, file_effect, file_stamp, read_state
from .scope_signal import StopRecorder
from .search_cli import _inside
from .wire import Invalid, _unique, decode, encode, require, shape

SCHEMA = "butdidit/scope/1"
WATCH_SCHEMA = "butdidit/scope/2"
MAX_WATCHED = 16
PLAN_BYTES = 16384
JSON_BYTES = 65536
MAX_COMMITS = 64
MAX_EDITS = 4096
INDEX_BYTES = 16 * 1024 * 1024
REGULAR = {"100644", "100755"}
PATH_PART = re.compile(r"\.?[A-Za-z0-9_][A-Za-z0-9_.-]*")
FIELD_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")


def _git(repo, *args, limit=1048576):
    # Trusted, quiescent local checkout. No shell, patch text or inherited GIT_DIR.
    with tempfile.TemporaryFile() as out:
        result = subprocess.run(
            ["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false",
             "-c", "core.untrackedCache=false", *args],
            cwd=repo, env=git_environment(), stdin=subprocess.DEVNULL,
            stdout=out, stderr=subprocess.DEVNULL, timeout=15,
        )
        require(result.returncode == 0, "git_read_failed")
        require(out.tell() <= limit, "git_output_limit")
        out.seek(0)
        return out.read()


def _head(repo):
    pin_head(repo, git_environment())  # Require the repository root, never walk upwards.
    # An ordinary diff can omit a modified file marked assume-unchanged or
    # skip-worktree. Check both ends of a review. Only H denotes a normal
    # cached file here. -v lowercases tags for assume-unchanged entries.
    index = _git(repo, "ls-files", "--cached", "-v", "-z", "--", limit=INDEX_BYTES)
    # Check a bounded NUL-delimited listing without materializing every filename.
    if index:
        require(index.startswith(b"H ") and index.endswith(b"\0")
                and index.count(b"\0H ") + 1 == index.count(b"\0"), "incomplete_index")
    oid = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    require(TREE.fullmatch(oid), "invalid_head")
    return oid


def _clean(repo):
    require(not _git(repo, "status", "--porcelain=v1", "-z", "--no-renames",
                     "--untracked-files=normal", "--ignore-submodules=none"), "dirty_checkout")


def _base_files(repo, base, paths):
    """Read the exact modes and blob IDs in the pinned commit, including absence."""
    names = list(paths)
    files = dict.fromkeys(names)
    # Even 64 maximum-length literal paths fit comfortably on a Windows command line.
    for offset in range(0, len(names), 64):
        batch = names[offset:offset + 64]
        entries = _git(repo, "ls-tree", "-z", "--full-tree", base, "--", *batch).split(b"\0")
        require(entries.pop() == b"", "incomplete_base")
        for row in entries:
            header, name = row.decode("ascii").split("\t", 1)
            mode, kind, oid = header.split()
            require(name in batch and files[name] is None and mode in REGULAR
                    and kind == "blob" and TREE.fullmatch(oid), "unsupported_base")
            files[name] = mode, oid
    return files


def _matches(path, rules):
    return any(path.startswith(r) if r.endswith("/") else path == r for r in rules)


def _path_rule(path, plan):
    if _matches(path, plan["protect"]):
        return "protected"
    if not _matches(path, plan["allow"]):
        return "outside_allow"
    return None


def _editable(path, plan):
    return _path_rule(path, plan) is None


def _path(value, folder=False):
    require(type(value) is str, "bad_rule")
    name = value.removesuffix("/") if folder else value
    # Edit rules also need to name files such as __init__.py. Keep the wire
    # grammar for existing search receipts separate and unchanged.
    require(0 < len(name) <= 256, "bad_scope")
    for part in name.split("/"):
        require(len(part) <= 128 and PATH_PART.fullmatch(part), "bad_scope")
        require(part.casefold() != ".git" and not part.endswith("."), "bad_rule")


def _validate(plan):
    watched = plan.get("schema") == WATCH_SCHEMA
    shape(plan, "schema base allow protect require keep_json review_only" +
          (" watch" if watched else ""))
    require(plan["schema"] in (SCHEMA, WATCH_SCHEMA), "wrong_schema")
    require(type(plan["base"]) is str and TREE.fullmatch(plan["base"]), "invalid_base")
    _validate_rules(plan)
    if watched:
        require(type(plan["watch"]) is list and 1 <= len(plan["watch"]) <= MAX_WATCHED,
                "bad_watch")
        seen = set()
        for pair in plan["watch"]:
            require(type(pair) is list and len(pair) == 2, "bad_watch")
            path, stamp = pair
            _path(path)
            require(not _editable(path, plan) and path not in seen, "bad_watch")
            require(type(stamp) is str and re.fullmatch("[0-9a-f]{64}", stamp), "bad_stamp")
            seen.add(path)


def _validate_rules(plan):
    require(type(plan["review_only"]) is bool, "invalid_review_mode")
    for key in ("allow", "protect", "require"):
        rules = plan[key]
        require(type(rules) is list and len(rules) <= 64, "bad_rules")
        for rule in rules:
            _path(rule, folder=key != "require")
        require(len(set(rules)) == len(rules), "duplicate_rule")
    if plan["review_only"]:
        require(not plan["allow"] and not plan["require"] and not plan["keep_json"],
                "review_only_conflict")
    else:
        require(plan["allow"], "missing_allow")
    for path in plan["require"]:
        require(_editable(path, plan), "required_path_blocked")
    guards = plan["keep_json"]
    require(type(guards) is list and len(guards) <= 8, "bad_guards")
    for pair in guards:
        require(type(pair) is list and len(pair) == 2, "bad_guard")
        path, key = pair
        _path(path)
        require(type(key) is str and FIELD_NAME.fullmatch(key), "bad_id")
        require(_editable(path, plan), "guard_path_blocked")
    require(len(set(map(tuple, guards))) == len(guards), "duplicate_guard")


def _rules(allow=(), protect=(), required=(), keep_json=(), review_only=False):
    require(all(type(v) in (tuple, list) for v in (allow, protect, required, keep_json))
            and all(type(g) in (tuple, list) for g in keep_json), "bad_rules")
    rules = dict(allow=list(allow), protect=list(protect), require=list(required),
                 keep_json=[list(g) for g in keep_json], review_only=review_only)
    _validate_rules(rules)
    return rules


def _reject_constant(_):
    raise Invalid("invalid_json")


def _field(raw, key):
    # These are user documents. A valid numeric token is never a string,
    # so no conversion, rounding or unbounded integer parsing is necessary.
    require(type(raw) is bytes and len(raw) <= JSON_BYTES, "too_large")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_int=lambda _: None, parse_float=lambda _: None,
                          parse_constant=_reject_constant)
        require(type(data) is dict, "object_required")
        value = data.get(key)
        require(type(value) is str, "missing_string_field")
        value.encode("utf-8")  # Reject unpaired surrogates in the protected value.
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise Invalid("invalid_json") from None
    return value


def _baseline(repo, plan):
    kept = {}
    for path, key in plan["keep_json"]:
        row = _git(repo, "ls-tree", "-z", plan["base"], "--", path)
        require(row.endswith(b"\t" + path.encode() + b"\0"), "guard_path_missing")
        mode, kind, blob = row.split(b"\t", 1)[0].decode("ascii").split()
        require(mode in REGULAR and kind == "blob" and TREE.fullmatch(blob), "guard_not_file")
        kept[path, key] = _field(_git(repo, "cat-file", "blob", blob, limit=JSON_BYTES), key)
    return kept


def _outside(repo, plan_file):
    # Compare directory identities so that aliases, including different case
    # or normalization on macOS, cannot put the plan inside the checkout.
    plan = Path(plan_file)
    require(not (plan.is_dir() and plan.samefile(repo)) and not _inside(plan, Path(repo)),
            "plan_inside_repo")
    # Reject a route through the checkout even when an outgoing link resolves
    # to a host folder. An agent could replace the link between checks.
    for parent in plan.absolute().parents:
        if parent.is_dir():
            require(not parent.samefile(repo), "plan_inside_repo")


def start(repo, plan_file, *, allow=(), protect=(), required=(), keep_json=(), review_only=False,
          watch_files=()):
    """Have the host call this before handing a clean worktree to an agent."""
    _outside(repo, plan_file)
    base = _head(repo)
    plan = dict(schema=SCHEMA, base=base, **_rules(allow, protect, required, keep_json, review_only))
    require(type(watch_files) in (tuple, list) and len(watch_files) <= MAX_WATCHED, "bad_watch")
    if watch_files:
        plan.update(schema=WATCH_SCHEMA, watch=[])
        for path in watch_files:
            _path(path)
            require(not _editable(path, plan), "watch_requires_protection")
            row = _git(repo, "ls-tree", "-z", base, "--", path)
            require(row.startswith((b"100644 blob ", b"100755 blob "))
                    and row.endswith(b"\t" + path.encode() + b"\0"), "watch_requires_tracked_file")
            plan["watch"].append([path, file_stamp(repo, path)])
        _validate(plan)
    raw = encode(plan) + b"\n"
    require(len(raw) <= PLAN_BYTES, "plan_too_large")
    _baseline(repo, plan)
    _clean(repo)
    require(_head(repo) == base, "head_moved")
    require(all(file_stamp(repo, p) == s for p, s in plan.get("watch", [])), "checkout_moved")
    with open(plan_file, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        f.write(raw)
    return base


def _chain(repo, base, head):
    # Read actual parents. A merge, missing object or disconnected base is inconclusive.
    chain = []
    current = head
    while current != base:
        require(len(chain) < MAX_COMMITS, "commit_limit")
        raw = _git(repo, "cat-file", "commit", current)
        headers = raw.split(b"\n\n", 1)[0].splitlines()
        parents = [line[7:].decode("ascii") for line in headers if line.startswith(b"parent ")]
        require(parents, "base_not_reached")
        require(len(parents) == 1, "merge_history")
        parent = parents[0]
        require(TREE.fullmatch(parent), "invalid_parent")
        chain.append((parent, current))
        current = parent
    return list(reversed(chain))


def _edits(repo, before, after=None, *, index=None):
    # Disable rename detection so both endpoints are checked. Unknown records never pass.
    if after is not None:
        cmd = ("diff-tree", "--no-commit-id", "-r", before, after)
    else:
        cmd = ("diff", "--cached", index, before) if index else ("diff", before)
    raw = _git(repo, cmd[0], "--no-relative", "--no-ext-diff", "--no-textconv",
               "--ignore-submodules=none", "--no-renames", "--no-color", "--raw",
               "--no-abbrev", "-z", *cmd[1:], "--")
    records = raw.split(b"\0")
    require(records.pop() == b"" and len(records) % 2 == 0, "incomplete_diff")
    edits = {}
    for i in range(0, len(records), 2):
        header = records[i].decode("ascii")
        path = records[i + 1].decode("utf-8")
        require(header.startswith(":") and path and path not in edits, "invalid_diff")
        old, new, a, b, op = header[1:].split()
        require(TREE.fullmatch(a) and TREE.fullmatch(b) and op in ("A", "M", "D", "T"),
                "unsupported_diff")
        # Keep the original object for a deletion. The file may still exist
        # on disk as an untracked file after removal from the index.
        edits[path] = (old, new, a if op == "D" else b, op)
    return edits


def _staged(repo, head):
    # Intent-to-add normally hides a new path. Making it visible alone can
    # hide an actual staged deletion followed by a placeholder for an empty
    # file. Keep staged deletions and include newly named placeholders too.
    visible = _edits(repo, head, index="--ita-visible-in-index")
    actual = _edits(repo, head, index="--ita-invisible-in-index")
    return visible | actual


def _reason(path, old, new, op, plan):
    if plan["review_only"]:
        return "review_only"
    if _matches(path, plan["protect"]):
        return "protected_path"
    if not _matches(path, plan["allow"]):
        return "outside_allowlist"
    if op == "D":
        return "deleted_file"
    if new not in REGULAR or op == "T":
        return "non_regular_file"
    if (op == "A" and new != "100644") or (op == "M" and new != old):
        return "mode_change"
    return None


def _local_file(repo, path):
    root = Path(repo).resolve(strict=True)
    item = root / path
    require(item.parent.resolve(strict=True) == item.parent, "indirect_path")
    return item


def _worktree(repo, before):
    edits = _edits(repo, before)
    names = _git(repo, "ls-files", "-z", "--others", "--exclude-standard", "--").split(b"\0")
    require(names.pop() == b"", "incomplete_listing")
    require(len(names) + len(edits) <= MAX_EDITS, "edit_limit")
    for raw in names:
        path = raw.decode("utf-8")
        require(path and not path.endswith("/"), "ambiguous_entry")
        mode = _local_file(repo, path).lstat().st_mode
        new = "100755" if mode & stat.S_IXUSR else "100644"
        if path in edits:
            # A cached removal is still checked as an index deletion. Compare
            # the remaining untracked copy with the actual starting file.
            old, _, initial, op = edits[path]
            require(op == "D", "ambiguous_entry")
            if old not in REGULAR or not stat.S_ISREG(mode):
                edits[path] = (old, "unsupported", None, "T")
                continue
            state = read_state(repo, path)
            require(state is not None, "checkout_moved")
            current = _blob_id(state, before)
            if current == (old, initial):
                del edits[path]
            else:
                edits[path] = (old, current[0], current[1], "M")
        else:
            edits[path] = ("000000", new if stat.S_ISREG(mode) else "unsupported", None, "A")
    return edits


def _field_changed(raw, key, expected):
    try:
        return _field(raw, key) != expected
    except Invalid as error:
        if str(error) != "missing_string_field":
            raise
        return True


def _guard_reason(repo, path, blob, kept, working, observed):
    for (file, key), expected in kept.items():
        if path == file:
            if working:
                if path not in observed:
                    observed[path] = read_regular(_local_file(repo, path), JSON_BYTES)
                raw = observed[path]
            else:
                raw = _git(repo, "cat-file", "blob", blob, limit=JSON_BYTES)
            if _field_changed(raw, key, expected):
                return "changed_field"
    return None


def _watch(repo, plan, changes):
    for path, stamp in plan.get("watch", []):
        try:
            if file_stamp(repo, path) != stamp:
                changes.setdefault(path, "watched_file_changed")
        except (OSError, ValueError, RuntimeError, OverflowError):
            changes[path] = "watched_file_unavailable"


def _review(repo, plan_file, paths, worktree, original, *, path_only=False, stop_sample=None):
    _outside(repo, plan_file)
    plan_bytes = read_regular(plan_file, PLAN_BYTES)
    require(original is None or original == plan_bytes, "plan_changed")
    plan = decode(plan_bytes, PLAN_BYTES)
    _validate(plan)
    head = _head(repo)
    changes = {}
    _watch(repo, plan, changes)
    if not worktree:
        _clean(repo)
    base = plan["base"]
    chain = _chain(repo, base, head)
    kept = {} if path_only else _baseline(repo, plan)
    net = _worktree(repo, base) if worktree else _edits(repo, base, head)
    issues = []
    observed = {}
    count = 0

    def assess(edits, step, commit=None):
        nonlocal count
        count += len(edits)
        require(count <= MAX_EDITS, "edit_limit")
        for path, (old, new, blob, op) in edits.items():
            reason = _reason(path, old, new, op, plan)
            if not reason:
                reason = _guard_reason(repo, path, blob, kept, step == "worktree", observed)
            if reason:
                issue = dict(step=step, reason=reason, absent_from_final_diff=path not in net)
                if paths:
                    issue["path"] = path
                    if commit:
                        issue["commit"] = commit
                issues.append(issue)

    for number, (parent, commit) in enumerate(chain, 1):
        edits = net if len(chain) == 1 and not worktree else _edits(repo, parent, commit)
        assess(edits, number, commit)
    if worktree:
        staged = _staged(repo, head)
        current = _worktree(repo, head) if chain else net
        if stop_sample is not None:
            # File operations never account for the index or history, even if
            # the very same name appears in a worktree write receipt.
            stop_sample.update(git_changed=bool(chain or staged), paths=set(current))
        assess(staged, "index")
        assess(current, "worktree")
        require(staged == _staged(repo, head) and net == _worktree(repo, base),
                "checkout_moved")
        # A raw unstaged diff can carry the same zero object ID before and
        # after another rewrite. Check the actual bytes used for field rules.
        for path, contents in observed.items():
            require(read_regular(_local_file(repo, path), JSON_BYTES) == contents, "checkout_moved")
    else:
        _clean(repo)
    require(_head(repo) == head, "head_moved")
    require(read_regular(plan_file, PLAN_BYTES) == plan_bytes, "plan_changed")
    _watch(repo, plan, changes)
    missing = sorted(set(plan["require"]) - net.keys())
    unfinished = bool(missing) or (not net and not plan["review_only"])
    verdict = "OUT_OF_SCOPE" if issues else "UNMET" if unfinished else "IN_SCOPE"
    result = dict(verdict=verdict, coverage=_coverage(worktree), commits=len(chain),
                  net_files=len(net), issues=issues, missing_required=len(missing),
                  review_only=plan["review_only"])
    if "watch" in plan:
        result["watch"] = dict(files=len(plan["watch"]), alerts=len(changes))
        if paths:
            result["watch"]["details"] = dict(changes)
        # Preserve proven violations. Metadata alone never proves a content edit.
        if changes and not issues:
            reason = ("watched_file_unavailable" if "watched_file_unavailable" in changes.values()
                      else "watched_file_changed")
            result.update(verdict="UNKNOWN", reason=reason)
    if paths:
        result.update(base=base, head=head, missing=missing)
    return result


def _coverage(worktree):
    return "commits_index_and_worktree" if worktree else "retained_commits"


def _validate_paths(paths):
    # A nonempty configuration string such as "false" must never opt in.
    require(type(paths) is bool, "invalid_paths")


def check(repo, plan_file, *, paths=False, worktree=False, _original=None):
    """Review retained commits and optionally an idle index and worktree snapshot."""
    return _sample(repo, plan_file, paths, worktree, _original, None)


def _sample(repo, plan_file, paths, worktree, original, observed):
    if type(worktree) is not bool:
        return dict(verdict="UNKNOWN", coverage="none", reason="invalid_worktree")
    try:
        _validate_paths(paths)
        return _review(repo, plan_file, paths, worktree, original, stop_sample=observed)
    except Invalid as error:
        reason = str(error)
    except (OSError, RuntimeError, ValueError, OverflowError, subprocess.SubprocessError):
        reason = "unreadable_evidence"
    return dict(verdict="UNKNOWN", coverage=_coverage(worktree), reason=reason)


def _write_guard_reason(path, left, right, kept):
    # An unreadable endpoint cannot erase a field violation at the other end.
    gap = None
    for (file, key), expected in kept.items():
        if file != path:
            continue
        if left is None:
            # A guarded file had to exist in the baseline. A later creation
            # proves it was missing, even when the restored field is correct.
            return "guarded_file_missing_before"
        for raw in (left, right):
            try:
                if _field_changed(raw, key, expected):
                    return "changed_field"
            except Invalid as error:
                if gap is None:
                    gap = str(error)
    if gap:
        raise Invalid(gap)
    return None


def _write_result(path, before, after, plan, kept):
    """Compare actual bytes and Git modes, independently of the writer's reply."""
    old, _, left = before or ("000000", None, None)
    new, _, right = after or ("000000", None, None)
    change = file_effect(before, after)
    if change == "metadata_only":
        return dict(verdict="UNKNOWN", reason="metadata_only")
    if change == "unchanged":
        return dict(verdict="IN_SCOPE", reason="unchanged")
    op = "A" if before is None else "D" if after is None else "M"
    reason = _reason(path, old, new, op, plan) or _write_guard_reason(path, left, right, kept)
    return dict(verdict="OUT_OF_SCOPE" if reason else "IN_SCOPE",
                reason=reason or "permitted_edit", change=change)


class ScopeSession:
    """Host-side sampler. Keep the first observed breach even if a later edit erases it."""

    def __init__(self, repo, plan_file, *, paths=False):
        _validate_paths(paths)
        _outside(repo, plan_file)
        self._original = read_regular(plan_file, PLAN_BYTES)
        plan = decode(self._original, PLAN_BYTES)
        _validate(plan)
        require(plan["base"] == _head(repo), "start_before_editing")
        _clean(repo)
        self._repo, self._plan = Path(repo).absolute(), Path(plan_file).absolute()
        self._paths = paths
        self._rules = plan
        self._kept = _baseline(repo, plan)
        self._receipts = []
        self._history = WriteHistory()
        self._stop = StopRecorder() if paths else None
        self._coverage = PathCoverage(plan)
        if paths and plan.get("watch"):
            changes = {}
            _watch(repo, plan, changes)
            self._coverage.gap = bool(changes)
        self._attempts = 0
        self._writing = None
        self._samples = 0
        self._first = self._gap = None

    def _write_gap(self, number, reason, *, measured=False):
        # Field validation can fail after a complete path measurement. The
        # history itself tracks metadata-only edits, interruptions and skips.
        if not measured:
            self._coverage.gap = True
        if self._gap is None:
            self._gap = dict(write=number, reason=reason)

    @contextmanager
    def observe_write(self, path):
        """Wrap a serial operation on a file. Its parent must exist. Grants no permission."""
        # A failed setup has no effect receipt. Keep its gap distinct from the next write.
        self._attempts += 1
        number = self._attempts
        if self._writing or number > MAX_EDITS:
            reason = "write_in_progress" if self._writing else "write_limit"
            self._write_gap(number, reason)
            raise Invalid(reason)
        try:
            _path(path)
            before = read_state(self._repo, path)
        except (OSError, ValueError, RuntimeError, OverflowError):
            self._write_gap(number, "write_setup_failed")
            raise Invalid("write_setup_failed") from None
        except BaseException:
            self._write_gap(number, "write_setup_failed")
            raise

        self._writing = number
        finished = False
        try:
            yield
            finished = True
        finally:
            # A writer may have changed the file before raising. Preserve both
            # that evidence and the original exception, even on a partial write.
            try:
                self._complete_write(number, path, before, finished)
            except BaseException:
                # Interruption can arrive at any step, including after the file
                # was measured but before its history or stop signal was saved.
                self._write_gap(number, "write_capture_failed")
                raise
            finally:
                self._writing = None

    def _complete_write(self, number, path, before, finished):
        measured = False
        after = None
        try:
            after = read_state(self._repo, path)
            measured = True
            item = _write_result(path, before, after, self._rules, self._kept)
        except Invalid as error:
            item = dict(verdict="UNKNOWN", reason=str(error))
        except (OSError, ValueError, RuntimeError, OverflowError):
            item = dict(verdict="UNKNOWN", reason="write_unreadable")
        item["write"] = number
        if self._paths:
            item["path"] = path
        if not finished:
            item["interrupted"] = True
            if item["verdict"] == "IN_SCOPE":
                item.update(verdict="UNKNOWN", reason="write_interrupted")
        if item["verdict"] == "OUT_OF_SCOPE" and self._first is None:
            self._first = dict(item)
        if item["verdict"] == "UNKNOWN":
            self._write_gap(number, item["reason"], measured=measured)
        elif not finished:
            self._write_gap(number, "write_interrupted")
        self._receipts.append(item)
        if self._history.record(number, path, before, after,
                                measured=measured, interrupted=not finished):
            self._write_gap(number, "unobserved_change")
        if measured:
            try:
                self._coverage.record(number, path, before, after)
            except ValueError:
                # Never mask a writer exception if the Git object format is unavailable.
                self._write_gap(number, "base_unavailable")
        if self._stop is not None:
            self._stop.record(self._history.latest(), _path_rule(path, self._rules))

    def write_receipts(self, *, paths=False):
        """Return bounded, cumulative file facts for a tool reply, without grading the job.

        Only observe_write operations contribute. Paths are opt-in at both boundaries.
        matches_first compares bytes and Git mode with the first observed pre-write state
        for that path, not with a Git revision. No file contents or policy verdicts leave
        the host. Use finish() separately for the host's scope decision.
        """
        _validate_paths(paths)
        require(not paths or self._paths is True, "paths_not_enabled")
        return self._history.snapshot(self._attempts, paths)

    def stop_receipts(self, seq, delivered, *, paths=False):
        """Seal one accepted reply for a private butdidit/stop/2 trace.

        Pass the actual ordered list of (effect, path) changes in this reply.
        Include reads with an empty list. Number requests from 1, including
        denials, which have no receipt. Never give this policy summary to the
        client. A mismatch invalidates stop capture for the rest of the session.
        Sealing also samples the idle checkout for unexplained changes.
        """
        _validate_paths(paths)
        require(paths and self._stop is not None, "paths_not_enabled")
        self._stop.require_open()
        if self._writing is not None:
            self._write_gap(self._writing, "write_in_progress")
            raise Invalid("write_in_progress")
        try:
            facts = self.write_receipts(paths=True)
            self._reconcile_paths()
            gap = self._path_gap()
        except BaseException:
            # No receipt was sealed. A later checkout cannot reconstruct this
            # sample or assign its changes to a different outbound reply.
            self._stop.fail()
            self._snapshot_gap("snapshot_interrupted", sealing=True)
            raise
        return self._stop.snapshot(seq, delivered, self._rules, facts, gap)

    def _snapshot_gap(self, reason, *, sealing):
        self._coverage.gap = True
        if self._gap is None:
            # A seal is not a numbered observe() call. Never echo a caller's
            # unvalidated request identifier into the private scope report.
            at = dict(seal=True) if sealing else dict(sample=self._samples)
            self._gap = dict(reason=reason, **at)

    def _path_gap(self):
        """Reconciled watches and field-only failures do not lose path evidence."""
        return (self._coverage.gap or self._writing is not None
                or self._history.incomplete(self._attempts))

    def _dispatch_gap(self):
        """Conservative host interlock, independent of the client's path-only stop order."""
        if self._gap or self._path_gap():
            return "observation_gap"
        return "scope_violation" if self._first else None

    def _verify_starts(self):
        # The path opt-in controls output only. A missing preimage must
        # invalidate a clean scope verdict even in a redacted session.
        with self._coverage.checking_starts() as pending:
            if not pending:
                return
            first, _ = next(iter(pending.values()))
            try:
                tree = _base_files(self._repo, self._rules["base"], pending)
                for path, (number, state) in pending.items():
                    if tree[path] != state:
                        self._write_gap(number, "unobserved_change")
                        return
            except (OSError, RuntimeError, ValueError, OverflowError, subprocess.SubprocessError):
                self._write_gap(first, "base_unavailable")
            except BaseException:
                self._write_gap(first, "base_unavailable")
                raise

    def _remember_breach(self, result, *, sealing):
        if result["verdict"] == "OUT_OF_SCOPE" and self._first is None:
            at = dict(seal=True) if sealing else dict(sample=self._samples)
            self._first = dict(result["issues"][0], **at)
            # A snapshot only knows its own net diff. The session may end much later.
            self._first.pop("absent_from_final_diff")

    def _reconcile_paths(self, sample=None, checkout=None):
        sealing = sample is None
        self._verify_starts()
        if self._stop is None or self._coverage.gap:
            return
        # Sample again at sealing, and after a field failure that could have
        # prevented the normal scope review from checking every changed path.
        try:
            if sample is None or (sample["verdict"] == "UNKNOWN" and self._kept and
                                  sample["reason"] in ("invalid_json", "too_large", "duplicate_key",
                                                       "object_required", "git_output_limit")):
                checkout = {}
                sample = _review(self._repo, self._plan, True, True, self._original,
                                 path_only=True, stop_sample=checkout)
                # A breach seen here is scope evidence even if restored before
                # finish(). It cannot attest which reply disclosed the edit.
                self._remember_breach(sample, sealing=sealing)
            if sample["verdict"] == "UNKNOWN" and sample["reason"] not in (
                    "watched_file_changed", "watched_file_unavailable"):
                self._coverage.gap = True
                return
            alerts = sample.get("watch", {}).get("details", {})
            if not checkout or checkout["git_changed"]:
                self._coverage.gap = True
                return
            self._coverage.reconcile(self._repo, checkout["paths"], alerts)
        except (OSError, RuntimeError, ValueError, OverflowError, subprocess.SubprocessError):
            self._snapshot_gap("snapshot_unavailable", sealing=sealing)

    def observe(self):
        """Sample after a tool returns, even on failure. This does not intercept calls."""
        if self._writing:
            self._write_gap(self._writing, "write_in_progress")
            return dict(verdict="UNKNOWN", reason="write_in_progress")
        self._samples += 1
        checkout = {} if self._stop is not None else None
        try:
            result = _sample(self._repo, self._plan, self._paths, True, self._original, checkout)
            self._remember_breach(result, sealing=False)
            self._reconcile_paths(result, checkout)
        except BaseException:
            self._snapshot_gap("snapshot_interrupted", sealing=False)
            raise
        if result["verdict"] == "UNKNOWN" and self._gap is None:
            self._gap = dict(sample=self._samples, reason=result["reason"])
        return result

    def finish(self):
        """Take one final sample, then distinguish past observations from the ending state."""
        last = self.observe()
        verdict = "OUT_OF_SCOPE" if self._first else "UNKNOWN" if self._gap else last["verdict"]
        result = dict(verdict=verdict, coverage="sampled_snapshots", samples=self._samples,
                      first_breach=self._first and dict(self._first),
                      first_gap=self._gap and dict(self._gap), final=last)
        if self._attempts:
            result.update(write_attempts=self._attempts, writes=[dict(item) for item in self._receipts])
            if self._receipts:
                result["coverage"] = "snapshots_and_observed_writes"
        return result
