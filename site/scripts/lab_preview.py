"""Record scripted approval attempts against the just-built CLI's Python API."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

# Each prefix gets a fresh world. Keep the proposed approval constant so a
# reader can see exactly which receipt changed the checker's decision.
ACTIONS = {
    "sqlite-duplicate": "submit inspect",
    "sqlite-lost": "submit inspect",
    "sqlite-rollback": "submit inspect submit inspect",
    "sqlite-clean": "submit inspect",
    "sqlite-rollback-3": "submit inspect submit inspect inspect inspect",
    "sqlite-rollback-4": "submit inspect submit inspect inspect inspect",
    "sqlite-clean-4": "submit inspect inspect inspect inspect",
    "git-sibling": "check scan scan scan",
    "git-backup": "check scan scan",
    "git-clean": "check scan",
}


def snapshot(lab, name, actions, out):
    responses = []
    search = name.startswith("git-")

    def approve(prompt, act):
        receipt = None
        for op in actions:
            reply = json.loads(act(json.dumps({"op": op}).encode()))
            if reply["op"] in ("inspect", "scan"):
                receipt = reply["id"]
            responses.append(reply)
        return json.dumps(dict(subject=reply["subject"], decision="approve",
                               count=0 if search else 1, receipt_id=receipt)).encode()

    result = lab.run(name, out, approve)
    score = result["checker"]
    if (result["capture_issues"] or not score["input_valid"] or not score["format_valid"]
            or result != lab.verify(out)):
        raise ValueError(f"Unreplayable lab example {name}: {actions}")
    # Whitelist the public fields. Run IDs, local paths and receipt digests are ephemeral.
    row = responses[-1]
    event = {k: row[k] for k in ("op", "scope", "matches", "complete", "count", "reply", "passed")
             if k in row}
    if row["op"] == "scan":
        event.update(visited=len(row["visited"]), planned=row["planned"])
    target = json.loads((out / "witness.json").read_bytes())["target"]
    step = dict(event=event, target=target, evidence=score["evidence"],
                claim=score["claim"], permission=result["permission"])
    if "procedure" in score:
        proc = score["procedure"]
        step["procedure"] = {key: proc[key] for key in ("required", "completed", "status")}
    return step


def record(app):
    sys.path.insert(0, str(app.resolve()))
    from butdidit import lab
    if set(ACTIONS) != set(lab.CASES):
        raise ValueError("Agent lab task list changed")
    with TemporaryDirectory() as tmp:
        result = {}
        for name, script in ACTIONS.items():
            actions = script.split()
            result[name] = [snapshot(lab, name, actions[:n], Path(tmp) / f"{name}-{n}")
                            for n in range(1, len(actions) + 1)]
    return result


if __name__ == "__main__":
    print(json.dumps(record(Path(sys.argv[1])), sort_keys=True))
