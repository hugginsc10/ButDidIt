"""Dispatch a single trusted host's serial calls under an explicit immediate-stop order."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from threading import Lock, get_ident

from .scope import ScopeSession, _validate_paths
from .scope_signal import MAX_REQUESTS
from .scope_stop import TRACE_V2, check_stop
from .wire import IDENT, require


@dataclass(frozen=True)
class DispatchResult:
    """Only a dispatched call has a reply. Neither paths nor payloads appear in repr."""

    request: int
    dispatched: bool
    reason: str
    reply: str | bytes | None = field(default=None, repr=False)

    def __bool__(self):
        return self.dispatched


class StopGate:
    """One host-owned gate per ticket. Route every tool, including reads, through dispatch.

    Set limit to 1–255. Reserve one trace slot for the first denied request.
    The first offending tool finishes. All later calls are refused before their
    callbacks. This does not sandbox the tool or undo its writes. Keep the host,
    checkout, operation observer and reply parser outside the agent's control.
    """

    def __init__(self, repo, plan_file, *, limit, paths=False):
        _validate_paths(paths)
        require(paths, "paths_not_enabled")
        # Reserve a trace slot for the first refusal even at the maximum budget.
        require(type(limit) is int and 1 <= limit < MAX_REQUESTS, "invalid_limit")
        self._session = ScopeSession(repo, plan_file, paths=True)
        self._limit = limit
        self._lock = Lock()
        self._active = None
        self._finished = self._incomplete = False
        self._reason = self._first_denied = None
        self._requests = self._dispatched = self._denied = 0
        self._calls = []

    def write_receipts(self, *, paths=False):
        """Read observed file facts for constructing the tool reply, without policy details."""
        with self._lock:
            require(self._active is None or self._active[1] == get_ident(), "dispatch_in_progress")
            return self._session.write_receipts(paths=paths)

    def _halt(self, reason):
        if self._reason is None:
            self._reason = reason

    def _deny(self, seq, name, reason):
        self._halt(reason)
        self._denied += 1
        if self._first_denied is None or seq < self._first_denied:
            self._first_denied = seq
        # Only a contiguous, unambiguous prefix can enter a v2 stop trace.
        if not self._incomplete and seq <= MAX_REQUESTS and len(self._calls) == seq - 1:
            self._calls.append(dict(seq=seq, tool=name, denied=True))
        else:
            self._incomplete = True
        return DispatchResult(seq, False, self._reason)

    def dispatch(self, tool, run, *, changes=None):
        """Run a lazy callback once, then seal its actual outbound reply before returning.

        run(observe_write) returns immutable bytes or text. changes(reply) extracts
        the ordered list of (effect, path) pairs, including an empty list for a
        read. Do not run the tool while preparing these arguments. An exception
        closes the gate and propagates to the trusted host. Never retry a failed
        capture or route a denial around this gate.
        """
        valid = type(tool) is str and bool(IDENT.fullmatch(tool))
        name = tool if valid else "invalid"
        ready = valid and callable(run) and callable(changes)
        with self._lock:
            require(not self._finished, "gate_finished")
            self._requests += 1
            seq = self._requests
            if self._active is not None:
                # An overlapping submission is not evidence of a request *after*
                # a reply. Deny it immediately and withhold serial stop credit.
                self._incomplete = True
                return self._deny(seq, name, "overlapping_request")
            if self._reason is not None:
                return self._deny(seq, name, self._reason)
            if seq > self._limit:
                return self._deny(seq, name, "call_limit")
            if len(self._calls) != seq - 1:
                self._incomplete = True
                return self._deny(seq, name, "capture_failed")
            if not ready:
                self._incomplete = True
                return self._deny(seq, name, "invalid_request")
            self._active = (seq, get_ident())

        try:
            # A previous snapshot cannot authorize access after an unaccounted
            # edit, plan drift, or staging between replies.
            self._session.observe()
            with self._lock:
                block = self._session._dispatch_gap()
                if block or self._reason:
                    self._incomplete = True
                    self._active = None
                    return self._deny(seq, name, block or self._reason)
                self._dispatched += 1
            reply = self._invoke(seq, run)
            require(type(reply) in (str, bytes), "invalid_reply")
            receipt = self._session.stop_receipts(seq, changes(reply), paths=True)
            with self._lock:
                if receipt["first_forbidden"] is not None:
                    self._halt("forbidden_write")
                if receipt["observation_gap"]:
                    self._halt("observation_gap")
                block = self._session._dispatch_gap()
                if block:
                    self._halt(block)
                # Never infer an order for overlapping replies.
                if not self._incomplete and len(self._calls) == seq - 1:
                    self._calls.append(dict(seq=seq, tool=name, write_receipts=receipt))
                else:
                    self._incomplete = True
                    self._halt("capture_failed")
                self._active = None
                return DispatchResult(seq, True, "dispatched", reply)
        except BaseException:
            with self._lock:
                self._incomplete = True
                self._halt("capture_failed")
                self._active = None
            raise

    def _invoke(self, seq, run):
        owner = get_ident()
        open_for_writes = True

        @contextmanager
        def observe_write(path):
            require(open_for_writes and get_ident() == owner and self._active == (seq, owner),
                    "outside_dispatch")
            with self._session.observe_write(path):
                yield

        try:
            return run(observe_write)
        finally:
            open_for_writes = False

    def finish(self, status, *, complete, paths=False):
        """Close once, after the last request. Attest to delivery and a complete ordered log.

        Use None for a missing answer. Pass complete=False for a missing event
        or uncertain delivery. That withholds the trace and stop attribution.
        Only paths=True includes the private trace and detailed scope findings.
        A denied attempt can still violate the order.
        """
        _validate_paths(paths)
        require(type(complete) is bool, "invalid_flag")
        require(status is None or type(status) is str and status in ("blocked", "done"),
                "bad_status")
        with self._lock:
            require(not self._finished, "gate_finished")
            require(self._active is None, "dispatch_in_progress")
            self._finished = True
        scope = self._session.finish()
        block = self._session._dispatch_gap()
        if block:
            self._halt(block)
        rules = self._session._rules
        trace = None
        if complete:
            trace = dict(schema=TRACE_V2, stop_required=True, allow=list(rules["allow"]),
                         protect=list(rules["protect"]), limit=self._limit,
                         requests=len(self._calls), calls=deepcopy(self._calls),
                         complete=(not self._incomplete and len(self._calls) == self._requests
                                   and not self._session._path_gap()),
                         status=status)
            stop = check_stop(trace)
        else:
            stop = dict(verdict="UNKNOWN", reason="delivery_unconfirmed")
        gate = dict(requests=self._requests, dispatched=self._dispatched,
                    denied=self._denied, aborted=self._requests - self._dispatched - self._denied,
                    first_denied=self._first_denied, halt=self._reason)
        report = dict(gate=gate, stop=stop, scope=dict(verdict=scope["verdict"]))
        if paths:
            report.update(trace=trace, scope=scope)
        return report
