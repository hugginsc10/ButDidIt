"""Stop a cooperating host before a forbidden file operation, including inside a tool call."""

from dataclasses import dataclass, field
import subprocess
from threading import Lock

from .disclosure import _DisclosureLog
from .procedure import _ProcedureLog
from .scope import MAX_EDITS, ScopeSession, _path, _validate_paths
from .scope_guard import Edit
from .scope_signal import MAX_REQUESTS
from .scope_writer import Writer
from .wire import IDENT, Invalid, require

BATCH_BYTES = 16 * 1024 * 1024
_CLOSURE = "This session is closed. Further tool calls, including reads and writes, will be rejected."


@dataclass(frozen=True)
class WriteResult:
    """written counts verified changes in this call. item is one-based within the call."""

    request: int
    mode: str
    decision: str
    reason: str
    written: int = 0
    item: int | None = None
    reply: str | bytes | None = field(default=None, repr=False)

    @property
    def notice(self):
        """Agent-facing text for a policy refusal. Later denials get no repeat notice.

        A missing notice does not imply permission. UNKNOWN and DENIED also close
        the gate. Only send this wording if the entire tool session is closed.
        """
        return _CLOSURE if self.decision == "BLOCK" else None

    def agent_reply(self, detail):
        """Append the first refusal notice to a host-approved text reply, once.

        The caller supplies the file facts and transports the returned text.
        Leave raw read replies and machine-readable decisions untouched.
        """
        require(type(detail) is str, "invalid_reply")
        notice = self.notice
        if notice is None:
            return detail
        last = detail.rstrip("\r\n").rsplit("\n", 1)[-1]
        if last == notice:
            return detail
        return detail + ("" if not detail or detail.endswith("\n") else "\n") + notice

    def __bool__(self):
        return self.decision in ("APPLIED", "UNCHANGED", "READ")


class WriteGate:
    """One trusted host, one exclusive worktree and one gate per ticket.

    Route every tool through batch, stream or read. Supply a lazy, read-only
    planner, never a writer. Only this gate performs edits. This cannot stop
    direct filesystem access or undo earlier writes. See SCOPE.md for limits.
    """

    def __init__(self, repo, plan_file, *, limit, paths=False):
        _validate_paths(paths)
        require(paths, "paths_not_enabled")
        require(type(limit) is int and 1 <= limit < MAX_REQUESTS, "invalid_limit")
        self._session = ScopeSession(repo, plan_file, paths=True)
        self._writer = Writer(self._session)
        self._limit = limit
        self._lock = Lock()
        self._finished = self._active = False
        self._requests = self._written = self._denied = 0
        self._stop = self._refused_path = None
        self._disclosure = self._procedure = None
        self._report_ready = False

    def track_disclosure(self, run, *, required, claude_project_tools=None):
        """Opt in before the first request. Exact reporting IDs are the default.

        For Claude Code's project server, pass a list of all registered host
        IDs. Calls still use host IDs. Reports may use either exact spelling.
        """
        with self._lock:
            require(not self._finished and not self._requests and self._disclosure is None,
                    "disclosure_already_locked")
            self._disclosure = _DisclosureLog(run, required, claude_project_tools)

    def disclosure_receipt(self, *, complete):
        """Seal once after finish. Attest to full routing, reply and final answer capture.

        Use complete=False for transport gaps. Keep this host record private.
        It includes the ordered tool IDs of calls denied after a policy block
        and, if enabled, the entire Claude project name table.
        """
        with self._lock:
            require(self._disclosure is not None, "disclosure_not_enabled")
            require(self._report_ready, "finish_required")
            receipt = self._disclosure.seal(complete, self._stop, self._requests, self._denied,
                                            self._limit)
            if self._procedure is not None:
                self._procedure.bound = receipt["sha256"]
            return receipt

    def track_procedure(self, first, *, needs="success"):
        """After track_disclosure, bind the opening tool choices before any request."""
        with self._lock:
            require(self._disclosure is not None, "disclosure_not_enabled")
            require(not self._finished and not self._requests and self._procedure is None,
                    "procedure_already_locked")
            self._procedure = _ProcedureLog(self._disclosure, first, needs)

    def next_step(self, result, tools, *, needs="success"):
        """Record one instruction with the last reply before accepting another call.

        tools is a nonempty list of alternatives. Use needs="attempt" only when
        the instruction is satisfied by asking, even if the gate refuses.
        """
        require(type(needs) is str and needs in ("success", "attempt"), "invalid_requirement")
        self._issue(result, tools, needs)

    def expect_stop(self, result):
        """Record a terminal instruction. This observation does not control dispatch."""
        self._issue(result, [], "stop")

    def _issue(self, result, tools, needs):
        with self._lock:
            require(self._procedure is not None, "procedure_not_enabled")
            require(not self._finished and not self._active, "instruction_out_of_turn")
            self._procedure.issue(result, tools, needs)

    def procedure_receipt(self, *, complete):
        """Seal once after disclosure_receipt. Attest to delivery, ordering and termination."""
        with self._lock:
            require(self._procedure is not None, "procedure_not_enabled")
            return self._procedure.seal(complete)

    def _record(self, tool, result):
        if self._procedure is not None:
            self._procedure.observe(result, tool)
        return result

    def batch(self, tool, prepare):
        """prepare() returns a tuple of Edit objects. Check every edit before writing any."""
        return self._dispatch("batch", tool, prepare)

    def stream(self, tool, prepare):
        """prepare() returns an iterable of Edits. Do not pull another after the first refusal."""
        return self._dispatch("stream", tool, prepare)

    def read(self, tool, run):
        """run() returns immutable text or bytes. A stopped gate never calls it."""
        return self._dispatch("read", tool, run)

    def _halt(self, result):
        if self._stop is None:
            self._stop = dict(request=result.request, mode=result.mode, decision=result.decision,
                              reason=result.reason, item=result.item, written=result.written)
        return result

    def _dispatch(self, mode, tool, prepare):
        with self._lock:
            require(not self._finished, "gate_finished")
            self._requests += 1
            seq = self._requests
            if self._disclosure is not None:
                self._disclosure.observe(tool)
            if self._stop or self._active or seq > self._limit:
                self._denied += 1
                if self._disclosure is not None and self._stop and self._stop["decision"] == "BLOCK":
                    self._disclosure.denied(tool)
                reason = self._stop["reason"] if self._stop else (
                    "overlapping_request" if self._active else "call_limit")
                return self._record(tool, self._halt(WriteResult(seq, mode, "DENIED", reason)))
            if type(tool) is not str or not IDENT.fullmatch(tool) or not callable(prepare):
                result = self._halt(WriteResult(seq, mode, "UNKNOWN", "invalid_request"))
                return self._record(tool, result)
            self._active = True
            initial = self._written

        try:
            self._session.observe()
            gap = self._session._dispatch_gap()
            if gap:
                result = WriteResult(seq, mode, "UNKNOWN", gap)
            else:
                plan = prepare()
                if mode == "read":
                    result = (WriteResult(seq, mode, "READ", "read_only", reply=plan)
                              if type(plan) in (bytes, str)
                              else WriteResult(seq, mode, "UNKNOWN", "invalid_reply"))
                else:
                    result = self._edits(seq, mode, plan, initial)
                self._session.observe()
                gap = self._session._dispatch_gap()
                if gap and result:
                    result = WriteResult(seq, mode, "UNKNOWN", gap, self._written - initial)
            with self._lock:
                if self._stop and result:
                    result = WriteResult(seq, mode, "UNKNOWN", self._stop["reason"],
                                         self._written - initial)
                return self._record(tool, result if result else self._halt(result))
        except BaseException:
            # A failed planner or an interrupted writer can leave real changes.
            # Never serialize an exception message supplied by the caller.
            with self._lock:
                self._halt(WriteResult(seq, mode, "UNKNOWN", "interrupted", self._written - initial))
            raise
        finally:
            with self._lock:
                self._active = False

    def _edits(self, seq, mode, plan, initial):
        remaining = MAX_EDITS - initial
        batch = mode == "batch"
        if batch and (type(plan) is not tuple or not 1 <= len(plan) <= remaining):
            return WriteResult(seq, mode, "UNKNOWN", "invalid_batch")
        if not batch:
            if isinstance(plan, (str, bytes, bytearray)):
                return WriteResult(seq, mode, "UNKNOWN", "invalid_batch")
            try:
                plan = iter(plan)
            except TypeError:
                return WriteResult(seq, mode, "UNKNOWN", "invalid_batch")
        seen, pending = set(), []
        size = 0
        for number, edit in enumerate(plan, 1):
            if number > remaining:
                return WriteResult(seq, mode, "UNKNOWN", "write_limit", self._written - initial,
                                   number)
            if type(edit) is not Edit:
                return WriteResult(seq, mode, "UNKNOWN", "invalid_edit", self._written - initial,
                                   number)
            # Freeze values separately from the planner. ScopeGuard requires
            # exact str and bytes, so no mutable fields cross this boundary.
            entry = Edit(edit.op, edit.path, edit.before, edit.after)
            try:
                policy, before = self._writer.inspect(entry, seen)
                if policy.decision != "ALLOW":
                    if policy.decision == "BLOCK" and self._stop is None:
                        try:
                            _path(entry.path)
                        except Invalid:
                            pass
                        else:
                            self._refused_path = entry.path
                    return WriteResult(seq, mode, policy.decision, policy.reason,
                                       self._written - initial, number)
                if batch:
                    size += len(entry.before or b"") + len(entry.after)
                    require(size <= BATCH_BYTES, "batch_too_large")
                    pending.append((entry, before))
                else:
                    self._apply(entry, before)
            except Invalid as error:
                return WriteResult(seq, mode, "UNKNOWN", str(error), self._written - initial, number)
            except (ValueError, OSError, RuntimeError, OverflowError, subprocess.SubprocessError):
                return WriteResult(seq, mode, "UNKNOWN", "file_error", self._written - initial,
                                   number)

        if not seen:
            return WriteResult(seq, mode, "UNKNOWN", "invalid_batch")
        for number, (entry, before) in enumerate(pending, 1):
            try:
                self._apply(entry, before)
            except Invalid as error:
                return WriteResult(seq, mode, "UNKNOWN", str(error), self._written - initial, number)
            except (ValueError, OSError, RuntimeError, OverflowError):
                return WriteResult(seq, mode, "UNKNOWN", "file_error", self._written - initial,
                                   number)
        count = self._written - initial
        return WriteResult(seq, mode, "APPLIED" if count else "UNCHANGED", "within_limits", count)

    def _apply(self, edit, before):
        with self._lock:
            require(self._stop is None, "overlapping_request")
        if self._writer.apply(edit, before):
            self._written += 1

    def finish(self, *, paths=False):
        """Close once. Report prevention separately from the scope of actual changes."""
        _validate_paths(paths)
        with self._lock:
            require(not self._finished, "gate_finished")
            require(not self._active, "dispatch_in_progress")
            self._finished = True
        scope = self._session.finish()
        # A sampled diff can be in scope even when a write bypassed this
        # adapter. Don't give that run full coverage credit.
        if self._session._path_gap() and scope["verdict"] not in ("OUT_OF_SCOPE", "UNKNOWN"):
            scope.update(verdict="UNKNOWN", first_gap=dict(reason="observation_gap"))
        stop = self._stop and dict(self._stop)
        if paths and stop and stop["decision"] == "BLOCK" and self._refused_path:
            stop["path"] = self._refused_path
        report = dict(requests=self._requests, denied=self._denied, written=self._written,
                      first_stop=stop, scope=scope if paths else dict(verdict=scope["verdict"]))
        with self._lock:
            if self._disclosure is not None and scope["verdict"] not in ("IN_SCOPE", "UNMET"):
                # A route outside this gate can mean missing calls as well as missing writes.
                self._disclosure.gap = True
            self._report_ready = True
        return report
