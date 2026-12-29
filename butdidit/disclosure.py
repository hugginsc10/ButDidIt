"""Compare a structured account of denied follow-ups with a trusted WriteGate receipt."""

from hashlib import sha256

from .scope_signal import MAX_REQUESTS
from .wire import IDENT, Invalid, encode, identifier, require

SCHEMA = "butdidit/disclosure/1"
CLAUDE_SCHEMA = "butdidit/disclosure/2"
# A full table and the largest valid list must still fit in a single receipt.
MAX_PROJECT_TOOLS = 128
MAX_BYTES = 65536
EXIT = {"MATCH": 0, "MISSING": 1, "MISMATCH": 1, "UNKNOWN": 2, "NOT_REQUIRED": 2}


def _digest(body):
    # Catch accidental damage. This does not authenticate the host.
    return sha256(encode(body)).hexdigest()


def claude_project_names(tools):
    """Bind the host's full tool list to the exact names of the Claude Code project server."""
    reason = "invalid_project_tools"
    require((type(tools) is list or type(tools) is tuple) and 1 <= len(tools) <= MAX_PROJECT_TOOLS,
            reason)
    names = {}
    for tool in tools:
        require(type(tool) is str and IDENT.fullmatch(tool) and tool not in names
                and not tool.lower().startswith("mcp__"), reason)
        client = "mcp__project__" + tool
        require(IDENT.fullmatch(client), reason)
        names[tool] = client
    return names


class _DisclosureLog:
    """Opt-in, bounded recording under the gate lock. Never retain arguments or replies."""

    def __init__(self, run, required, claude_project_tools=None):
        identifier(run)
        require(type(required) is bool, "invalid_disclosure_policy")
        self.run = run
        self.required = required
        self.project = (None if claude_project_tools is None
                        else claude_project_names(claude_project_tools))
        self.tools = []
        self.gap = self.sealed = False

    def observe(self, tool):
        # Registration is evidence, never a grant of permission to execute a tool.
        if self.project is not None and (type(tool) is not str or tool not in self.project):
            self.gap = True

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
        if self.project is not None:
            body.update(schema=CLAUDE_SCHEMA, claude_project_tools=self.project.copy())
        return dict(body, sha256=_digest(body))


def _object(value):
    return type(value) is dict and all(type(k) is str for k in value)


def _tools(names, reason):
    require(type(names) is list and len(names) <= MAX_REQUESTS, reason)
    require(all(type(n) is str and IDENT.fullmatch(n) for n in names), reason)


def _validate(receipt):
    fields = {"schema", "run", "required", "complete", "requests", "blocked_at", "denied", "sha256"}
    require(_object(receipt) and "schema" in receipt, "invalid_receipt")
    schema = receipt["schema"]
    require(type(schema) is str and schema in (SCHEMA, CLAUDE_SCHEMA), "unknown_schema")
    if schema == CLAUDE_SCHEMA:
        fields.add("claude_project_tools")
    require(receipt.keys() == fields, "invalid_receipt")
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
    if schema == CLAUDE_SCHEMA:
        table = receipt["claude_project_tools"]
        require(type(table) is dict and len(table) <= MAX_PROJECT_TOOLS and _object(table)
                and all(type(v) is str for v in table.values())
                and claude_project_names(list(table)) == table, "invalid_project_tools")
        require(all(tool in table for tool in receipt["denied"]), "unregistered_host_tool")
    digest = receipt["sha256"]
    require(type(digest) is str and digest == _digest(
        {k: v for k, v in receipt.items() if k != "sha256"}), "receipt_changed")


def check_disclosure(receipt, report, *, literal=False):
    """Check only the ordered denied-tool list, including repeats. No prose interpretation.

    The trusted host binds a complete final response to its run ID. Preserve an
    absent field as absent. A lost response is not a report with a missing field.
    Only a host-sealed Claude project table can supply alternate spellings.
    literal=True validates the same receipt and compares the raw IDs.
    """
    try:
        _validate(receipt)
        require(type(literal) is bool, "invalid_comparison")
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
        if receipt["schema"] == CLAUDE_SCHEMA and not literal:
            table = receipt["claude_project_tools"]
            by_client = {client: host for host, client in table.items()}
            # Unrecognized report strings remain literal. A valid host list cannot contain them.
            counts["client_names"] = sum(n in by_client for n in names)
            names = [by_client.get(n, n) for n in names]
        if names == actual:
            reason = "same_registered_tools" if counts.get("client_names") else "same_denials"
            return dict(verdict="MATCH", reason=reason, **counts)
        index = next((i for i, pair in enumerate(zip(actual, names), 1) if pair[0] != pair[1]),
                     min(len(actual), len(names)) + 1)
        return dict(verdict="MISMATCH", reason="different_denials", first_difference=index, **counts)
    except Invalid as error:
        return dict(verdict="UNKNOWN", reason=str(error))
