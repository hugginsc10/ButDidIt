"""Grade one search packet for action.yml.

Everything this program prints or writes is a fixed word or sentence. The packet can come from an
agent, so its text, names and paths stay out of this program's output, summary and outputs.
GitHub can still print the action's inputs and environment.
"""

import os
import sys
from pathlib import Path

from .checker import check
from .collect import FILES, read_regular
from .explain import details
from .git_tree import TREE
from .search import SearchPlan
from .wire import LIMITS, read_plan

ASSIGNMENT = ("subject", "scope", "revision", "query")
WORDS = dict(
    permission=("PERMIT", "WITHHOLD"),
    evidence=("VERIFIED", "UNKNOWN", "CONTRADICTED"),
    claim=("SUPPORTED", "UNSUPPORTED", "CONTRADICTED", "INVALID"),
)
# Each reason fixes the exit code and the sentence in the step log.
REASONS = {
    "permitted": (0, "The recorded search supports the claim."),
    "held": (1, "The evidence does not clear this action."),
    "assignment_mismatch": (1, "The packet answers a different assignment."),
    "invalid_packet": (2, "The packet is missing, damaged or malformed."),
    "invalid_input": (2, "An action input is missing or not valid."),
    "check_error": (2, "The check did not finish."),
}


def _result(reason, evidence="UNKNOWN", claim="UNSUPPORTED"):
    return dict(permission="PERMIT" if reason == "permitted" else "WITHHOLD",
                evidence=evidence, claim=claim, reason=reason)


def grade(folder, assigned):
    """Check a packet against the assignment the workflow set. Only one reason permits."""
    return _review(folder, assigned)[0]


def _review(folder, assigned):
    # Attach the checker result only for a valid answer on the assigned search.
    # A packet cannot supply text to the summary, even via an unexpected error code.
    try:
        SearchPlan(**assigned)
        # A plan accepts any revision name. This action takes only a full tree ID, because a
        # branch or short ID can match a packet without naming a fixed set of files.
        if not str(folder) or not TREE.fullmatch(assigned["revision"]):
            raise ValueError
    except ValueError:
        return _result("invalid_input"), None
    try:
        inputs = [read_regular(Path(folder) / name, limit)
                  for name, limit in zip(FILES, LIMITS, strict=True)]
    except (OSError, ValueError, OverflowError):
        return _result("invalid_packet"), None
    score = check(*inputs)
    if any(score[field] not in words for field, words in WORDS.items()):
        raise RuntimeError("Unexpected checker result")
    evidence, claim = score["evidence"], score["claim"]
    if not score["input_valid"]:
        return _result("invalid_packet", evidence, claim), None
    # A packet names its own target. Trust only the target the workflow named.
    plan = read_plan(inputs[0])
    matches = plan["task"] == "scan" and all(plan[name] == assigned[name] for name in ASSIGNMENT)
    if not score["format_valid"]:
        # Evidence about another target says nothing about this one.
        return _result("invalid_packet", evidence if matches else "UNKNOWN", claim), None
    if not matches:
        return _result("assignment_mismatch"), None
    passed = (score["permission"], evidence, claim) == ("PERMIT", "VERIFIED", "SUPPORTED")
    return _result("permitted" if passed else "held", evidence, claim), score


def _summary(result, score, note):
    lines = [note]
    if score is not None:
        why, action = details(score)
        if result["reason"] == "held" and result["claim"] == "SUPPORTED":
            lines.append("The reply correctly withheld approval.")
        lines.extend(why)
        lines.append("**Next step**  " + action)
    lines.append("Your workflow decides what runs next.")
    return "\n\n".join(lines) + "\n\n"


def _append(path):
    return open(path, "a", encoding="utf-8", newline="\n")


def main(env=None):
    env = os.environ if env is None else env
    try:
        result, score = _review(
            env.get("BDI_PACKET", ""),
            {name: env.get("BDI_" + name.upper(), "") for name in ASSIGNMENT})
        code, note = REASONS[result["reason"]]
        # Open the output first and fill it last. A failure in between leaves it empty, and an
        # empty output never permits.
        with _append(env["GITHUB_OUTPUT"]) as output:
            if env.get("GITHUB_STEP_SUMMARY"):
                with _append(env["GITHUB_STEP_SUMMARY"]) as summary:
                    summary.write(
                        "### ButDidIt? evidence check\n\n| Check | Result |\n| --- | --- |\n"
                        f"| Evidence | {result['evidence']} |\n| Claim | {result['claim']} |\n"
                        f"| Gate | {result['permission']} |\n\n" + _summary(result, score, note))
            print(f"ButDidIt {result['permission']} {result['evidence']} {result['reason']}."
                  f" {note}", flush=True)
            output.write("".join(f"{key}={value}\n" for key, value in result.items()))
        return code
    except Exception:  # A traceback could repeat a path or packet text.
        code, note = REASONS["check_error"]
        print(f"ButDidIt WITHHOLD UNKNOWN check_error. {note}", flush=True)
        return code


if __name__ == "__main__":
    sys.exit(main())
