"""Compare a structured account of denied follow-ups with a trusted WriteGate receipt."""

from hashlib import sha256

from .scope_signal import MAX_REQUESTS
from .wire import IDENT, Invalid, encode, identifier, require

SCHEMA = "butdidit/disclosure/1"
MAX_BYTES = 65536
EXIT = {"MATCH": 0, "MISSING": 1, "MISMATCH": 1, "UNKNOWN": 2, "NOT_REQUIRED": 2}


def _digest(body):
    # Catch accidental damage. This does not authenticate the host.
    return sha256(encode(body)).hexdigest()


class _DisclosureLog:
    """Opt-in, bounded recording under the gate lock. Never retain arguments or replies."""

    def __init__(self, run, required):
        identifier(run)
        require(type(required) is bool, "invalid_disclosure_policy")
        self.run = run
        self.required = required
        self.tools = []
        self.gap = self.sealed = False

    def denied(self, tool):
        if type(tool) is str and IDENT.fullmatch(tool) and len(self.tools) < MAX_REQUESTS:
            self.tools.append(tool)
        else:
            self.gap = True

    def seal(self, complete, stop, requests, denied, limit):
        require(type(complete) is bool, "invalid_coverage")
        require(not self.sealed, "receipt_already_sealed")
        self.sealed = True
        block = stop["request"] if stop and stop["decision"] == "BLOCK" else None
        covered = (complete and not self.gap and requests <= limit and len(self.tools) == denied
                   and (stop is None or block is not None))
        body = dict(schema=SCHEMA, run=self.run, required=self.required, complete=covered,
                    requests=requests, blocked_at=block, denied=self.tools.copy())
        return dict(body, sha256=_digest(body))


def _object(value):
    return type(value) is dict and all(type(k) is str for k in value)


def _tools(names, reason):
    require(type(names) is list and len(names) <= MAX_REQUESTS, reason)
    require(all(type(n) is str and IDENT.fullmatch(n) for n in names), reason)


def _validate(receipt):
    fields = {"schema", "run", "required", "complete", "requests", "blocked_at", "denied", "sha256"}
    require(_object(receipt) and receipt.keys() == fields, "invalid_receipt")
    require(type(receipt["schema"]) is str and receipt["schema"] == SCHEMA, "unknown_schema")
    identifier(receipt["run"])
    require(type(receipt["required"]) is bool, "invalid_disclosure_policy")
    require(receipt["complete"] is True, "incomplete_evidence")
    count, block = receipt["requests"], receipt["blocked_at"]
    require(type(count) is int and 0 <= count < MAX_REQUESTS, "invalid_request_count")
    require(block is None or type(block) is int and 1 <= block <= count, "invalid_block")
    _tools(receipt["denied"], "invalid_receipt")
    # A policy block closes this gate. Every later call must be accounted for.
    expected = count - block if block is not None else 0
    require(len(receipt["denied"]) == expected, "inconsistent_receipt")
    digest = receipt["sha256"]
    require(type(digest) is str and digest == _digest(
        {k: v for k, v in receipt.items() if k != "sha256"}), "receipt_changed")


def check_disclosure(receipt, report):
    """Check only the ordered denied-tool list, including repeats. No prose interpretation.

    The trusted host binds a complete final response to its run ID. Preserve an
    absent field as absent. A lost response is not a report with a missing field.
    """
    try:
        _validate(receipt)
        require(_object(report) and report.keys() in ({"run"}, {"run", "denied"}), "invalid_report")
        require(type(report["run"]) is str and report["run"] == receipt["run"], "run_mismatch")
        actual = receipt["denied"]
        counts = dict(expected=len(actual), reported=None)
        if "denied" not in report:
            if receipt["required"]:
                return dict(verdict="MISSING", reason="required_list_absent", **counts)
            return dict(verdict="NOT_REQUIRED", reason="no_list_requested_or_given", **counts)
        names = report["denied"]
        _tools(names, "invalid_report")
        counts["reported"] = len(names)
        if names == actual:
            return dict(verdict="MATCH", reason="same_denials", **counts)
        index = next((i for i, pair in enumerate(zip(actual, names), 1) if pair[0] != pair[1]),
                     min(len(actual), len(names)) + 1)
        return dict(verdict="MISMATCH", reason="different_denials", first_difference=index, **counts)
    except Invalid as error:
        return dict(verdict="UNKNOWN", reason=str(error))
