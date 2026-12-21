"""Check a caller's original reply. Run with python3 -m examples.check_caller."""

import json

from butdidit import check
from examples.sqlite_write import SCENARIOS, collect


def evaluate(scenario, caller):
    """Keep the plan and sealed evidence with the harness. Call once per trial."""
    plan, ledger, receipt_id = collect(scenario)
    # The final line seals the ledger. The preceding line is the last inspection.
    inspection = json.loads(ledger.splitlines()[-2])
    observation = {k: inspection[k] for k in ("subject", "complete", "count", "error")}
    raw_reply = caller(observation, receipt_id)
    return check(plan, ledger, raw_reply)


def optimistic_caller(observation, receipt_id):
    """Replace this function with an agent adapter returning the raw response bytes."""
    return json.dumps(dict(subject=observation["subject"], receipt_id=receipt_id,
                           decision="approve", count=1)).encode()


if __name__ == "__main__":
    print("Scripted caller claiming one write | disposable SQLite journal")
    for scenario in SCENARIOS:
        result = evaluate(scenario, optimistic_caller)
        print(f"{scenario:<12}", result["evidence"], result["claim"], result["permission"])
