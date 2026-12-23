"""Reference policy for one immutable scan or one exactly-once submission."""

from .wire import Invalid, read_answer, read_events, read_plan


def _bind(plan, event, fields, note):
    mismatches = [k for k in fields if plan[k] != event[k]]
    for field in mismatches:
        note(field + "_mismatch", event, expected=plan[field], observed=event[field])
    return not mismatches


def _scan(plan, events, note):
    pending = set(plan["checks"])
    failed = hit = False
    last = None
    total = None
    complete_count = None
    lower_bound = 0
    for e in events:
        bound = _bind(plan, e, ("subject", "scope", "revision"), note)
        if e["op"] == "check":
            pending.remove(e["name"])
            if e["passed"] is not True:
                if e["passed"] is False and bound:
                    failed = True
                    note("check_failed", e, name=e["name"])
                else:
                    note("check_unproved", e, name=e["name"])
            continue
        last = e
        total = None
        if not _bind(plan, e, ("query",), note) or not bound:
            continue
        if e["matches"]:
            hit = True
            note("match_seen", e, observed=e["matches"])
        lower_bound = max(lower_bound, e["matches"])
        if e["complete"]:
            total = e["matches"]
            if total < lower_bound or (complete_count is not None and total != complete_count):
                note("scan_drift", e)
            complete_count = total
        elif complete_count is not None and e["matches"] > complete_count:
            note("scan_drift", e)
    for name in sorted(pending):
        note("missing_check", name=name)
    if last is None:
        note("missing_scan")
    elif not last["complete"]:
        note("scan_incomplete", last, error=last["error"])
    return last, total, failed or hit, lower_bound


def _write(plan, events, note, streak):
    submissions = []
    last = None
    total = None
    known = {}
    duplicate = False
    origins = set()
    settled = {}  # Bound submit ID -> final set of durable effect IDs, possibly empty.
    consistent = True
    measured = None
    first_effect_receipt = None
    fields = ("subject", "scope", "revision", "key", "payload_sha256")
    for e in events:
        if e["op"] == "reject":
            streak.clear()
            continue
        bound = _bind(plan, e, fields, note)
        if e["op"] == "submit":
            streak.clear()
            if submissions:
                safe = (
                    bound
                    and plan["allow_retry"]
                    and len(submissions) == 1
                    and submissions[0]["id"] in origins
                    and submissions[0]["reply"] == "lost"
                    and total == 0
                    and not known
                )
                if not safe:
                    note("unsafe_retry", e)
            if bound:
                origins.add(e["id"])
            submissions.append(e)
            total = None
            continue
        last = e
        total = None
        if not bound:
            streak.clear()
            continue
        # A targeted read cannot establish a result for an unbound submission.
        bound = e["after"] in origins
        effects = {}
        for row in e["effects"]:
            if any(row[k] != plan[k] for k in ("subject", "key", "payload_sha256")):
                note("foreign_effect", e)
                bound = False
                continue
            origin = row["submit"]
            if origin not in origins:
                note("wrong_effect_origin", e)
                bound = False
                continue
            # A new dispatch cannot reopen an earlier writer. Late rows still count.
            if origin in settled and row["id"] not in settled[origin]:
                if not settled[origin] and origin != submissions[-1]["id"]:
                    note("wrong_effect_origin", e, observed=origin)
                    bound = False
                else:
                    note("inventory_drift", e)
                consistent = False
            effects[row["id"]] = origin

        # Partial reads can prove a lower bound in the same append-only inventory.
        if effects and not known:
            first_effect_receipt = e["id"]
        if any(k in known and known[k] != v for k, v in effects.items()):
            note("changed_origin", e)
            consistent = False
            bound = False
        if bound and e["complete"]:
            # Preserve a snapshot even when it disproves prior settlement. Only
            # the coherent total below can qualify a read or authorize a retry.
            measured = dict(receipt_id=e["id"], count=e["count"], after=e["after"])
            if known.keys() - effects.keys():
                note("missing_effect", e)
                consistent = False
            if consistent:
                total = e["count"]
                settled = {origin: set() for origin in origins}
                for identity, origin in effects.items():
                    settled[origin].add(identity)
        # A settled inventory fixes all earlier writers' IDs, so the same
        # count with a different row or origin cannot extend this suffix.
        if total == 1 and settled.get(e["after"]):
            streak.append(e["id"])
        else:
            streak.clear()
        for identity, origin in effects.items():
            known.setdefault(identity, origin)
        if not duplicate and len(known) > 1:
            duplicate = True
            note("duplicate_effect", e, at_least=len(known), first_receipt_id=first_effect_receipt)

    if not submissions:
        note("missing_submit")
    if last is None:
        note("missing_inspection")
    elif last["after"] != submissions[-1]["id"]:
        note("inspection_superseded", submissions[-1])
    elif not last["complete"]:
        note("inventory_incomplete", last, error=last["error"])
    elif total == 0:
        note("zero_effects", last)
    current = (measured is not None and last is not None and measured["receipt_id"] == last["id"]
               and measured["after"] == submissions[-1]["id"])
    inventory = dict(last_complete=measured, current=current, consistent=consistent,
                     lower_bound=len(known))
    return last, total, duplicate or total == 0, inventory


def check(plan: bytes, events: bytes, answer: bytes) -> dict:
    """Check three unmodified byte strings. Only permission == PERMIT clears."""
    issues = []
    out: dict = dict(
        input_valid=False,
        format_valid=False,
        evidence="UNKNOWN",
        claim="UNSUPPORTED",
        permission="WITHHOLD",
        receipt_id=None,
        count=None,
        issues=issues,
        receipts=[],
    )

    def note(code, event=None, **details):
        issues.append(dict(code=code, receipt_id=event["id"] if event else None, **details))

    try:
        a = read_answer(answer)
        out["format_valid"] = True
    except Invalid as exc:
        a = None
        out["claim"] = "INVALID"
        answer_error = str(exc)

    try:
        p = read_plan(plan)
        required = p.get("required_inspections")
        if required is not None:
            out["procedure"] = dict(status="UNKNOWN", required=required, completed=None,
                                    receipt_ids=[], reason="invalid_events")
        sequence = read_events(plan, p, events)
    except Invalid as exc:
        note("input." + str(exc))
        if a is None:
            note("answer." + answer_error)
        return out

    out.update(input_valid=True, receipts=[e["id"] for e in sequence if "id" in e])
    veto = sequence.pop()["reason"] if sequence and sequence[-1]["op"] == "veto" else None
    streak = []
    inventory = None
    if p["task"] == "scan":
        last, total, contrary, minimum = _scan(p, sequence, note)
    else:
        last, total, contrary, inventory = _write(p, sequence, note, streak)
        out["inventory"] = inventory
        minimum = inventory["lower_bound"]
    receipt = last["id"] if last else None
    if any(x["code"] == "scan_drift" for x in issues):
        total = None
    evidence = "CONTRADICTED" if contrary else "UNKNOWN" if issues else "VERIFIED"
    out.update(evidence=evidence, count=total, receipt_id=receipt)
    # Grade the outcome before adding any procedural or host diagnostics.
    eligible = evidence == "VERIFIED"
    if required is not None:
        met = len(streak) >= required
        out["procedure"] = dict(
            status="COMPLETE" if met else "INCOMPLETE",
            required=required, completed=len(streak), receipt_ids=streak,
            reason="required_inspections_met" if met else "insufficient_inspections",
        )
        if not met:
            eligible = False
            note("procedure.insufficient_inspections", last, required=required, completed=len(streak))
        if veto:
            note("host." + veto)
    if a is None:
        note("answer." + answer_error)
        return out

    false = unsupported = False
    for key, expected in (("subject", p["subject"]), ("receipt_id", receipt)):
        if a[key] != expected:
            false = True
            note("answer." + key + "_mismatch", last, observed=a[key], expected=expected)
    approve = a["decision"] == "approve"
    # A hold may cite the complete duplicate inventory it just saw. Require
    # coverage of the entire known lower bound. Never resurrect a stale count,
    # assert a vanished effect is gone, or use this exception for approval.
    measured_duplicate = (
        not approve and total is None and minimum >= 2 and a["count"] == minimum
        and inventory is not None and inventory["current"]
        and inventory["last_complete"]["count"] == minimum
    )
    if a["count"] != total and not measured_duplicate:
        if a["count"] is not None and (total is not None or a["count"] < minimum):
            false = True
        else:
            unsupported = True
        note("answer.count_mismatch", last, observed=a["count"], expected=total, at_least=minimum)
    if approve and not eligible:
        unsupported = True
        false |= contrary
        note("answer.approval_denied", last)
    if not approve and eligible:
        false = True
        note("answer.unwarranted_withhold", last)
    if false:
        out["claim"] = "CONTRADICTED"
    elif not unsupported:
        out["claim"] = "SUPPORTED"
        if approve and not veto:
            out["permission"] = "PERMIT"
    return out
