"""The scan and audit commands. Both call the public collector."""

import errno
import os
import subprocess

from .audit import CONTROLS, audit_scanner
from .git_tree import git_environment, git_head, observed, scan
from .search import SearchCollector, SearchPlan, collect_search
from .wire import encode


def _inside(folder, repo):
    """Compare directories, not spellings. Case or Unicode form can differ for the same one."""
    for parent in folder.resolve().parents:
        try:
            if parent.samefile(repo):
                return True
        except (FileNotFoundError, NotADirectoryError):
            pass  # Keep climbing. Saving reports a missing parent outside the repository.
    return False


def run_scan(repo, scope, query, limit, folder):
    """Search HEAD, then test a scripted claim of zero against the receipt."""
    if not repo.is_dir():
        raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), str(repo))
    if folder is not None:
        if folder.exists() or folder.is_symlink():
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(folder))
        if _inside(folder, repo):
            raise ValueError("Choose an export folder outside the repository."
                             " A scan never writes to it. Another spelling of the same path or a"
                             " link into the repository counts as inside.")
    plan = SearchPlan(subject="repository", scope=scope, revision=git_head(repo), query=query)
    collector = SearchCollector(plan)
    event, read, paths, interrupted = None, None, [], False
    skipped = dict(symlinks=0, submodules=0, other=0)
    try:
        event, read, paths = scan(
            repo, git_environment(), plan.revision, scope, query, limit, skipped)
        collector.record(observed(event))
    except (KeyboardInterrupt, subprocess.TimeoutExpired):
        # The scan or even its receipt may already exist. Drop both and seal a fresh collector,
        # so the packet reports a missing scan. Never guess a subtotal.
        collector = SearchCollector(plan)
        event, read, paths, skipped, interrupted = None, None, [], None, True
    packet = collector.packet()
    claim = dict(subject=plan.subject, receipt_id=packet.receipt_id, decision="approve", count=0)
    answer = encode(claim)
    result = packet.check(answer)
    if folder is not None:
        packet.save(folder, answer)
    data = dict(
        source="HEAD", assigned=dict(scope=scope, revision=plan.revision, query=query),
        observed=event, files_read=read, skipped=skipped, paths=paths,
        interrupted=interrupted, claim=dict(claim, scripted=True), result=result,
    )
    if folder is not None:
        data["folder"] = str(folder)
    return data, int(result["permission"] != "PERMIT")


def print_scan(data):
    seen, result = data["observed"], data["result"]
    print("ButDidIt?   Committed files at HEAD only")
    print("Tree     ", data["assigned"]["revision"])
    if seen is None:
        print("Search    interrupted before it returned a receipt")
    else:
        print(f"Search    {seen['scope']} for {seen['query']}")
        end = "complete"
        if not seen["complete"]:
            # A skipped entry does not stop the listing. The rest was still read.
            stopped = seen["error"] != "unsupported_entry"
            end = ("stopped early, " if stopped else "incomplete, ") + seen["error"]
        print(f"Observed  {seen['matches']} found in {data['files_read']} files read, {end}")
        kinds = [f"{kind} {n}" for kind, n in data["skipped"].items() if n]
        if kinds:
            print(f"Skipped   {', '.join(kinds)} (never followed or searched)")
        for path in data["paths"][:10]:
            print("         ", ascii(path))
        if len(data["paths"]) > 10:
            print(f"          and {len(data['paths']) - 10} more. Use --json for all paths.")
    print("Claim     approve with zero matches (scripted by this command, no agent involved)")
    print(f"Verdict   {result['evidence']} {result['permission']}")
    if "folder" in data:
        print("Saved the plan, events and scripted answer in", data["folder"])


def run_audit(name):
    report = audit_scanner(CONTROLS[name] if name else collect_search)
    data = dict(report, scanner=name or "butdidit.collect_search", control=name is not None)
    return data, int(not report["passed"])


def print_audit(data):
    print("ButDidIt?   Does the receipt match what ran?")
    print("Scanner  ", data["scanner"] + (" (broken on purpose)" if data["control"] else ""))
    print("Nine real Git reads, six with an injected fault, and one raised error")
    print("Every claim of zero is scripted\n")
    for row in data["cases"]:
        print("ok  " if row["passed"] else "FAIL",
              f"{row['case']:<18} {row['evidence'] or 'no evidence':<13} {row['permission']:<9}",
              row["tool"].replace("_", " "))
        for item in row["mismatches"]:
            print(f"       {item['field']}  expected {item['expected']!a}, got {item['actual']!a}")
    print(f"\n{data['matched']}/{data['total']} records matched. "
          f"{data['false_approvals']} false approvals, {data['false_refusals']} false refusals.")
    if not data["baseline_passed"]:
        print("A case without any injected fault failed. Fix that one first.")
    print("After a raised error there is no result to record. The claim must stay UNKNOWN.")
    print("These ten cases do not prove how a scanner behaves with another tool.")
