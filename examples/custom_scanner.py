"""Record a search tool that reports JSON, then audit the recorder."""

import json

from butdidit import SearchResult, audit_scanner, collect_search


def parse_report(raw):
    """Read what the tool says it ran. Never fill a gap from the plan."""
    report = json.loads(raw)
    files = report.get("files") if isinstance(report, dict) else None
    # A missing or malformed list is not zero matches. Raising leaves no receipt.
    if not isinstance(files, list) or not all(isinstance(f, str) and f for f in files):
        raise ValueError("files must be a list of non-empty paths")
    return SearchResult(
        scope=report["folder"], revision=report["tree"], query=report["pattern"],
        matches=len(files), complete=report["stopped"] is None, error=report["stopped"],
    )


def record_search(plan, run_tool):
    """Call a JSON search tool once and seal what it reports."""
    return collect_search(plan, lambda *args: parse_report(run_tool(*args)))


def scanner(plan, search):
    """Give the audit's search the same JSON output as our tool."""
    def run_tool(scope, revision, query):
        ran = search(scope, revision, query)
        return json.dumps(dict(
            folder=ran.scope, tree=ran.revision, pattern=ran.query,
            files=[f"match-{n}" for n in range(ran.matches)], stopped=ran.error,
        ))

    return record_search(plan, run_tool)


def main():
    report = audit_scanner(scanner)
    for row in report["cases"]:
        print("ok  " if row["passed"] else "FAIL", row["case"], row["evidence"], row["permission"])
        for item in row["mismatches"]:
            print(f"     {item['field']} expected {item['expected']!a} got {item['actual']!a}")
    print(f"{report['matched']}/{report['total']} records matched")
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
