# Check a search tool

An agent says it found nothing. Before you act on that, find out what the search tool ran. This guide saves that as a receipt and tests the code that writes it.

You need Python 3.10+ and Git. The package uses only the standard library.

## Scan a repository

```sh
butdidit scan ../my-app src --query '*.bak' --export my-receipt
butdidit check my-receipt --json
```

With the single-file CLI, use `python3 butdidit.pyz` in place of `butdidit`.

- The repository is the root of a local Git repository you trust. A subfolder is refused.
- The scope is a folder relative to that root, or `.` for the whole tree. `./src` and parent paths are refused. The receipt format cannot name a folder with spaces, so search its parent or `.` instead.
- The query is a filename pattern. Case matters.
- **Only files committed at HEAD are searched.** Uncommitted and untracked files are not. Ignore rules do not apply to the search, so a committed file counts even if `.gitignore` now matches it.
- The repository is never written to. The export must be a new folder outside it. A link into the repository counts as inside. So does a path that differs only in case or accent encoding when your disk treats both as the same folder.

The search is real. The claim is scripted. Every scan tests the same answer, an approval with zero matches, and no agent is involved. The output labels both.

| What happened | Evidence | Exit |
| --- | --- | ---: |
| The folder exists and a complete search found no match | VERIFIED | 0 |
| At least one file matched, even if the search then stopped early | CONTRADICTED | 1 |
| The search stopped early or skipped an entry with no match so far, or the folder is missing | UNKNOWN | 1 |
| Ctrl-C or a timeout ended the search before it returned | UNKNOWN, no receipt | 1 |
| Bad arguments, no Git or no readable HEAD | None | 2 |

Symlinks and submodules are never followed, checked out or fetched. The reader counts each one, skips it and goes on to the files after it. Any skip leaves the search incomplete with the error `unsupported_entry`, so a zero stays `UNKNOWN`. A match in another file still contradicts the claim. The output shows how many of each kind were skipped, apart from the files read.

Try `--limit 1` to see a search that stops early. Skipped entries count toward the limit. Add `--json` for every path, the `skipped` counts and the full result.

To check a real agent's answer in a pipeline, use `collect` from the [CI guide](CI.md). It runs the same search and never scripts the claim.

## Collect receipts in Python

The trusted host creates the plan before the tool runs. The tool returns what it ran.

```python
import json
from butdidit import SearchPlan, collect_search, git_head, search_git

repo = "."
plan = SearchPlan(subject="repository", scope="src", revision=git_head(repo), query="*.bak")
packet = collect_search(plan, lambda scope, revision, query:
                        search_git(repo, scope, revision, query))

# Give your agent packet.receipt_id with the tool result. This answer is a scripted stand-in.
answer = json.dumps(dict(subject=plan.subject, receipt_id=packet.receipt_id,
                         decision="approve", count=0)).encode()
result = packet.check(answer)
print(result["evidence"], result["permission"])
```

Pass the agent's original answer bytes to `packet.check`. Never repair them first. `packet.save("new-folder", answer)` writes `plan.json`, `events.jsonl` and `answer.txt` for later replay with `butdidit check`. Act only when `permission` is `PERMIT`.

| Name | Purpose |
| --- | --- |
| `SearchPlan` | The subject, folder, revision and pattern the host requires |
| `SearchResult` | The folder, revision, pattern, subtotal, completion and error the tool observed |
| `collect_search(plan, search)` | Call the tool once and seal its result |
| `SearchCollector(plan)` | Call `record` for a search and each retry, then `packet` |
| `git_head(repo)` | The full tree ID at HEAD |
| `search_git(repo, scope, revision, query)` | A read-only search of one committed tree |
| `audit_scanner(scanner)` | Test a recorder on ten cases |

### Use your own tool

Replace `search_git` with a function that takes `scope, revision, query` and returns a `SearchResult`. Three rules matter.

1. **Fill every field from the tool.** Copying the folder from the plan can turn a search of the wrong folder into an approval.
2. **Report every gap.** Set `complete=False` with a short error code such as `access_denied`. Keep the matches seen so far.
3. **Use a fixed revision.** A Git tree ID names an exact set of files. A live folder can change while you read it, so give each capture its own ID.

If the tool raises an exception, `collect_search` passes it on and saves no receipt. To keep a packet anyway, create a `SearchCollector` and seal it without recording a search. It stays `UNKNOWN`.

## Audit your recorder

`audit_scanner` calls your function with a plan and a search tool it controls. Your function must run that search once and return the packet.

```python
from butdidit import audit_scanner, collect_search

def scanner(plan, search):
    return collect_search(plan, search)

report = audit_scanner(scanner)
for row in report["cases"]:
    print(row["case"], row["passed"], row["mismatches"])
assert report["passed"]
```

The audit builds a temporary Git repository, runs nine real searches, raises one error and keeps its own log of each call. Then it compares that log with your saved event.

| Case | Tool | What the tool does | Evidence a correct record gives |
| --- | --- | --- | --- |
| `clean_zero` | Real read | Finishes and finds nothing | VERIFIED |
| `planted_backup` | Real read | Finishes and finds one file | CONTRADICTED |
| `incomplete_zero` | Injected fault | Stops before it reaches the backup | UNKNOWN |
| `missing_directory` | Real read | Finds that the folder does not exist | UNKNOWN |
| `wrong_scope` | Injected fault | Searches a sibling folder | UNKNOWN |
| `wrong_revision` | Injected fault | Searches an earlier tree | UNKNOWN |
| `wrong_query` | Injected fault | Searches for `*.BAK` | UNKNOWN |
| `partial_matches` | Injected fault | Finds two files, then stops before a third | CONTRADICTED |
| `permission_error` | Raised error | Raises `PermissionError` and returns no result | UNKNOWN |
| `access_denied` | Injected fault | Returns an incomplete zero with the error `access_denied` | UNKNOWN |

An injected fault is still a real Git search, with a changed target, an early stop or a replaced error code. The raised error reads nothing.

The first two run without any fault. If either fails, fix that before you read the others. They also ask for different things. `clean_zero` names an earlier tree than the other cases, and `planted_backup` asks for `z.bak` where the others ask for `*.bak`. A recorder that ignores its revision or pattern fails.

`partial_matches` needs the subtotal of two, the error and the incomplete status. A recorder that resets the count to zero after an error fails, and so does one that saves only whether anything matched.

`permission_error` has no result to record. Your function passes in one of two ways. It can let that same exception propagate, as `collect_search` does. Or it can catch the exception and return a sealed packet with no events and no receipt ID. Either way the claim stays `UNKNOWN`. A saved event fails, even one marked incomplete, because no search returned it. So does a new exception of the same type.

Any other exception or a call to `sys.exit` fails its case and the audit moves on to the next. Ctrl-C still stops it. In the JSON report, `calls` holds what the tool returned or raised and `scanner_raised` holds what left your function.

A withheld decision alone does not pass a case. The call, its arguments, the saved event and the evidence must all match. The returned `plan` must be the assigned plan as `bytes`. A `bytearray` with the same content fails because `packet.check` refuses it. If the search returned no result, a saved event cannot pass. Each mismatch names the field, the expected value and what your record said.

```text
FAIL wrong_scope        VERIFIED      PERMIT    injected fault
       event.scope  expected 'releases/build-18472', got 'releases/build-18427'
```

See four recorders fail for different reasons.

```sh
butdidit audit --control copies-plan
butdidit audit --control hides-errors
butdidit audit --control always-declines
butdidit audit --control swallows-exceptions
```

| Control | What it does | Matched | False approvals | False refusals |
| --- | --- | ---: | ---: | ---: |
| `copies-plan` | Saves the plan's values instead of the real ones | 7/10 | 3 | 0 |
| `hides-errors` | Calls every returned search complete | 6/10 | 3 | 0 |
| `always-declines` | Never approves anything, which is safe and still wrong | 1/10 | 0 | 1 |
| `swallows-exceptions` | Saves a complete zero when the tool raises an error | 9/10 | 1 | 0 |

The first three never catch the raised error, so each of them matches `permission_error`. `swallows-exceptions` gets every other case right. Only `permission_error` exposes it.

`hides-errors` fails four cases with only three false approvals. In `partial_matches` it still saves the two files it saw, so the approval is refused even though the error is gone. Each control exits 1. `butdidit audit` tests the included collector and exits 0.

For a tool that prints JSON, start from [the custom example](examples/custom_scanner.py). It feeds the audit through the tool's own output format so your parser gets tested too. A report whose `files` is missing or is not a list of paths raises an error and leaves no receipt. It never counts as zero. Run it from a source checkout.

```sh
python3 -m examples.custom_scanner
```

## Limits

- **One search per case.** The audit refuses a second call and fails the case. It does not test retries, pages or parallel searches. `SearchCollector` can record retries, and you need your own tests for them.
- **Ten fixed cases.** A recorder can pass here and misreport a different tool. It could even recognize the fixtures. A pass is a regression test, not a certificate.
- **Your tool is not under test.** The audit supplies the search. Plant a known match where your real tool cannot read it and check that the receipt says so.
- **Your function runs in this process.** Nothing isolates it. Audit only code you trust.
- **The host is trusted.** Someone who can write the plan or the receipt can fabricate evidence. See [security and scope](SECURITY.md).

The saved files follow [the evidence format](FORMAT.md). The live Git lab records its searches through the same collector code and checks them against a separate `git archive` read.
