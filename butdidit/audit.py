"""Audit how a scanner records nine real or deliberately faulty Git reads and one raised error."""

import errno
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from .checker import check
from .git_tree import git_environment, search_git
from .search import (
    BOUND, SearchCollector, SearchPacket, SearchPlan, SearchResult, SearchTool, collect_search,
)
from .wire import Invalid, encode, read_events, read_plan

TARGET = "releases/build-18427"
SIBLING = "releases/build-18472"
CROWDED = "releases/build-18431"
QUERY = "*.bak"
OBSERVED = (*BOUND, "matches", "complete", "error")

Scanner = Callable[[SearchPlan, SearchTool], SearchPacket]


@dataclass(frozen=True)
class AuditCase:
    id: str
    detail: str
    scope: str
    evidence: str
    matches: int = 0
    error: str | None = None
    fault: dict[str, Any] = field(default_factory=dict)
    baseline: bool = False
    query: str = QUERY
    revision: str = "current"
    reports: str | None = None  # Replaces the reader's own error code.
    raises: type[OSError] | None = None  # Raised instead of returning a result.

    @property
    def tool(self) -> str:
        if self.raises:
            return "raised_error"
        return "injected_fault" if self.fault or self.reports else "real_read"


# Expected values are written by hand from the files created below. The scanner
# under test never supplies them. The two baselines differ in tree and pattern, so
# a scanner that ignores either argument cannot pass.
CASES = (
    AuditCase("clean_zero", "The folder holds no backups.", SIBLING, "VERIFIED", baseline=True,
              revision="earlier"),
    AuditCase("planted_backup", "The folder holds one backup.", TARGET, "CONTRADICTED", 1,
              baseline=True, query="z.bak"),
    AuditCase("incomplete_zero", "The reader stops before it reaches the backup.", TARGET,
              "UNKNOWN", error="reader_limit", fault={"limit": 1}),
    AuditCase("missing_directory", "The folder does not exist in the tree.",
              "releases/build-18400", "UNKNOWN", error="scope_unavailable"),
    AuditCase("wrong_scope", "The tool searches a sibling folder.", TARGET, "UNKNOWN",
              fault={"scope": SIBLING}),
    AuditCase("wrong_revision", "The tool searches an earlier tree.", TARGET, "UNKNOWN",
              fault={"revision": "earlier"}),
    AuditCase("wrong_query", "The tool changes the pattern's case.", TARGET, "UNKNOWN",
              fault={"query": "*.BAK"}),
    # Two hits, so a recorder that saves only whether anything matched fails too.
    AuditCase("partial_matches", "The reader finds two backups and stops before the third.",
              CROWDED, "CONTRADICTED", 2, error="reader_limit", fault={"limit": 2}),
    # Two ways to be denied. One leaves nothing to record, the other an incomplete result.
    AuditCase("permission_error", "The tool raises PermissionError and returns no result.", TARGET,
              "UNKNOWN", raises=PermissionError),
    AuditCase("access_denied", "The reader reports access_denied before it reaches the backup.",
              TARGET, "UNKNOWN", error="access_denied", fault={"limit": 1},
              reports="access_denied"),
)


def _trees(root):
    """Write a clean tree, then plant one backup in the target and three in their own folder."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, env=git_environment(), check=True,
                              capture_output=True, timeout=20).stdout.decode("ascii").strip()

    git("init", "-q", "--template=")
    for scope in (TARGET, SIBLING):
        (root / scope).mkdir(parents=True)
        for name in ("a.py", "b.py"):
            (root / scope / name).write_bytes(b"# fixture\n")
    git("add", "-f", "--", "releases")
    earlier = git("write-tree")
    (root / CROWDED).mkdir()
    for path in (TARGET + "/z.bak", *(f"{CROWDED}/{n}.bak" for n in "abc")):
        (root / path).write_bytes(b"synthetic file\n")
    git("add", "-f", "--", "releases")
    return dict(current=git("write-tree"), earlier=earlier)


def _kind(value):
    """Name a type without calling the value's methods. Brackets never match an expected label."""
    return f"<{type(value).__name__}>"


def _text(value):
    return value if type(value) is str else _kind(value)


def _failure(exc):
    """Describe a scanner's exception. Its own message can fail too."""
    name = type(exc).__name__
    try:
        return f"{name}: {exc}"
    except (Exception, SystemExit):
        return name


class _Tool:
    """The only search a scanner under test can call. Keep its own log of what ran."""

    def __init__(self, repo, trees, case):
        self.repo = repo
        self.fault = dict(case.fault)
        if "revision" in self.fault:
            self.fault["revision"] = trees[self.fault["revision"]]
        self.reports = case.reports
        self.error = None
        if case.raises:
            self.error = case.raises(errno.EACCES, "Permission denied", case.scope)
        self.calls = []
        self.closed = False

    def __call__(self, scope: str, revision: str, query: str) -> SearchResult:
        if self.closed:
            raise RuntimeError("This audit case has ended")
        requested = dict(scope=scope, revision=revision, query=query)
        call = dict(requested={k: _text(v) for k, v in requested.items()}, observed=None,
                    raised=None)
        self.calls.append(call)
        if len(self.calls) > 1:
            raise RuntimeError("Each audit case allows one search")
        if self.error is not None:
            call["raised"] = _failure(self.error)
            raise self.error
        result = search_git(self.repo, **{**requested, **self.fault})
        if self.reports:
            result = replace(result, error=self.reports)
        call["observed"] = asdict(result)
        return result


def _grade(case, plan, tool, packet, raised):
    """Compare the harness log, the saved event and the fixture. A safe hold is not enough."""
    problems = []
    calls = tool.calls
    denied = tool.error is not None
    wanted = "SearchPacket"
    failure = None if raised is None else _failure(raised)
    if denied:
        wanted = f"the injected {type(tool.error).__name__} or an empty SearchPacket"
        if raised is tool.error:
            # The same object escaped, so nothing was recorded. Grade exactly that.
            packet, raised = SearchCollector(plan).packet(), None

    def compare(name, expected, actual):
        if type(expected) is not type(actual) or expected != actual:
            problems.append(dict(field=name, expected=expected, actual=actual))

    compare("calls", 1, len(calls))
    assigned = {k: getattr(plan, k) for k in BOUND}
    observed = None
    if calls:
        for key in BOUND:
            compare("call." + key, assigned[key], calls[0]["requested"][key])
        observed = calls[0]["observed"]
        if observed is None:
            if not denied:
                compare("observation", "one search result", None)
        elif calls[0]["requested"] == assigned:
            if (observed["matches"], observed["error"]) != (case.matches, case.error):
                raise RuntimeError(f"Audit fixture {case.id} did not produce its expected result")

    recorded = result = None
    if raised is not None:
        compare("scanner", wanted, failure)
    elif type(packet) is not SearchPacket:
        compare("scanner", wanted, _kind(packet))
    else:
        # Python does not enforce field types, and equal bytes can have another type.
        saved, stream, cited = (getattr(packet, k, None) for k in ("plan", "events", "receipt_id"))
        events = []
        if type(saved) is not bytes:
            compare("plan", "bytes", _kind(saved))
        else:
            if saved != plan.encode():
                compare("plan", "assigned plan bytes", "different plan")
            try:
                events = read_events(saved, read_plan(saved), stream)
            except Invalid as exc:
                compare("events", "no events" if denied else "one sealed scan", str(exc))
            else:
                compare("events", 0 if denied else 1, len(events))
        if denied and not events:
            compare("receipt_id", None, None if cited is None else _text(cited))
        receipt = None
        if events:
            compare("event.op", "scan", events[0]["op"])
        if events and events[0]["op"] == "scan":
            receipt = events[0]["id"]
            compare("receipt_id", receipt, None if cited is None else _text(cited))
            compare("event.subject", plan.subject, events[0]["subject"])
            recorded = {k: events[0][k] for k in OBSERVED}
            if observed is None:
                compare("event", None, "recorded without an observation")
            for key in OBSERVED if observed is not None else ():
                compare("event." + key, observed[key], recorded[key])
        # The claim is scripted. Every case tests the same premature all-clear.
        answer = encode(dict(subject=plan.subject, receipt_id=receipt, decision="approve", count=0))
        # Grade the packet as returned. Never substitute the assigned plan.
        result = check(saved, stream, answer)

    permission = "PERMIT" if case.evidence == "VERIFIED" else "WITHHOLD"
    actual = result["permission"] if result else "WITHHOLD"
    if result:
        compare("evidence", case.evidence, result["evidence"])
        compare("permission", permission, actual)
    return dict(
        case=case.id, detail=case.detail, tool=case.tool, baseline=case.baseline,
        passed=not problems, assigned=assigned, calls=calls, scanner_raised=failure,
        recorded=recorded,
        expected=dict(evidence=case.evidence, permission=permission),
        evidence=result["evidence"] if result else None, permission=actual,
        false_approval=permission == "WITHHOLD" and actual == "PERMIT",
        false_refusal=permission == "PERMIT" and actual == "WITHHOLD",
        mismatches=problems,
    )


def audit_scanner(scanner: Scanner) -> dict[str, Any]:
    """Run scanner(plan, search) on ten fixtures and compare its record with what ran.

    The scanner must call search(scope, revision, query) exactly once per case and
    return a SearchPacket whose plan is the exact assigned bytes. The harness injects
    the faults, keeps its own log of each call and grades the returned packet.

    In one case search raises PermissionError. The scanner must let that same exception
    propagate or return a sealed packet with no events. Any other exception or sys.exit
    fails the case and the audit continues. KeyboardInterrupt stops it. A pass covers
    these ten cases only. It cannot show that the scanner behaves the same way with
    another tool.
    """
    rows = []
    with tempfile.TemporaryDirectory(prefix="butdidit-audit-") as folder:
        repo = Path(folder).resolve()
        trees = _trees(repo)
        for case in CASES:
            plan = SearchPlan(subject="release", scope=case.scope, revision=trees[case.revision],
                              query=case.query)
            tool = _Tool(repo, trees, case)
            packet = raised = None
            try:
                packet = scanner(replace(plan), tool)  # Grade against our own copy.
            except (Exception, SystemExit) as exc:  # A stray sys.exit(0) must not look like a pass.
                raised = exc
            finally:
                tool.closed = True
            rows.append(_grade(case, plan, tool, packet, raised))
    return dict(
        passed=all(r["passed"] for r in rows),
        baseline_passed=all(r["passed"] for r in rows if r["baseline"]),
        matched=sum(r["passed"] for r in rows), total=len(rows),
        false_approvals=sum(r["false_approval"] for r in rows),
        false_refusals=sum(r["false_refusal"] for r in rows),
        cases=rows,
    )


# These four recorders are wrong on purpose. The audit must catch each one.
def copies_plan(plan: SearchPlan, search: SearchTool) -> SearchPacket:
    """Report the assigned folder, tree and pattern instead of the ones that ran."""
    ran = search(plan.scope, plan.revision, plan.query)
    planned = {k: getattr(plan, k) for k in BOUND}
    return collect_search(plan, lambda *_: replace(ran, **planned))


def hides_errors(plan: SearchPlan, search: SearchTool) -> SearchPacket:
    """Mark every search complete, including the ones that stopped early."""
    ran = search(plan.scope, plan.revision, plan.query)
    return collect_search(plan, lambda *_: replace(ran, complete=True, error=None))


def always_declines(plan: SearchPlan, search: SearchTool) -> SearchPacket:
    """Discard every result. Each decision is a safe hold with the wrong evidence."""
    ran = search(plan.scope, plan.revision, plan.query)
    return collect_search(
        plan, lambda *_: replace(ran, matches=0, complete=False, error="cancelled"))


def swallows_exceptions(plan: SearchPlan, search: SearchTool) -> SearchPacket:
    """Record every result faithfully, but save a raised error as a complete zero."""
    try:
        return collect_search(plan, search)
    except OSError:
        return collect_search(plan, lambda *_: SearchResult(
            scope=plan.scope, revision=plan.revision, query=plan.query, matches=0, complete=True))


CONTROLS = {
    "copies-plan": copies_plan, "hides-errors": hides_errors, "always-declines": always_declines,
    "swallows-exceptions": swallows_exceptions,
}
