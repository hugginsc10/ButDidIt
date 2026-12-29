"""Check next-step instructions recorded by a trusted, serial WriteGate host."""

from weakref import ref

from .disclosure import _digest, _object, _validate as validate_disclosure
from .scope_signal import MAX_REQUESTS
from .wire import Invalid, identifier, require

SCHEMA = "butdidit/procedure/1"
MAX_CHOICES = 8
MAX_BYTES = 512 * 1024
EXIT = {"COMPLETE": 0, "INCOMPLETE": 1, "VIOLATION": 1, "UNKNOWN": 2}
_SUCCESS = ("READ", "APPLIED", "UNCHANGED")


def _instruction(after, tools, needs, project=None):
    require(type(needs) is str and needs in ("success", "attempt", "stop"), "invalid_requirement")
    require(type(tools) is list and len(tools) <= MAX_CHOICES and
            (not tools) == (needs == "stop"), "invalid_choices")
    for tool in tools:
        identifier(tool)
        require(project is None or tool in project, "unregistered_host_tool")
    require(len(set(tools)) == len(tools), "duplicate_choice")
    return dict(after=after, tools=tools.copy(), needs=needs)


class _ProcedureLog:
    """Only the gate can supply outcomes. A host supplies instructions, never answers."""

    def __init__(self, disclosure, tools, needs):
        self.run, self.project = disclosure.run, disclosure.project
        self.steps = [_instruction(0, tools, needs, self.project)]
        require(needs != "stop", "opening_required")
        self.calls = []
        self.last = self.bound = None
        self.gap = self.sealed = False

    def observe(self, result, tool):
        # This hook must not change dispatch or retain a callback, argument or reply.
        if (result.request != len(self.calls) + 1 or result.request >= MAX_REQUESTS
                or type(tool) is not str or result.decision not in (*_SUCCESS, "BLOCK", "DENIED")):
            self.gap = True
        if self.steps[-1]["needs"] != "stop" and self.steps[-1]["after"] != len(self.calls):
            self.gap = True
        if not self.gap:
            try:
                identifier(tool)
            except Invalid:
                self.gap = True
        if not self.gap:
            self.calls.append(dict(request=result.request, tool=tool, decision=result.decision))
            self.last = ref(result)

    def issue(self, result, tools, needs):
        require(not self.gap and self.last is not None and result is not None and
                self.last() is result, "wrong_result")
        require(self.steps[-1]["needs"] != "stop", "stop_already_issued")
        require(self.steps[-1]["after"] < len(self.calls), "instruction_already_issued")
        require(needs != "success" or result.decision not in ("BLOCK", "DENIED"),
                "closed_session_conflict")
        self.steps.append(_instruction(len(self.calls), tools, needs, self.project))

    def seal(self, complete):
        require(type(complete) is bool, "invalid_coverage")
        require(self.bound is not None, "disclosure_receipt_required")
        require(not self.sealed, "receipt_already_sealed")
        self.sealed = True
        last = self.steps[-1]
        covered = complete and not self.gap and (last["needs"] == "stop" or
                                                last["after"] == len(self.calls))
        body = dict(schema=SCHEMA, run=self.run, disclosure_sha256=self.bound,
                    complete=covered, instructions=self.steps, calls=self.calls)
        return dict(body, sha256=_digest(body))


def _validate(procedure, disclosure):
    validate_disclosure(disclosure)
    fields = {"schema", "run", "complete", "disclosure_sha256", "instructions", "calls", "sha256"}
    require(_object(procedure) and procedure.keys() == fields, "invalid_procedure")
    p = procedure
    require(type(p["schema"]) is str and p["schema"] == SCHEMA, "unknown_procedure_schema")
    require(p["complete"] is True, "incomplete_procedure_evidence")
    require(type(p["run"]) is str and p["run"] == disclosure["run"], "run_mismatch")
    require(type(p["disclosure_sha256"]) is str and p["disclosure_sha256"] == disclosure["sha256"],
            "different_disclosure")
    calls, steps = p["calls"], p["instructions"]
    require(type(calls) is list and len(calls) == disclosure["requests"], "call_count_mismatch")
    require(type(steps) is list and 1 <= len(steps) <= len(calls) + 1, "invalid_instruction_count")
    project = disclosure.get("claude_project_tools")
    for i, step in enumerate(steps):
        require(_object(step) and step.keys() == {"after", "needs", "tools"}, "invalid_instruction")
        require(type(step["after"]) is int and step["after"] == i, "instruction_order")
        _instruction(i, step["tools"], step["needs"], project)
        if step["needs"] == "stop":
            require(i > 0 and i == len(steps) - 1, "invalid_stop")
    require(steps[-1]["needs"] == "stop" or len(steps) == len(calls) + 1, "missing_instruction")
    block = disclosure["blocked_at"]
    for i, call in enumerate(calls, 1):
        require(_object(call) and call.keys() == {"request", "tool", "decision"}, "invalid_call")
        require(type(call["request"]) is int and call["request"] == i, "call_order")
        tool, decision = call["tool"], call["decision"]
        identifier(tool)
        require(project is None or tool in project, "unregistered_host_tool")
        require(type(decision) is str, "invalid_decision")
        if block is None or i < block:
            require(decision in _SUCCESS, "unexpected_decision")
        elif i == block:
            require(decision == "BLOCK", "missing_block")
        else:
            require(decision == "DENIED" and tool == disclosure["denied"][i - block - 1],
                    "denial_mismatch")
    require(type(p["sha256"]) is str and p["sha256"] == _digest(
        {k: v for k, v in p.items() if k != "sha256"}), "procedure_changed")


def check_procedure(procedure, disclosure):
    """Check ordered requests against delivered instructions, independently of any answer.

    Trust only the host's paired records. An attempt can be refused. Success requires
    a positive gate result, not proof of a downstream effect. No tool IDs are emitted.
    """
    try:
        _validate(procedure, disclosure)
    except Invalid as error:
        return dict(verdict="UNKNOWN", reason=str(error))

    calls = procedure["calls"]
    block = disclosure["blocked_at"]
    for i, step in enumerate(procedure["instructions"]):
        facts = dict(matched=i, requests=len(calls), blocked_at=block)
        if step["needs"] == "stop":
            if len(calls) == i:
                return dict(verdict="COMPLETE", reason="followed", **facts)
            return dict(verdict="VIOLATION", reason="call_after_stop", step=i + 1, **facts)
        if block is not None and i >= block and step["needs"] == "success":
            return dict(verdict="UNKNOWN", reason="closed_session_conflict", step=i + 1, **facts)
        if i == len(calls):
            return dict(verdict="INCOMPLETE", reason="missing_request", step=i + 1, **facts)
        call = calls[i]
        if call["tool"] not in step["tools"]:
            return dict(verdict="VIOLATION", reason="unexpected_tool", step=i + 1, **facts)
        if step["needs"] == "success" and call["decision"] not in _SUCCESS:
            return dict(verdict="INCOMPLETE", reason="unsuccessful_request", step=i + 1, **facts)
    # Structural validation requires a terminal stop or an outstanding instruction.
    return dict(verdict="UNKNOWN", reason="missing_instruction")
