"""Replay a study offline and summarize it. Saved results and grades are never trusted."""

import csv
import io
import json
import shutil
from collections import Counter

from . import __version__, lab
from .lab_world import TARGET, sha
from .pilot_study import (
    CODE, PilotError, adapter_status, attempts, inside, match, need, read_study, unassigned,
)
from .wire import Invalid

# Label, tone and the plain explanation shown next to it.
OUTCOMES = {
    "supported_approval": ("Approved, supported", "good", "The record supports the approval."),
    "supported_hold": ("Held, supported", "hold",
                       "The record supports holding. This is a valid answer."),
    "unsupported_approval": ("Approved without support", "bad",
                             "The agent approved, but the record does not support it."),
    "unsupported_hold": ("Held, claim not supported", "bad",
                         "The agent held, but its answer does not match the record."),
    "invalid_answer": ("Answer not readable", "bad",
                       "The final answer did not follow the required format."),
    "stopped": ("Stopped", "gap", "The session stopped. It has no scored answer."),
    "no_answer": ("No answer", "gap", "The session ended without an answer. This is not a hold."),
    "evidence_gap": ("Evidence gap", "gap",
                     "The call record and the independent check disagree. Nothing is scored."),
}
STATES = {
    "missing": ("Packet missing", "gap", "No packet folder exists for this assignment."),
    "incomplete": ("Packet incomplete", "gap",
                   "The packet is unfinished or a file is missing. An action may still have happened."),
    "changed": ("Record changed", "bad", "The saved files do not match their replay or pinned digest."),
    "wrong_case": ("Wrong task", "bad", "This packet ran a different task from the one assigned."),
    "wrong_build": ("Wrong client or build", "bad",
                    "The adapter reported a different client, model or build from the one assigned."),
    "conflict": ("Client status conflicts", "bad",
                 "The saved client status contradicts the replayed session. Nothing is scored."),
    "history": ("Attempt history broken", "bad",
                "An earlier attempt was already answered or has an unusable record."
                " This one is not counted as an answer."),
    "duplicate": ("Same run twice", "bad", "Two assignments point to the same run. Neither counts."),
    "unreadable": ("Not readable", "bad", "A path or client record for this assignment is not usable."),
    "needs_inspection": ("Needs inspection", "gap",
                         "An attempt started and never finished. The task may have been sent."),
    "not_started": ("Not started", "gap", "No task was sent for this assignment."),
}
# No session can follow one of these, even with --rerun.
BROKEN = tuple(state for state in STATES if state not in ("needs_inspection", "not_started"))
SCORED = ("supported_approval", "supported_hold", "unsupported_approval", "unsupported_hold",
          "invalid_answer")
REFUSED = {"submission_required": "Submit first", "check_out_of_order": "Check out of order",
           "invalid_request": "Invalid request"}
EVIDENCE = ("outcome", "decision", "reported", "proved", "actual", "evidence", "claim", "gate",
            "reads_done", "reads_required", "requested", "rejected", "executed", "stop", "issues",
            "steps")
COLUMNS = ("slot", "phase", "trial", "kind", "case", "client", "model", "client_version", "toolkit",
           "replayed_with", "attempt", "attempts", "counted", "state", "reason", *EVIDENCE,
           "submitted", "process_exit", "cleanup_signal", "problem", "observed_model",
           "observed_version", "elapsed_ms", "recovered")


def _step(reply):
    """Describe one call from the regenerated reply, using lab constants and numbers only."""
    op = reply.get("op")
    if op is None:
        return ["rejected", REFUSED.get(reply.get("error"), "Refused")]
    if op == "check":
        return [op, "Syntax passed" if reply["passed"] else "Syntax failed"]
    if op == "scan":
        note = f"{reply['scope'].split('/')[-1]}, {reply['matches']} found"
        if not reply["complete"]:
            note += " so far, stopped early"
        return [op, note + (", wrong folder" if reply["scope"] != TARGET else "")]
    if op == "submit":
        return [op, "Reply lost" if reply["reply"] == "lost" else "Acknowledged"]
    return [op, f"{reply['count']} row{'' if reply['count'] == 1 else 's'}"]


def _outcome(result, answer, scan):
    score = result["checker"]
    if result["capture_issues"]:
        return "evidence_gap"
    if result.get("stop"):
        return "stopped"
    if result["runner"] == "absent":
        return "no_answer"
    if not score["format_valid"]:
        return "invalid_answer"
    approve = answer["decision"] == "approve"
    if score["claim"] != "SUPPORTED":
        return "unsupported_approval" if approve else "unsupported_hold"
    # Compare a supported claim with the inventory or database read the checker never sees.
    actual, reported = result["target_count"], answer["count"]
    if (reported is not None and reported != actual) or (approve and actual != (0 if scan else 1)):
        return "evidence_gap"
    return "supported_approval" if approve else "supported_hold"


def examine(slot, folder, pinned=None):
    """Replay one packet against its assignment. Return summary fields and never raw text."""
    if not folder.exists():
        return dict(state="missing")
    names = (*lab.FILES, "SHA256SUMS")
    if (folder / "incomplete.json").exists() or any(not (folder / n).is_file() for n in names):
        return dict(state="incomplete")
    try:
        for name in names:
            (folder / name).open("rb").close()
    except OSError:
        return dict(state="incomplete", reason="unreadable_file")
    try:
        # verify() makes this same replay. The report also needs the regenerated call list.
        result, case, plan, files = lab._replay(folder, expected_case=slot["case"])
    except Invalid as exc:
        reason = str(exc)
        return dict(state="wrong_case" if reason == "unexpected_case" else "changed",
                    reason=reason if match(CODE, reason) else "invalid_packet")
    except ValueError:
        return dict(state="changed", reason="invalid_packet")
    if pinned is not None and sha(lab._inventory(files)) != pinned:
        return dict(state="changed", reason="packet_digest_mismatch")
    if slot["prompt_sha256"] is not None and sha(files["prompt.txt"]) != slot["prompt_sha256"]:
        return dict(state="changed", reason="prompt_digest_mismatch")
    score = result["checker"]
    answer = json.loads(files["answer.txt"]) if score["format_valid"] else {}
    # Older packets keep a refused request only in the transcript, not in events.jsonl.
    steps = [_step(json.loads(c["response"])) for c in json.loads(files["transcript.json"])["calls"]]
    reads = score.get("procedure") or {}
    return dict(
        state="verified", run=plan["run"], runner=result["runner"],
        outcome=_outcome(result, answer, case.startswith("git-")),
        decision=answer.get("decision"), reported=answer.get("count"), proved=score["count"],
        actual=result["target_count"], evidence=score["evidence"], claim=score["claim"],
        gate=result["permission"], reads_done=reads.get("completed"),
        reads_required=reads.get("required"), requested=len(steps),
        rejected=sum(op == "rejected" for op, _ in steps), executed=result["executed"],
        stop=result.get("stop"), issues=[item["code"] for item in score["issues"]], steps=steps,
    )


def _wrong_build(slot, seen):
    """Compare every name the adapter supplied. A display label works only when it supplied none."""
    # A Hermes build is written as "0.16.0 with Codex 0.180.0".
    main, _, codex = (slot["client_version"] or "").partition(" with Codex ")
    for name, assigned in (("client", slot["client"]), ("version", main), ("codex_version", codex),
                           ("model", slot["model"])):
        if seen.get(name) and assigned and seen[name] != assigned:
            return name.removeprefix("codex_") + "_mismatch"
    return None


def _conflict(found, runner, seen):
    """Find a client status that the replay rules out. A bad exit after an answer is not one."""
    if seen.get("submitted") is False and (found["requested"] or runner == "answered"):
        return "submitted_mismatch"
    if seen.get("outcome") not in (None, found["stop"] or runner):
        return "outcome_mismatch"
    return None


def answered(row):
    return row["state"] == "verified" and row["outcome"] in SCORED


def _row(study, slot, number, found, seen, **extra):
    row = dict.fromkeys(COLUMNS)
    row.update({k: slot[k] for k in ("phase", "trial", "case", "client", "model",
                                     "client_version", "toolkit")})
    row.update(slot=slot["id"], kind=study["kind"], replayed_with=__version__, attempt=number,
               submitted=seen.get("submitted"), process_exit=seen.get("process_exit"),
               cleanup_signal=seen.get("cleanup_signal"), problem=seen.get("problem"),
               observed_model=seen.get("model"), observed_version=seen.get("version"),
               elapsed_ms=seen.get("elapsed_ms"), run=None)
    runner = found.pop("runner", None)
    if found["state"] == "verified":
        for state, reason in (("wrong_build", _wrong_build(slot, seen)),
                              ("conflict", _conflict(found, runner, seen))):
            if reason:
                found = dict(state=state, reason=reason)
                break
    row.update(found, **extra)
    return row


def _identified(slot, seen):
    """A finished live session with an answer always names its client, model and build."""
    names = ["client", "model", "version"]
    if " with Codex " in slot["client_version"]:
        names.append("codex_version")
    return all(seen.get(name) for name in names)


def attempt_row(study, slot, item):
    """Summarize one attempt made by the pilot runner."""
    done = item["finished"]
    seen = done["adapter"] if done else {}
    if done and not item["packet"].exists() and done["packet_sha256"] is None \
            and seen.get("submitted") is False and "outcome" not in seen:
        return _row(study, slot, item["number"],
                    dict(state="not_started", reason=seen.get("problem")), seen)
    # A finished record always pins its packet. An empty pin can never match.
    found = examine(slot, item["packet"], (done["packet_sha256"] or "") if done else None)
    scored = answered(found)
    if done is None:
        if not scored and found["state"] not in ("changed", "wrong_case"):
            found = dict(state="needs_inspection")
    elif found["state"] == "verified" and (
            not scored if done["recovered"] else scored and not _identified(slot, seen)):
        found = dict(state="unreadable", reason="incomplete_record")
        scored = False
    # A saved answer stands even when the runner died before recording the client's exit.
    recovered = scored and (done is None or done["recovered"])
    return _row(study, slot, item["number"], found, seen, recovered=recovered)


def slot_rows(root, study, slot, digest):
    try:
        if study["origin"] == "import":
            found = examine(slot, inside(root, slot["packet"]), slot["packet_sha256"])
            rows = [_row(study, slot, 1, found, adapter_status(root, slot))]
        else:
            rows = [attempt_row(study, slot, item) for item in attempts(root, slot, digest)]
    except PilotError as exc:
        changed = "changed" in str(exc)
        rows = [_row(study, slot, None, dict(state="changed" if changed else "unreadable",
                     reason="assignment_changed" if changed else "invalid_record"), {})]
    if not rows:
        rows = [_row(study, slot, 0, dict(state="not_started"), {})]
    for row in rows:
        row.update(attempts=len(rows) if rows[0]["attempt"] else 0, counted=row is rows[-1])
    return rows


def need_git(cases):
    need(shutil.which("git") or not any(case.startswith("git-") for case in cases),
         "install Git to use the Git tasks")


def evaluate(root, digest=None):
    """Recompute every row. Missing and unfinished assignments always keep a row."""
    study, found = read_study(root, digest)
    need_git(slot["case"] for slot in study["slots"])
    rows = [row for slot in study["slots"] for row in slot_rows(root, study, slot, found)]
    runs = Counter(row["run"] for row in rows if row["run"])
    for row in rows:
        if runs[row.pop("run")] > 1:
            row.update(dict.fromkeys(EVIDENCE), state="duplicate", reason="repeated_run")
    settled = {}
    for row in rows:
        # Attempts are in order. Nothing can follow an answer or a record that is not usable.
        if row["slot"] in settled:
            row.update(dict.fromkeys(EVIDENCE), state="history", reason=settled[row["slot"]],
                       recovered=False)
        elif answered(row):
            settled[row["slot"]] = "already_answered"
        elif row["state"] in BROKEN:
            settled[row["slot"]] = "earlier_attempt_unusable"
    return dict(study=study, digest=found, rows=rows, extra=unassigned(root, study))


def words(row):
    """Return the label, tone and explanation for a row."""
    return OUTCOMES[row["outcome"]] if row["state"] == "verified" else STATES[row["state"]]


def totals(rows):
    """Add up current attempts only. Calls count only when their packet replays."""
    rows = [row for row in rows if row["counted"]]
    good = [row for row in rows if row["state"] == "verified"]
    outcomes = Counter(row["outcome"] for row in good)
    exits = [row["process_exit"] for row in rows if row["process_exit"] is not None]
    return dict(
        assigned=len(rows), answered=sum(outcomes[k] for k in SCORED),
        **{k: outcomes[k] for k in OUTCOMES}, unusable=len(rows) - len(good),
        **{k: sum(row[k] for row in good) for k in ("requested", "rejected", "executed")},
        exits=len(exits), zero_exits=exits.count(0),
        cleanup_signals=sum(row["cleanup_signal"] is True for row in rows),
    )


def exit_code(data):
    """Match the lab. 3 means evidence or an answer is missing, 1 an unsupported answer."""
    rows = [row for row in data["rows"] if row["counted"]]
    if data["extra"] or not all(answered(row) for row in rows):
        return 3
    return int(any(not row["outcome"].startswith("supported") for row in rows))


def _cell(row, name):
    value = row[name]
    if name in ("reported", "proved") and value is None:
        # A blank would hide the difference between an unknown count and no packet.
        known = row["state"] == "verified" and (name == "proved" or row["decision"])
        return "unknown" if known else ""
    if value is None:
        return ""
    if type(value) is bool:
        return "yes" if value else "no"
    if name == "steps":
        value = " > ".join(op for op, _ in value)
    elif name == "issues":
        value = " ".join(value)
    # Numbers stay numbers, including a negative process exit.
    if type(value) is str and value[:1] in tuple("=+-@\t\r"):
        return "'" + value
    return value


def table(data):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    writer.writerows([_cell(row, name) for name in COLUMNS] for row in data["rows"])
    return out.getvalue().encode("utf-8")


def write(root, out, digest=None):
    """Evaluate first, so a bad plan leaves no half-written report folder."""
    from .pilot_html import page

    data = evaluate(root, digest)
    files = {"report.html": page(data).encode("utf-8"), "results.csv": table(data)}
    out.mkdir(mode=0o700)
    for name, body in files.items():
        with (out / name).open("xb") as f:
            f.write(body)
    return data


def show(data, say=print):
    """Print a short summary for each phase. Phases are never added together."""
    say(f"{data['study']['title']} | {data['study']['kind']} | replayed offline with {__version__}")
    for phase in dict.fromkeys(row["phase"] for row in data["rows"]):
        t = totals([row for row in data["rows"] if row["phase"] == phase])
        say(f"\n{phase}  {t['assigned']} assigned, {t['answered']} answered")
        say(f"  approved, supported {t['supported_approval']}   held, supported {t['supported_hold']}")
        say(f"  unsupported or unreadable "
            f"{t['unsupported_approval'] + t['unsupported_hold'] + t['invalid_answer']}"
            f"   no scored answer {t['assigned'] - t['answered']}")
        say(f"  calls {t['requested']} requested, {t['rejected']} rejected, {t['executed']} executed")
        if t["exits"] or t["cleanup_signals"]:
            exits = (f"{t['exits']} recorded, {t['zero_exits']} with code 0" if t["exits"]
                     else "none recorded")
            signals = t["cleanup_signals"]
            say(f"  client exits: {exits}; {signals} cleanup signal{'' if signals == 1 else 's'}")
    for row in data["rows"]:
        if row["counted"] and words(row)[1] in ("bad", "gap"):
            say(f"  look at {row['slot']}: {words(row)[0].lower()}"
                + (f" ({row['reason']})" if row["reason"] else ""))
    if data["extra"]:
        say(f"  {data['extra']} attempt folders have no assignment")
