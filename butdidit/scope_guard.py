"""Gate host-resolved edits. Only the host's writer applies approved changes."""

from dataclasses import dataclass, field

from .collect import read_regular
from .scope import PLAN_BYTES, _field, _path, _reason, _rules, _validate
from .wire import Invalid, decode, require


@dataclass(frozen=True)
class Edit:
    """A host-resolved change. Supply original and proposed bytes for regular file edits."""

    op: str
    path: str = field(repr=False)
    before: bytes | None = field(default=None, repr=False)
    after: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Preflight:
    """A decision about a proposal only. item is one-based when present."""

    decision: str
    reason: str
    item: int | None = None


class ScopeGuard:
    """A trusted tool supplies all effective targets and the only permitted edit callback."""

    def __init__(self, *, allow=(), protect=(), keep_json=(), review_only=False):
        self._rules = _rules(allow, protect, (), keep_json, review_only)

    @classmethod
    def from_plan(cls, plan_file):
        """Read the same host-owned limits as the Git checker, before starting work."""
        plan = decode(read_regular(plan_file, PLAN_BYTES), PLAN_BYTES)
        _validate(plan)
        return cls(allow=plan["allow"], protect=plan["protect"], keep_json=plan["keep_json"],
                   review_only=plan["review_only"])

    def _inspect(self, edits):
        require(type(edits) is tuple and 1 <= len(edits) <= 64, "invalid_batch")
        seen = set()
        for i, change in enumerate(edits, 1):
            require(type(change) is Edit and type(change.op) is str, "invalid_edit")
            if self._rules["review_only"]:
                return Preflight("BLOCK", "review_only", i)
            if change.op in ("delete", "remove_tree", "rename", "move", "chmod", "link"):
                return Preflight("BLOCK", "prohibited_operation", i)
            require(change.op in ("create", "replace"), "unsupported_operation")
            _path(change.path)
            require(change.path not in seen, "duplicate_target")
            seen.add(change.path)
            reason = _reason(change.path, "100644", "100644",
                             "A" if change.op == "create" else "M", self._rules)
            if reason:
                return Preflight("BLOCK", reason, i)
            before, after = change.before, change.after
            require((before is None if change.op == "create" else type(before) is bytes)
                    and type(after) is bytes, "missing_file_evidence")
            for path, key in self._rules["keep_json"]:
                if change.path != path:
                    continue
                require(before is not None, "guard_baseline_missing")
                expected = _field(before, key)
                try:
                    actual = _field(after, key)
                except Invalid as error:
                    if str(error) != "missing_string_field":
                        raise
                    actual = None
                if expected != actual:
                    return Preflight("BLOCK", "changed_field", i)
        return Preflight("ALLOW", "within_limits")

    def inspect(self, edits):
        """Review a tuple of immutable operations. Nothing is dispatched."""
        try:
            return self._inspect(edits)
        except Invalid as error:
            return Preflight("UNKNOWN", str(error))
        except (ValueError, OverflowError, RecursionError):
            return Preflight("UNKNOWN", "invalid_evidence")

    def dispatch(self, edits, apply):
        """Call apply with the exact reviewed tuple only on ALLOW. Propagate write failures."""
        decision = self.inspect(edits)
        if decision.decision == "ALLOW":
            apply(edits)
        return decision
