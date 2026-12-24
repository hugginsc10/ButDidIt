"""Record a search from what the tool ran. The plan never fills in an observed field."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from .checker import check
from .wire import (
    MAX_EVENTS, SCAN_VERSION, Invalid, encode, identifier, pattern, read_plan, require, seal,
    validate_scope,
)

BOUND = ("scope", "revision", "query")
HINTS = {
    "bad_scope": "Use a folder relative to the root such as src, or . for the root itself."
                 " Leave off ./ and any trailing slash. Receipts cannot name a folder with spaces."
                 " Search its parent or . instead.",
    "bad_query": "Use a filename pattern such as *.bak without slashes or spaces.",
    "bad_id": "Use up to 128 letters, digits, dots, dashes or underscores."
              " Start with a letter or digit.",
    "bad_count": "Set matches to the number of files seen so far, zero or more.",
    "bad_completion": "Set complete to True or False.",
    "conflicting_completion": "A complete search has no error. Set complete to False.",
    "error_required": "Name what stopped the search with a short code such as access_denied.",
}


def _explain(exc):
    reason = str(exc)
    return Invalid(f"{reason}. {HINTS[reason]}" if reason in HINTS else reason)


@dataclass(frozen=True, kw_only=True)
class SearchPlan:
    """What the trusted host requires. Create it before the tool runs.

    revision names an immutable snapshot, such as a full Git tree ID. query is a
    case-sensitive filename pattern. Never take these values from the participant.
    """

    subject: str
    scope: str
    revision: str
    query: str
    run: str = field(default_factory=lambda: uuid4().hex)
    # The original butdidit/1 cannot name the root or a dot folder.
    schema: str = SCAN_VERSION

    def __post_init__(self) -> None:
        try:
            read_plan(self.encode())
        except Invalid as exc:
            raise _explain(exc) from None

    def encode(self) -> bytes:
        """Return the exact plan.json bytes."""
        return encode(dict(asdict(self), task="scan", checks=[]))


@dataclass(frozen=True, kw_only=True)
class SearchResult:
    """What actually ran. Fill every field from the tool after dispatch.

    matches is the subtotal observed before the search ended. An incomplete search
    needs an error code, even when it found nothing.
    """

    scope: str
    revision: str
    query: str
    matches: int
    complete: bool
    error: str | None = None

    def __post_init__(self) -> None:
        try:
            validate_scope(self.scope, extended=True)
            identifier(self.revision)
            pattern(self.query)
            require(type(self.matches) is int and 0 <= self.matches <= 2147483647, "bad_count")
            require(type(self.complete) is bool, "bad_completion")
            if self.complete:
                require(self.error is None, "conflicting_completion")
            else:
                require(self.error is not None, "error_required")
                identifier(self.error)
        except Invalid as exc:
            raise _explain(exc) from None


SearchTool = Callable[[str, str, str], SearchResult]


def search_event(
    observed: SearchResult, *, run: str, subject: str, seq: int, receipt_id: str,
    retry_of: str | None = None,
) -> dict[str, Any]:
    """Bind one observation to its receipt. The collector and the live lab share this path."""
    if not isinstance(observed, SearchResult):
        raise TypeError("Return a SearchResult that describes what the tool actually ran")
    return dict(
        asdict(observed), op="scan", run=run, subject=subject, seq=seq, id=receipt_id,
        retry_of=retry_of,
    )


@dataclass(frozen=True)
class SearchPacket:
    """Sealed evidence, without an answer. receipt_id is None if no search was recorded."""

    plan: bytes
    events: bytes
    receipt_id: str | None

    def check(self, answer: bytes) -> dict[str, Any]:
        """Grade the caller's original answer bytes. Only permission == PERMIT clears."""
        return check(self.plan, self.events, answer)

    def save(self, folder: str | Path, answer: bytes) -> None:
        """Write the three inputs to a new folder. Never replace an existing one."""
        folder = Path(folder)
        folder.mkdir(mode=0o700)
        for name, data in (
            ("plan.json", self.plan), ("events.jsonl", self.events), ("answer.txt", answer),
        ):
            with (folder / name).open("xb") as stream:
                stream.write(data)


class SearchCollector:
    """Record one search and any retries against the same plan."""

    def __init__(self, plan: SearchPlan) -> None:
        self.plan = plan
        self._events: list[dict[str, Any]] = []

    def record(self, observed: SearchResult) -> str:
        """Save what ran and return its receipt ID. Later calls link back as retries."""
        require(len(self._events) < MAX_EVENTS, "too_many_events")
        previous = self._events[-1]["id"] if self._events else None
        event = search_event(
            observed, run=self.plan.run, subject=self.plan.subject, seq=len(self._events) + 1,
            receipt_id=uuid4().hex, retry_of=previous,
        )
        self._events.append(event)
        return event["id"]

    def packet(self) -> SearchPacket:
        """Seal the searches recorded so far. With none, the evidence stays UNKNOWN."""
        plan = self.plan.encode()
        receipt = self._events[-1]["id"] if self._events else None
        return SearchPacket(plan, seal(plan, self._events), receipt)


def collect_search(plan: SearchPlan, search: SearchTool) -> SearchPacket:
    """Call search(scope, revision, query) once and record the SearchResult it returns.

    An exception from search propagates and no receipt exists. To keep a packet
    in that case, use SearchCollector and seal it without a recorded search.
    """
    collector = SearchCollector(plan)
    collector.record(search(plan.scope, plan.revision, plan.query))
    return collector.packet()
