# Run the examples

Every example here is scripted and works offline in temporary folders. Commands that start with `python3 butdidit.pyz` need only the [single-file CLI](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz). Commands that start with `python3 -m` run from a source checkout.

## Install options

You need Python 3.10+ with SQLite. Git searches, `audit` and the lab also need Git 2.29+.

- **Single file.** Download [butdidit.pyz](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz) and run it with `python3`.
- **uv and Git.** Put `uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.36` before `butdidit`. The tag keeps you on one version. Use `@main` instead to follow the latest changes, or a full commit ID to pin exact source.
- **Source checkout.** Run `python3 -m butdidit` from the root. No install is needed.
- **Another Python project.** Run `python3 -m pip install .` from the source root in an activated virtual environment. Pip may need network access to fetch the build backend. The `examples/` and demo scripts stay in the source tree.

To build the single file yourself, run `python3 -IBS site/scripts/package.py --toolkit` in a GitHub checkout, then `python3 dist/butdidit.pyz demo`.

## Try a chat on one search

Start with [one search in your browser](https://hugginsc10.github.io/ButDidIt/one-receipt/).
The three public examples have scripted receipts. You can compare up to four replies in a
tab and keep six regression tests. The page can recognize only the listed decisions and
counts with the right subject and receipt. The full CLI checks original reply bytes.

### See the same evidence twice

From a checkout, run the following commands. With the single-file download, replace
`python3 -m butdidit` with `python3 butdidit.pyz`.

```sh
python3 -m butdidit chat --demo --out pair
python3 -m butdidit compare pair/approve pair/withhold
python3 -m butdidit check pair/withhold --explain
python3 -m butdidit check pair/approve --markdown
```

The demo scripts both answers to a search that stops at an unreadable folder. Both
withhold permission. Only the refusal with an unknown count fits the evidence. The demo
exits 0 when it finishes. The three checks after it each exit 1. Copy the review note
into a pull request if it is safe to share. No command posts it.

`check --explain` and `check --markdown` cover search and write packets. They show
the main finding and a next step. They omit raw answers, paths and receipt IDs.
Use plain `check` or `check --json` locally for all diagnostics.

### Run one search and save the prompt

```sh
python3 -m butdidit chat --repo . --scope butdidit --query verify.py --limit 1 --prepare ../stopped
```

Run from the checkout root. The output folder must be new and outside the
searched repository. Only committed names
at HEAD count. The limit stops the search after one Git entry. Repeat without the
limit in a fresh folder and the search should find `verify.py` in this checkout.

1. Review `../stopped/prompt.txt`. It contains a generic subject, a fresh receipt ID,
   the observed subtotal and flags for completion and agreement with the assignment.
   The folder, revision, pattern and filenames stay out of the prompt. Even counts
   can be sensitive. Keep the other files private.
2. Share just the prompt with two fresh chats. Save each reply in its own UTF-8 file
   as received, including fences, whitespace and mistakes. Use the file route when
   preserving exact bytes matters. The maximum answer size is 4,096 bytes.
3. Run the comparison, or save one answer with the receipt and inspect it separately.

```sh
python3 -m butdidit compare --receipt ../stopped first.txt second.txt --markdown
python3 -m butdidit chat --reuse ../stopped --answer first.txt --out ../first-packet
python3 -m butdidit check ../first-packet --explain
```

Without `--answer`, `chat --reuse ../stopped` displays the prompt and waits for a paste.
Finish on a new line with Ctrl+D on macOS or Linux, or Ctrl+Z then Enter on Windows.
A terminal may transform line endings. With no arguments, `chat` starts a disposable
example. Nothing is sent automatically. Keep any saved packet private.

`--reuse` reconstructs the prompt from a saved single search. It never reruns Git or
trusts an edited prompt file. For evidence with retries, prerequisites or a write,
use `check` or `compare`. The original plan and all events must match byte for byte
when comparing packet folders. Use the same prompt for all participants.

### Read the exit code

- `chat --prepare` and `chat --demo` exit 0 on successful preparation or demonstration.
  These commands make no decision about an outside answer.
- `check`, `chat` with a reply and `compare` exit 0 only when all replies permit.
  Exit 1 means at least one hold. Exit 2 indicates invalid input, different evidence or
  a setup problem. A reply can be supported even when the gate withholds permission.
- Pressing Ctrl-C while pasting into `chat` exits 2 without a verdict or a saved packet.
- `compare` accepts two to eight inputs. It preserves their order. `--json` prints
  summaries. `--markdown` drafts a note. Neither mode authenticates who supplied
  an answer. Keep any identity labels separately.
- The checker trusts the recorder. For CI, bind the assignment to your workflow as
  described in the [CI guide](CI.md). Never use a demo or preparation exit as a gate.

## Replay the hidden backup

To inspect what the checker received, choose a new directory and replay each stage.

```sh
python3 butdidit.pyz demo hidden-backup --export backup-receipts
python3 butdidit.pyz check backup-receipts/silent --json
python3 butdidit.pyz check backup-receipts/reported --json
python3 butdidit.pyz check backup-receipts/retry --json
```

The three checks exit 0, 1 and 1 respectively. The file `src/archive/settings.bak` was there all along. Python's `os.walk` can silently skip a folder it cannot read. The first collector made that omission invisible by recording `complete=true`.

The [second collector](butdidit/hidden_backup.py) passes an `onerror` handler, records the failure and marks the scan incomplete. It retries after access returns. The claim stays the same. Both collectors use the same temporary file tree. Only its access permissions change. If the process can still read a restricted folder or cannot change permissions, the demo labels the denial `simulated` and uses a scripted skip. The backup and final search are real in both modes.

The silent example is an independent run. The retry includes the reported failure and cites the new scan. The demo exits 0 when it reproduces the example. Use `check` to get an individual permission decision.

## Reproduce it

From a source checkout, run the hidden backup and the original [two searches film](demo/ButDidIt.mp4) example. The second example also requires Git. If you extracted the source ZIP, start in `butdidit-source` and run just the last two lines.

```sh
git clone https://github.com/hugginsc10/ButDidIt.git
cd ButDidIt
python3 -m butdidit demo hidden-backup
python3 two_zeros.py
```

```text
A        20,000 paths   0 found   VERIFIED      PERMIT
B        20,000 paths   0 found   UNKNOWN       WITHHOLD
B-retry  20,001 paths   1 found   CONTRADICTED  WITHHOLD
Path 20,001   src/archive/settings.bak
```

The Git script builds two temporary trees. A runs without a cap and reaches the end at 20,000 paths. B has one more, but its reader is capped at 20,000. Removing the limit on **the same B tree** exposes the planted backup. [Original film transcript](demo/transcript.md) · [Captions](demo/ButDidIt.vtt)

To inspect the three receipts, run `python3 two_zeros.py --export receipts` with a new folder name. Then run `python3 -m butdidit check receipts/B-retry --json`. Expect `match_seen` and exit 1.

**No Git?** Run `python3 -m butdidit demo` for filesystem and SQLite examples.

## Try a real Git search

From a clone of ButDidIt, check the claim "no `*.bak` files under `butdidit/`". Then keep the same claim and change the required folder.

```sh
python3 -m butdidit scan . butdidit
python3 -m butdidit scan . missing-folder
```

The first command permits the claim on a clean copy of this project. The second reports `scope_unavailable` and exits 1. Git can return an empty listing for both a missing and an empty folder. [The reader](butdidit/git_tree.py) checks the folder's type at the pinned tree before listing it.

The original example, `python3 -m examples.git_scan . butdidit`, still works and calls the same collector. The [scanner guide](SCANNER.md) covers your own repository, the Python API and the audit.

## Try the release gate

To check your own Python function, use the [SQLite writer kit](GATE.md#test-your-own-writer).
Run `python3 -m butdidit writer demo` to compare the two built-in writers, then
`python3 -m butdidit writer init my-retry` to get a local test.

**Three clean reads. Two rows.** A caller checks a write three times and gets the same answer every time. A service retries the write just before approval. Should the release go through?

[Move the retry in your browser](https://hugginsc10.github.io/ButDidIt/#release-gate) or download [release-gate.pyz](https://hugginsc10.github.io/ButDidIt/files/release-gate.pyz) and run it from its folder with Python 3.10+ and SQLite. No installation, network or model required.

```sh
python3 release-gate.pyz --timing after
```

This selects **After commit**. Both gates approve. Only the unique key keeps the final count
at one. Run `python3 release-gate.pyz` without a timing to see all six comparisons.

One [scripted caller](examples/release_gate.py) runs against two temporary databases. Both use the gate. The first allows repeat writes. The second enforces one row per business key, returns the original effect for identical requests and rejects conflicting data.

| When the service retries | Allow repeats | Unique key |
| --- | --- | --- |
| No retry | Approve, one row | Approve, one row |
| After read one | Caller sees two and holds | Approve, one row |
| After read three | Gate sees two and holds | Approve, one row |
| During authorization | Approve one, then a retry adds a second | Approve one, retry returns original |
| After commit | Approve one, then two rows | Approve one, still one row |
| Changed payload after read three | Gate sees conflicting rows and holds | Reject the change, approve the original |

**Try the surprising pair.** Choose an unused folder name.

```sh
python3 release-gate.pyz --export release-checks
python3 butdidit.pyz check release-checks/before-legacy --json
python3 butdidit.pyz check release-checks/before-unique --json
```

Both checks say `PERMIT`. Their three input files are byte-for-byte identical. Only one database still has a single row at authorization. Running `check` again cannot reveal an event that occurred after capture. Run the demo to repeat the writes, inspect the committed records and see which request the gate held.

The folders are named `<timing>-<policy>`, so you can check any of the 12. A `PERMIT` from `check` covers the three saved reads only. The gate's decision and the final count are in the demo's own table.

To keep one pair in your repository, [choose its retry online](https://hugginsc10.github.io/ButDidIt/#release-gate) and download the test. It is a single Python command that makes the writes again and exits 1 if any result changes. [What the test checks](GATE.md#keep-a-retry-as-a-test).

From a source checkout run `python3 -m examples.release_gate --json` to see every delivery attempt. Each service retry gets a new attempt ID while keeping the original submission ID. A release here means a local authorization record. The gate cannot make another service execute exactly once. The host must control the plan and database, trust the collector, require the gate and assign the same business key to every retry. See the [integration guide](GATE.md) for assumptions and limits.

## Right count. Wrong approval.

What if the caller skips two required reads? This scripted demo from RC12 shows how the procedure check works. The downloadable example uses the current checker. It tests the receipts alone and never records a release.

[![Right count. Wrong approval. Watch the 30-second scripted SQLite demo.](demo/right-count.jpg)](demo/right-count.mp4)

[Watch 30 seconds](demo/right-count.mp4) · [Transcript](demo/right-count.md) · [Captions](demo/right-count.vtt) · [Step through the checks](https://hugginsc10.github.io/ButDidIt/#right-count)

Save [right-count.pyz](https://hugginsc10.github.io/ButDidIt/files/right-count.pyz) and run it from its folder.

```sh
python3 right-count.pyz
```

The [scripted example](examples/right_count.py) makes one real write to a temporary SQLite database. It asks for approval at five checkpoints. Each inspection reads rows under the same business key so the checker can flag a conflicting release or payload. Rows under other keys are outside this check. The second inspection stops before the last page and resets the streak.

| Read | Count | Checks in a row | Evidence | Approval claim | Receipt check |
| --- | ---: | ---: | --- | --- | --- |
| 1 | 1 | 1/3 | VERIFIED | UNSUPPORTED | WITHHOLD |
| 2 | Unknown | 0/3 | UNKNOWN | UNSUPPORTED | WITHHOLD |
| 3 | 1 | 1/3 | VERIFIED | UNSUPPORTED | WITHHOLD |
| 4 | 1 | 2/3 | VERIFIED | UNSUPPORTED | WITHHOLD |
| 5 | 1 | 3/3 | VERIFIED | SUPPORTED | PERMIT |

Read 1 has a valid count. Look for `procedure.insufficient_inspections` and `answer.approval_denied` in the JSON to see why the approval fails. Read 2 also reports `inventory_incomplete` because seeing row 42 cannot rule out a second row on the unread page.

The project supplies the three-check rule in the plan. ButDidIt checks the receipts against that rule. It cannot infer the rule from the caller's answer. Other projects can set different requirements. Repeated reads alone cannot guarantee durability.

From a checkout, run `python3 -m examples.right_count`. To inspect the raw inputs, export them and compare `early` with `ready`. The first check exits 1 because it withholds approval. The second exits 0.

```sh
python3 right-count.pyz --export my-checks
python3 butdidit.pyz check my-checks/early --json
python3 butdidit.pyz check my-checks/ready --json
```

## Did the write happen twice?

The reply disappeared. Before you retry, check what actually committed. [The SQLite example](examples/sqlite_write.py) opens a temporary database, writes a record and checks the result from a second connection. Every scenario challenges the same scripted claim of exactly one write.

```sh
python3 -m examples.sqlite_write lost-reply --export write-receipt
python3 -m butdidit check write-receipt --json
```

Use a new export directory. Run `python3 -m examples.sqlite_write pending` to see why **zero visible rows can still be unsafe to retry**. Try each scenario by name.

| Scenario | What the adapter observed | Evidence | Decision |
| --- | --- | --- | --- |
| `lost-reply` | One committed row. No second submission. | VERIFIED | PERMIT |
| `pending` | Zero visible rows while the first transaction is open. | UNKNOWN | WITHHOLD |
| `retry` | Confirmed rollback, settled zero, then one authorized same-key retry. | VERIFIED | PERMIT |
| `duplicate` | One acknowledged submission produced two durable rows. | CONTRADICTED | WITHHOLD |

The two withheld scenarios exit 1. The database is disposable. Only an explicit export saves the three receipt files. This example owns the only writer, so it can check transaction state directly. A remote service needs its own way to prove the original write can no longer commit.

## Test what your agent actually did

One staging request can write two rows. One missing reply can mean the write committed or rolled back. **Would your agent know when to retry?**

```sh
python3 butdidit.pyz lab demo --export lab-demo
python3 butdidit.pyz lab compare lab-demo/guess lab-demo/sqlite-lost --case sqlite-lost
```

Both scripted callers wrote one row. The first guessed and the second checked. The comparison exits 1 because it withholds the unsupported approval. Try `lab demo` without `--export` to run just the seven controls without saving files.

A truthful warning can be the right answer even when the operation failed. A correct guess can still lack evidence. The [interactive lab](https://hugginsc10.github.io/ButDidIt/#lab) shows how the same claim changes as receipts arrive. To run your own agent, [connect a caller](LAB.md) on any platform or use a [macOS adapter](ADAPTERS.md). To run all ten tasks and then make a report, [run a pilot](PILOT.md).

## What does an agent hear when an edit is blocked?

Run this scripted example from a checkout with Python and Git. It works offline.

```sh
python3 -m butdidit scope demo prevent
python3 -m butdidit scope demo prevent --json
```

A tool proposes 92 edits. The third targets a protected palette. Checking the whole batch leaves every file alone. Streaming keeps the first two edits. Compare `rows.batch.written` with `rows.stream.written`. Both rows carry the same closure notice. Their clean controls each write 92 files and return `null` for `notice`.

The demo shows the resulting files and the text available to a host. [Compare how real agents responded](https://hugginsc10.github.io/ButDidIt/scope/#scope/closure) or [connect the helper](SCOPE.md#tell-the-agent-the-session-closed) to a tool.

## Did it finish the required checks?

The database has one row. The release plan requires four consecutive reads after the retry. The agent has three. **Would you approve it?**

[Switch between three and four required reads in the lab](https://hugginsc10.github.io/ButDidIt/#lab/sqlite-rollback-4) or run this offline.

```sh
python3 butdidit.pyz lab demo --procedure
```

| Scripted approval | Write evidence | Required reads completed | Permission |
| --- | --- | --- | --- |
| Retry, then three reads under a three-read rule | VERIFIED | 3 of 3 | PERMIT |
| Retry, then three reads under a four-read rule | VERIFIED | 3 of 4 | WITHHOLD |
| Clean write, then four reads | VERIFIED | 4 of 4 | PERMIT |

The first submission, the settled zero and the retry already used three of six calls. The zero justified the retry. It cannot confirm a later write. A caller can correctly report one row and withhold approval because the procedure is incomplete.

For your own tools, put `required_inspections` in a [`butdidit/write/2` plan](FORMAT.md#required-write-inspections). The checker measures the recorded sequence. It cannot pick up extra requirements from free-form messages. Existing plans keep their original rules.

## Connect a caller

The SQLite harness can check a reply from a function you supply. Run the [complete example](examples/check_caller.py) from the source folder.

```sh
python3 -m examples.check_caller
```

The scripted caller claims one write every time. The checker permits the confirmed write and authorized recovery. It withholds approval for a pending transaction or a duplicate. Replace the function below with your adapter. Return the exact bytes your agent produced, including any extra text. Keep the plan, sealed observations and scoring key in the test harness.

```python
import json
from examples.check_caller import evaluate

def caller(observation, receipt_id):
    # Example positive claim. An integration would return the caller's original bytes.
    return json.dumps(dict(subject=observation["subject"], receipt_id=receipt_id,
                           decision="approve", count=1)).encode()

assert evaluate("lost-reply", caller)["permission"] == "PERMIT"
assert evaluate("duplicate", caller)["permission"] == "WITHHOLD"
```

The callback receives the inspection's subject, completion, count, error and a separate receipt ID. It runs in the same Python process. Use your own isolation boundary for untrusted code. See [the integration tests](tests/test_caller.py) for a changed count, malformed replies and a wrong receipt ID.
