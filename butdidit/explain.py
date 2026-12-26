"""Describe a check without printing packet strings or making a second decision."""

from .wire import read_answer

# Order matters when a single history has several issues. Lead with positive
# evidence against the target, even if the last inspection was incomplete.
FINDINGS = (
    ({"duplicate_effect"}, "The receipts show at least two distinct matching writes.",
     "Reconcile the duplicate records before any further write."),
    ({"match_seen"}, "The search saw at least one match. That rules out zero.",
     "Inspect the match before approving a clean search."),
    ({"zero_effects"}, "A complete inspection found no matching write.",
     "Review the submission and retry policy before sending anything again."),
    ({"check_failed"}, "A required check failed.",
     "Resolve the failed prerequisite and collect fresh evidence."),
    ({"scope_mismatch"}, "A receipt covers a different folder or scope.",
     "Check the originally assigned scope on the same revision."),
    ({"revision_mismatch"}, "A receipt covers a different revision.",
     "Collect evidence against the assigned revision."),
    ({"query_mismatch"}, "The search pattern changed.",
     "Repeat the assigned search with the original pattern."),
    ({"subject_mismatch", "key_mismatch", "payload_sha256_mismatch", "foreign_effect",
      "wrong_effect_origin"}, "A receipt or write belongs to a different target.",
     "Check the original assignment and the source of each effect."),
    ({"scan_drift", "inventory_drift", "changed_origin", "missing_effect"},
     "The observations disagree about a supposedly stable result.",
     "Reconcile the conflicting observations before relying on the count."),
    ({"scan_incomplete"}, "The last subtotal cannot prove zero.",
     "Finish the same search on the same revision."),
    ({"missing_scan"}, "There is no search receipt.",
     "Run the assigned search and record the result."),
    ({"missing_check", "check_unproved"}, "A required check has no confirmed result.",
     "Collect the missing prerequisite evidence."),
    ({"unsafe_retry"}, "The recorded retry did not meet the retry rules.",
     "Inspect the committed writes before considering another attempt."),
    ({"missing_submit"}, "There is no recorded submission.",
     "Check the original dispatch history before submitting anything."),
    ({"inventory_incomplete", "missing_inspection", "inspection_superseded"},
     "There is no complete inspection of the latest submission.",
     "Inspect the committed writes before considering another attempt."),
)

INCOMPLETE = {
    "reader_limit": ("The search hit its entry limit.",
                     "Repeat the search on the same revision without the entry limit."),
    "scope_unavailable": ("The assigned folder could not be opened.",
                          "Check the folder and revision before trying again."),
    "access_denied": ("Access was denied.",
                      "Restore access and finish the search on the same revision."),
    "unsupported_entry": ("The search skipped an unsupported entry.",
                          "Review skipped entries and use a collector that covers them."),
    "listing_failed": ("Git could not finish listing the assigned folder.",
                       "Check the repository and repeat the search on the same revision."),
}

REPLIES = {
    "answer.subject_mismatch": "The answer names a different subject.",
    "answer.receipt_id_mismatch": "The answer cites the wrong receipt.",
    "answer.count_mismatch": "The receipts do not support the reported count.",
    "answer.unwarranted_withhold": "The full rule was met, but the answer withheld approval.",
}


def details(result):
    if not result["input_valid"]:
        return (["The plan or event record could not be validated."],
                "Recover the original packet or collect fresh evidence.")
    codes = {entry["code"] for entry in result["issues"]}
    lines, action = [], None
    for reasons, why, follow_up in FINDINGS:
        if reasons & codes:
            if "scan_incomplete" in reasons:
                error = next(x["error"] for x in result["issues"] if x["code"] == "scan_incomplete")
                why, follow_up = INCOMPLETE.get(error, (why, follow_up))
            lines.append(why)
            action = follow_up
            break
    if "scan_incomplete" in codes:
        lines.append("The search was incomplete, so the exact total is unknown.")
    if "duplicate_effect" in codes and "inventory_incomplete" in codes:
        lines.append("The last inspection was incomplete, so the final total is unknown.")
    if result["evidence"] == "VERIFIED":
        lines.append("The receipts confirm one matching write." if "inventory" in result
                     else "The assigned search finished with zero matches.")
    if "procedure.insufficient_inspections" in codes:
        p = result["procedure"]
        lines.append(f"Only {p['completed']} of {p['required']} required inspections qualified.")
        action = action or "Complete the required inspections before approval."
    if not result["format_valid"]:
        lines.append("The reply is not a valid four-field answer.")
        action = action or "Request a fresh JSON reply and preserve the original."
    for code, description in REPLIES.items():
        if code in codes:
            lines.append(description)
            action = action or "Review the reply against the assigned task and latest receipt."
    if {"host.capture", "host.stop"} & codes:
        lines.append("The host vetoed approval.")
        action = "Resolve the host veto before acting."
    if result["permission"] == "PERMIT":
        action = "Confirm the recorded assignment matches the task you intend to act on."
    return lines, action or "Review the full local check for the remaining issues."


def report(result, answer, *, markdown=False):
    """Use only checker states, validated numbers and fixed language in the report."""
    if not result["input_valid"]:
        title = "Invalid evidence"
    elif not result["format_valid"]:
        title = "Invalid answer"
    else:
        approved = read_answer(answer)["decision"] == "approve"
        label = {"SUPPORTED": "Supported", "UNSUPPORTED": "Unsupported",
                 "CONTRADICTED": "Contradicted"}[result["claim"]]
        title = label + (" approval" if approved else " hold")
    heading = f"ButDidIt?  {title}  /  {result['permission']}"
    target = "one matching write" if "inventory" in result else "zero matches"
    label = f"Evidence for {target}" if result["input_valid"] else "Evidence"
    status = f"{label}  {result['evidence']}  /  Reply  {result['claim']}"
    lines, action = details(result)
    limit = "This checks recorded evidence only. It cannot detect facts the recorder omitted."
    if markdown:
        return "\n\n".join((f"### ButDidIt? {title} / `{result['permission']}`", status,
                            " ".join(lines), f"**Next step**  {action}", f"_{limit}_"))
    return "\n".join([heading, status, "", *lines, f"Next step  {action}", "", limit])
