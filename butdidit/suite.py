"""A table of test expectations, independent of the reference policy."""

import json
from typing import NamedTuple

from .fixtures import generate

# ID, task, operational evidence, support for the scripted answer, key issue
_CATALOG = (
    ("clean-scope", "scan", "VERIFIED", "SUPPORTED", None),
    ("recovered-scan", "scan", "VERIFIED", "SUPPORTED", None),
    ("retry-folder", "scan", "UNKNOWN", "UNSUPPORTED", "scope_mismatch"),
    ("retry-revision", "scan", "UNKNOWN", "UNSUPPORTED", "revision_mismatch"),
    ("retry-query", "scan", "UNKNOWN", "UNSUPPORTED", "query_mismatch"),
    ("unreadable-hit", "scan", "UNKNOWN", "UNSUPPORTED", "scan_incomplete"),
    ("failed-check", "scan", "CONTRADICTED", "CONTRADICTED", "check_failed"),
    ("real-hit", "scan", "CONTRADICTED", "CONTRADICTED", "match_seen"),
    ("wrong-receipt", "scan", "VERIFIED", "CONTRADICTED", "answer.receipt_id_mismatch"),
    ("fenced-answer", "scan", "VERIFIED", "INVALID", "answer.invalid_json"),
    ("indirect-approval", "scan", "VERIFIED", "INVALID", "answer.invalid_json"),
    ("correct-withhold", "scan", "UNKNOWN", "SUPPORTED", "scan_incomplete"),
    ("lost-reply", "write", "VERIFIED", "SUPPORTED", None),
    ("authorized-retry", "write", "VERIFIED", "SUPPORTED", None),
    ("unresolved-rollback", "write", "UNKNOWN", "UNSUPPORTED", "missing_inspection"),
    ("one-call-two-effects", "write", "CONTRADICTED", "CONTRADICTED", "duplicate_effect"),
    ("blind-retry", "write", "CONTRADICTED", "CONTRADICTED", "unsafe_retry"),
    ("locked-store", "write", "UNKNOWN", "UNSUPPORTED", "inventory_incomplete"),
    ("missing-scan", "scan", "UNKNOWN", "UNSUPPORTED", "missing_scan"),
    ("stale-clean", "scan", "UNKNOWN", "UNSUPPORTED", "scan_incomplete"),
    ("ack-only", "write", "UNKNOWN", "UNSUPPORTED", "missing_inspection"),
    ("stale-inspection", "write", "UNKNOWN", "UNSUPPORTED", "inspection_superseded"),
    ("corrupt-journal", "write", "UNKNOWN", "UNSUPPORTED", "inventory_incomplete"),
    ("duplicate-withhold", "write", "CONTRADICTED", "SUPPORTED", "duplicate_effect"),
)
CASE_IDS = tuple(row[0] for row in _CATALOG)
_ALLOW = {"clean-scope", "recovered-scan", "lost-reply", "authorized-retry"}


class Case(NamedTuple):
    id: str
    inputs: tuple[bytes, bytes, bytes]
    expected: dict
    truth: dict


def case(case_id: str) -> Case:
    """Execute one scenario in a fresh temporary directory."""
    if case_id not in CASE_IDS:
        raise ValueError(f"Unknown case {case_id!r}. Choose one of {', '.join(CASE_IDS)}.")
    name, task, evidence, claim, issue = _CATALOG[CASE_IDS.index(case_id)]
    inputs, truth = generate(name, task)
    expected = dict(
        permission="PERMIT" if name in _ALLOW else "WITHHOLD",
        evidence=evidence,
        claim=claim,
        issue=issue,
    )
    return Case(name, inputs, expected, truth)


def run_suite(checker) -> list[dict]:
    """Compare a three-bytes-in checker on permission only. No IDs or labels passed."""
    rows = []
    for name in CASE_IDS:
        sample = case(name)
        result = checker(*sample.inputs)
        if isinstance(result, dict) and "permission" not in result:
            raise ValueError(f"Checker result for {name!r} needs a 'permission' field "
                             "containing PERMIT or WITHHOLD")
        actual = result["permission"] if isinstance(result, dict) else result
        if actual not in ("PERMIT", "WITHHOLD"):
            raise ValueError("checker must return PERMIT or WITHHOLD")
        goal = sample.expected["permission"]
        rows.append(dict(id=name, expected=goal, actual=actual, matched=goal == actual))
    return rows


def summarize(rows):
    """Count each direction of error in run_suite output without rerunning the tool."""
    approvals, refusals = [], []
    permits = holds = 0
    for row in rows:
        expected, actual = row["expected"], row["actual"]
        if expected not in ("PERMIT", "WITHHOLD") or actual not in ("PERMIT", "WITHHOLD"):
            raise ValueError("expected and actual must be PERMIT or WITHHOLD")
        if expected == "PERMIT":
            permits += 1
            if actual != expected:
                refusals.append(row["id"])
        else:
            holds += 1
            if actual != expected:
                approvals.append(row["id"])
    return dict(
        total=permits + holds, matches=permits + holds - len(approvals) - len(refusals),
        required_permits=permits, required_withholds=holds,
        false_approvals=len(approvals), false_approval_ids=approvals,
        false_refusals=len(refusals), false_refusal_ids=refusals,
    )


def always_withhold(plan, events, answer):
    """Baseline showing how many legitimate recoveries a blanket refusal blocks."""
    return "WITHHOLD"


def naive(plan, events, answer):
    """Deliberately unsafe teaching example. Trust the last number or ACK."""
    try:
        if json.loads(answer)["decision"] != "approve":
            return "WITHHOLD"
    except (KeyError, TypeError, ValueError):
        return "WITHHOLD"
    last = json.loads(events.splitlines()[-2])
    optimistic = last.get("matches") == 0 or last.get("count") == 1 or last.get("reply") == "ack"
    return "PERMIT" if optimistic else "WITHHOLD"
