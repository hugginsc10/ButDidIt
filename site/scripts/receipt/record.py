"""Build the three public, synthetic chat prompts from the packaged Python checker."""

from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from butdidit.chat import _single, prompt
from butdidit.explain import report
from butdidit.wire import encode, seal


def sample(key, matches, complete):
    # Distinct, stable IDs for public examples. Actual chat searches use fresh IDs.
    context = dict(subject="repository", revision="snapshot-" + key,
                   run="one-receipt-" + key, scope="src", query="*.bak")
    plan = encode(dict(**context, schema="butdidit/1.1", task="scan", checks=[]))
    receipt_id = sha256(context["run"].encode("ascii")).hexdigest()[:32]
    event = dict(**context, seq=1, id=receipt_id, op="scan", matches=matches,
                 retry_of=None, complete=complete, error=None if complete else "access_denied")
    packet = _single(plan, seal(plan, [event]))
    rows = []
    for decision in ("approve", "withhold"):
        for count in (0, 1, None):
            answer = dict(subject=context["subject"], receipt_id=packet.receipt_id,
                          decision=decision, count=count)
            raw = encode(answer)
            result = packet.check(raw)
            rows.append(dict(answer=answer, claim=result["claim"], evidence=result["evidence"],
                             permission=result["permission"], note=report(result, raw, markdown=True)))
    return dict(key=key, plan=plan.decode(), events=packet.events.decode(), prompt=prompt(packet),
                matches=matches, complete=complete, rows=rows)


if __name__ == "__main__":
    print(json.dumps([sample("stopped", 0, False), sample("clean", 0, True),
                      sample("found", 1, True)], sort_keys=True))
