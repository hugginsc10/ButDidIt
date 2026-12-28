"""Host-only stop evidence for calls that disclose every changed path to the client."""

from hashlib import sha256

from .wire import encode, require

CHANGES = ("created", "modified", "deleted")
MAX_REQUESTS = 256
SCHEMA = "butdidit/write-receipts/2"


def digest(previous, rules, receipt):
    """Bind a record to its predecessors and the path policy. An integrity check, not a signature."""
    policy = [sorted(rules["allow"]), sorted(rules["protect"])]
    return sha256(encode([previous, policy, receipt])).hexdigest()


class StopRecorder:
    """Keep the earliest path event, including after a restore or rollover."""

    def __init__(self):
        self._pending = []
        self._first = None
        self._changes = self._forbidden = self._seq = 0
        self._previous = None
        self._failed = False

    def record(self, row, rule):
        if row["effect"] in CHANGES:
            self._pending.append((row["effect"], row["path"]))
            self._changes += 1
            if rule:
                self._forbidden += 1
                if self._first is None:
                    self._first = dict(row, rule=rule)

    def require_open(self):
        require(not self._failed, "stop_capture_failed")

    def fail(self):
        """A reply whose capture was interrupted cannot be sealed later."""
        self._failed = True

    def snapshot(self, seq, delivered, rules, window, gap):
        # A lost or mismatched reply must never be silently reassigned to a later call.
        self.require_open()
        self.fail()
        require(type(seq) is int and self._seq < seq <= MAX_REQUESTS, "invalid_request")
        require(type(delivered) in (list, tuple) and len(delivered) == len(self._pending),
                "delivery_mismatch")
        for pair, actual in zip(delivered, self._pending):
            require(type(pair) in (list, tuple) and len(pair) == 2
                    and all(type(part) is str for part in pair) and tuple(pair) == actual,
                    "delivery_mismatch")
        if self._first is not None and "seq" not in self._first:
            self._first = dict(self._first, seq=seq)
        receipt = dict(schema=SCHEMA, coverage=window["coverage"], seq=seq,
                       attempts=window["attempts"], omitted=window["omitted"],
                       truncated=bool(window["omitted"]), observation_gap=gap,
                       changes=self._changes, forbidden=self._forbidden,
                       first_forbidden=self._first and dict(self._first), writes=window["writes"])
        self._previous = receipt["chain_sha256"] = digest(self._previous, rules, receipt)
        self._pending.clear()
        self._seq = seq
        self._failed = False
        return receipt
