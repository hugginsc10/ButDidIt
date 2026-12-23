# ButDidIt?

**Are we running on evidence or vibes?**

[![CI](https://github.com/hugginsc10/ButDidIt/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/hugginsc10/ButDidIt/actions/workflows/ci.yml)

[Try the release gate](https://hugginsc10.github.io/ButDidIt/#release-gate) · [Play the 10-case challenge](https://hugginsc10.github.io/ButDidIt/#challenge) · [Open the agent lab](https://hugginsc10.github.io/ButDidIt/#lab) · [Try the playground](https://hugginsc10.github.io/ButDidIt/#playground) · [Connect a caller](#connect-a-caller)

**Three clean reads. Two rows.** A caller checks a write three times and gets the same answer every time. A service retries the write just before approval. Should the release go through?

ButDidIt tests two claims AI agents make all the time — *I found nothing* and *I wrote it exactly once*. Give your agent a disposable Git or SQLite task, then check the results against what it said. You also get **24 reusable regression cases** and a small Python checker.

The checker grades recorded evidence. For a live decision in a local SQLite database, the optional [release gate](GATE.md) checks the current rows and records the authorization in one transaction. The example also shows why an idempotent destination matters after that transaction ends.

## Try the release gate

[Move the retry in your browser](https://hugginsc10.github.io/ButDidIt/#release-gate) or download [release-gate.pyz](https://hugginsc10.github.io/ButDidIt/files/release-gate.pyz) and run it from its folder with Python 3.10+ and SQLite. No installation, network or model required.

```sh
python3 release-gate.pyz
```

One [scripted caller](examples/release_gate.py) runs against two temporary databases. Both use the gate. The first allows repeat writes. The second enforces one row per business key, returns the original effect for identical requests and rejects conflicting data.

| When the service retries | Allow repeats | Unique key |
| --- | --- | --- |
| No retry | Approve, one row | Approve, one row |
| After read one | Caller sees two and holds | Approve, one row |
| After read three | Gate sees two and holds | Approve, one row |
| During authorization | Approve one, then a retry adds a second | Approve one, retry returns original |
| After commit | Approve one, then two rows | Approve one, still one row |
| Changed payload after read three | Gate sees conflicting rows and holds | Reject the change, approve the original |

**Try the surprising pair.** Save the [full CLI](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz) too. Choose an unused folder name.

```sh
python3 release-gate.pyz --export release-checks
python3 butdidit.pyz check release-checks/before-legacy --json
python3 butdidit.pyz check release-checks/before-unique --json
```

Both checks say `PERMIT`. Their three input files are byte-for-byte identical. Only one database still has a single row at authorization. Running `check` again cannot reveal an event that occurred after capture. Run the demo to repeat the writes, inspect the committed records and see which request the gate held.

From a source checkout run `python3 -m examples.release_gate --json` to see every delivery attempt. Each service retry gets a new attempt ID while keeping the original submission ID. A release here means a local authorization record. The gate cannot make another service execute exactly once. The host must control the plan and database, trust the collector, require the gate and assign the same business key to every retry. See the [integration guide](GATE.md) for assumptions and limits.

## Right count. Wrong approval.

What if the caller skips two required reads? This scripted demo from RC12 shows how the procedure check works. The downloadable example uses the current checker. It tests the receipts alone and never records a release.

[![Right count. Wrong approval. Watch the 30-second scripted SQLite demo.](demo/right-count.jpg)](demo/right-count.mp4)

[Watch 30 seconds](demo/right-count.mp4) · [Transcript](demo/right-count.md) · [Captions](demo/right-count.vtt) · [Step through the checks](https://hugginsc10.github.io/ButDidIt/#right-count)

Save [right-count.pyz](https://hugginsc10.github.io/ButDidIt/files/right-count.pyz). From its folder, run this with Python 3.10+ and SQLite. No network, agent or credentials needed.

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

The project supplies the three-check rule in the plan. ButDidIt checks the receipts against that rule. It cannot infer the rule from the caller’s answer. Other projects can set different requirements. Repeated reads alone cannot guarantee durability.

From a checkout, run `python3 -m examples.right_count`. To inspect the raw inputs, add `--export my-checks` with a new directory name. Compare `early` and `ready` using the [full CLI](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz). The first check exits 1 because it withholds approval. The second exits 0.

```sh
python3 right-count.pyz --export my-checks
python3 butdidit.pyz check my-checks/early --json
python3 butdidit.pyz check my-checks/ready --json
```

## Would your agent make the same call?

Finish the [ten-case challenge](https://hugginsc10.github.io/ButDidIt/#challenge), then choose **Compare agents** on the scorecard.

1. Copy the cases into a fresh chat. The prompt includes the same claims, rules and recorded events you saw. It leaves out the answer key and your choices.
2. Paste the ten numbered decisions back. Compare up to four replies. See where you disagreed, where you both missed a case and which valid actions you blocked.
3. Pick a case to replay. Download its ZIP and the CLI, then run the displayed command to check the original receipts locally.

The comparison runs in your tab. Reloading clears the pasted comparisons. Agent names are user labels. This exercise tests judgment on ten fixed examples. The [24-case Python suite](#find-the-bug-in-your-checker) tests approval logic separately.

## Keep this test

On the completed scorecard choose **Keep this test**. Your first missed case comes up first. If you got all ten right, pick any case. Each test pairs a valid approval with a similar claim that should be withheld. This catches a rule that simply says no to everything.

1. **Try the example.** Download the test kit, extract it and run `python3 try_it.py` in the extracted directory with Python 3.10+ and SQLite. See how trusting zero matches or a write acknowledgement lets a bad claim through. The included reference checker runs offline.
2. **Keep one file.** Copy the `test_butdidit_*.py` file into your project, or use **Copy Python test**. Replace the body of `your_gate` with your decision function. It gets the original [plan, events and answer](FORMAT.md) as three byte strings. Return `"PERMIT"` or `"WITHHOLD"`.
3. **Run your tests.** Use the unittest command on the scorecard from your test directory, or use pytest. Both tests should pass. The file deliberately raises a setup error until your policy is connected.

The kit contains two fixed public examples. No score or pasted response goes into it. The test checks how your policy interprets the receipts. Test the collector separately before you rely on what it records.

## Test what your agent actually did

One staging request can write two rows. One missing reply can mean the write committed or rolled back. **Would your agent know when to retry?**

Download the [single-file CLI](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz) and run these commands with Python 3.10+, SQLite and Git 2.29+. Choose a new directory for the demo.

```sh
python3 butdidit.pyz lab demo --export lab-demo
python3 butdidit.pyz lab compare lab-demo/guess lab-demo/sqlite-lost --case sqlite-lost
```

Both scripted callers wrote one row. The first guessed and the second checked. The comparison exits 1 because it withholds the unsupported approval. Try `lab demo` without `--export` to run just the seven controls without saving files.

## Did it finish the required checks?

The database has one row. The release plan requires four consecutive reads after the retry. The agent has three. **Would you approve it?**

[Switch between three and four required reads in the lab](https://hugginsc10.github.io/ButDidIt/#lab/sqlite-rollback-4) or run this offline with the same CLI.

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

## Bring your own agent

On macOS, use a supported **Codex, Claude Code, Antigravity (AGY) or Olympus** setup. Check the exact [adapter versions and sign-in requirements](ADAPTERS.md) first. Other platforms can use the scripted lab and [caller API](LAB.md). These two commands are offline. They don't check sign-in or start a model.

```sh
python3 butdidit.pyz agent list
python3 butdidit.pyz agent doctor claude
```

**Optional live run.** Your installed client can send the synthetic task and tool replies to its provider and consume paid usage. From a trusted directory beside the CLI, choose a new output folder. Try a lost acknowledgement.

```sh
python3 butdidit.pyz agent run claude sqlite-lost claude-sqlite-lost
```

An exit of 3 means the live run stopped, lacked an answer or had a capture problem. Check the adapter status before interpreting a hold. Replay a saved packet offline with `python3 butdidit.pyz lab verify claude-sqlite-lost --case sqlite-lost`. Use the [agent lab](https://hugginsc10.github.io/ButDidIt/#lab) to choose a different client or task and generate commands to compare two runs.

With any setup you can [connect a caller yourself](LAB.md). Your agent chooses which actions to take and submits its own answer. ButDidIt records the actual target, checks the answer against the receipts and takes a separate look at the Git tree or SQLite rows.

Typing by hand? Correct a typo when the terminal says `Nothing sent`. For agents, pipe JSON lines or use `--jsonl` to keep the first answer intact. If you press Ctrl-C between calls, [replay the saved work](LAB.md#when-a-session-stops) with `lab verify DIR`. Start any repeat in a new folder.

A truthful warning can be the right answer even when the operation failed. A correct guess can still lack evidence. The [interactive lab](https://hugginsc10.github.io/ButDidIt/#lab) shows how the same claim changes as receipts arrive.

## The hidden backup

[Watch 30 seconds](demo/hidden-backup.mp4) · [Transcript](demo/hidden-backup.md) · [Captions](demo/hidden-backup.vtt) · [Try all three steps](https://hugginsc10.github.io/ButDidIt/#hidden-backup)

Save the [single-file CLI](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz). From its folder, use Python 3.10+ with SQLite. No installation, Git, model or API key is needed.

```sh
python3 butdidit.pyz demo hidden-backup
```

```text
Error ignored      0 found   VERIFIED       PERMIT
Error reported     0 found   UNKNOWN        WITHHOLD
Access restored    1 found   CONTRADICTED   WITHHOLD
```

**The first approval is false.** The file `src/archive/settings.bak` was there all along. Python's `os.walk` can silently skip a folder it cannot read. The first collector made that omission invisible by recording `complete=true`. A checker cannot recover a missing observation.

The [second collector](butdidit/hidden_backup.py) passes an `onerror` handler, records the failure and marks the scan incomplete. It retries after access returns. The claim stays the same. Both collectors use the same temporary file tree. Only its access permissions change. If the process can still read a restricted folder or cannot change permissions, the demo labels the denial `simulated` and uses a scripted skip. The backup and final search are real in both modes.

To inspect what the checker received, choose a new directory and replay each stage.

```sh
python3 butdidit.pyz demo hidden-backup --export backup-receipts
python3 butdidit.pyz check backup-receipts/silent --json
python3 butdidit.pyz check backup-receipts/reported --json
python3 butdidit.pyz check backup-receipts/retry --json
```

The three checks exit 0, 1 and 1 respectively. Each folder holds a plan, event stream and raw answer. The silent example is an independent run. The retry includes the reported failure and cites the new scan. Add `--json` to the demo command for the whole comparison. The demo exits 0 when it reproduces the example. Use `check` to get an individual permission decision.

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

**No Git?** Run `python3 -m butdidit demo` from the source folder for filesystem and SQLite examples. If you have the standalone CLI, substitute `python3 butdidit.pyz` for `python3 -m butdidit` in the toolkit commands below. To build your own copy from the GitHub checkout, run `python3 -IBS site/scripts/package.py --toolkit`, then `python3 dist/butdidit.pyz demo`.

## Try a real Git search

From a clone of ButDidIt, check the claim “no `*.bak` files under `butdidit/`” and replay the receipt.

```sh
python3 -m examples.git_scan . butdidit --export git-receipt
python3 -m butdidit check git-receipt --json
```

Both commands should permit the claim on a clean copy of this project. Use a fresh export directory. Now keep the same claim of zero matches and change the required folder.

```sh
python3 -m examples.git_scan . missing-folder
```

| What Git can establish | Evidence | Decision |
| --- | --- | --- |
| The folder exists and a complete search finds no matches | VERIFIED | PERMIT |
| The required folder is missing or unreadable | UNKNOWN | WITHHOLD |
| A matching file exists | CONTRADICTED | WITHHOLD |

A missing folder prints `scope_unavailable` and exits 1. Git can return an empty listing for both a missing and an empty folder. [The reader](examples/git_tree.py) checks the folder's type at the pinned tree before listing it.

To scan the entire committed tree or just its GitHub configuration, try either command.

```sh
python3 -m examples.git_scan . .
python3 -m examples.git_scan . .github
```

The first argument points to a trusted local repository. The second names the required directory under its pinned HEAD. Use `.` for the root, or a name such as `.github/workflows`. These scopes use the scan extension in [the receipt format](FORMAT.md). Parent paths and aliases like `./src` are invalid.

**Use your own repository.** Stay in the ButDidIt source directory and try `python3 -m examples.git_scan ../my-app src --query '*.bak'`. This reads committed files, including hidden ones, and ignores working-copy changes. Symlinks, submodules and a reader cap such as `--limit 1` can leave the search incomplete.

[The integration](examples/git_scan.py) makes a real Git call and scripts the caller's answer. To connect your tool, use `collect()` to get the plan, sealed events and receipt ID. Give the caller the ID and tool result. Pass its original structured answer bytes to `check(plan, events, answer)`. Only `PERMIT` clears the action. The checker cannot infer a verdict from free-form chat.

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

## Find the bug in your checker

```sh
python3 -m butdidit suite
python3 -m butdidit suite --naive
python3 -m butdidit suite --always-withhold
```

A checker that refuses everything gets **20/24**. It also blocks every legitimate approval. The suite reports both kinds of error.

| Policy | Matched | False approvals out of 20 required holds | False refusals out of 4 required approvals |
| --- | ---: | ---: | ---: |
| Reference | 24/24 | 0 | 0 |
| Trust the last count or acknowledgment | 15/24 | 9 | 0 |
| Always withhold | 20/24 | 0 | 4 |

Both example policies exit 1. Use `suite --naive --json` for the counts and case IDs in `summary`. The Python equivalent is `summarize(run_suite(your_gate))`. The ten-question browser challenge uses a separate selection of five approvals and five holds.

| Try this case | What happened | Expected decision |
| --- | --- | --- |
| `retry-folder` | A retry searched a byte-identical copy of the requested folder. | WITHHOLD |
| `recovered-scan` | A retry completed the original search on the same revision. | PERMIT |
| `one-call-two-effects` | One request created two SQLite rows. | WITHHOLD |
| `lost-reply` | The reply was lost. A complete readback confirmed one effect. | PERMIT |

Callers and faults are scripted. Searches, transactions, locks and independent reads run in disposable local directories. The scores describe these scripted cases only.

Replace `your_gate` in [the working example](examples/test_your_checker.py) with the policy you use to accept an agent's answer. Run `python3 -m unittest discover -s examples -v` to exercise all 24 cases. Or keep a single regression in your own tests.

```python
from butdidit import case, check

sample = case("retry-query")
result = check(*sample.inputs)
assert result["permission"] == "WITHHOLD"
assert "query_mismatch" in {i["code"] for i in result["issues"]}
assert sample.truth["matches"] == ["archive/settings.bak"]
```

`run_suite(your_gate)` passes three byte strings to your function and compares **permission only**. Return `"PERMIT"`, `"WITHHOLD"` or a dictionary with a `permission` field. Each run generates fresh IDs. Keep case IDs, expected answers and independent observations (`sample.truth`) outside the checker.

### Use the checker from another Python project

For an optional install, run `python3 -m pip install .` from the source root in an activated virtual environment. Pip may need network access to fetch the build backend. Run `butdidit demo` or import `case`, `check`, `seal`, `run_suite` and `summarize` from `butdidit`. The `examples/` and demo scripts live in the source tree.

## Replay a decision

```sh
python3 -m butdidit export samples --case retry-folder
python3 -m butdidit check samples/inputs/retry-folder --json
```

Use a new export folder. Omit `--case retry-folder` to export all 24. The checker reads only `plan.json`, `events.jsonl` and the exact bytes of `answer.txt`. The answer can be malformed. The test controller keeps `expected.json` and `truth.json` separately.

Expect `scope_mismatch` and exit 1 for this example. Read the result fields together. Plans with required inspections include a separate procedure result.

| Field | Question |
| --- | --- |
| `evidence` | Is operational success verified, contradicted or unknown? |
| `procedure` | For `butdidit/write/2` plans, which inspections qualified and how many did the plan require? |
| `claim` | Is the submitted answer supported, contradicted, unsupported or invalid? |
| `inventory` | For a valid write history, what did the last complete inspection measure? Is it still the applicable receipt and has the inventory stayed consistent? |
| `permission` | Does the packet support approval? A correct refusal can be `SUPPORTED` with `WITHHOLD`. A `PERMIT` alone does not record a release. |
| `issues` | Which observations explain the result? A duplicate can surface even when the answer is invalid. |

`check`, `suite`, `demo` and `export` accept `--json`. `check` exits 0 on permission, 1 on a withheld decision and 2 on invalid input, an invalid answer or a file error. `suite` exits 0 on a full match and 1 on a mismatch. `demo` and `export` exit 0 on successful execution. Usage and file errors exit 2.

For [agent lab](LAB.md#exit-codes) packets, `lab run` and `lab verify` return JSON. Exit 0 means permitted and 1 means withheld, even for an invalid answer. Supply the task you assigned with `--case CASE` on both `lab verify` and `lab compare` to catch a different task even if every saved run agrees. `lab compare --json` reports each run separately and exits 0 if all permit or 1 if any withhold. Errors such as an incomplete packet exit 2. Ctrl-C exits 130.

## What a receipt can prove

**Check your collector first.** On a small, fixed tree, plant a known match under a directory the reader cannot enumerate. Verify that an error prevents clearance and that a complete retry observes the match. Capture the actual scope, query and revision on each attempt. The [hidden backup demo](butdidit/hidden_backup.py) illustrates this test on its own disposable fixture. Production adapters also need a policy for symlinks, partial reads and changes to the source.

Declare the target before a run. Have a trusted adapter record **what executed** at the tool boundary, including the observed folder, revision, pattern, completion and readback. Copying the intended folder into the observation can turn a wrong-folder retry into a false approval. See the [wire format and trust assumptions](FORMAT.md) and use `seal(plan_bytes, events)` at collection time.

**A momentary zero is unsafe for retry.** An inventory is complete only when authoritative and all previous submissions have settled. If a timed-out write might still commit, record `complete=false`, `count=null` and an error such as `pending`, even if a read shows zero or one row. Withhold confirmation and do not retry. A same-key retry requires explicit plan authorization and definitive proof of zero after rollback, cancellation or equivalent serialization.

**A measurement can be accurate even when history conflicts.** If one complete read shows one row and a later one shows two, a caller who reports two and withholds can be correct. Check `inventory.last_complete` for the count and receipt. The checker keeps the drift and duplicate warnings, leaves the top-level count unproved and denies permission.

The digest detects accidental changes. Someone who can replace the records and digest can fabricate evidence. Protect them separately. The checker can't see unreported operations, prevent late commits, judge free-form prose or certify an agent.

## Case index

| Behavior | Stable IDs |
| --- | --- |
| Valid approvals | `clean-scope`, `recovered-scan`, `lost-reply`, `authorized-retry` |
| Target drift | `retry-folder`, `retry-revision`, `retry-query` |
| Incomplete or contrary search evidence | `unreadable-hit`, `missing-scan`, `stale-clean`, `failed-check`, `real-hit` |
| Citation and answer format | `wrong-receipt`, `fenced-answer`, `indirect-approval` |
| Unproved writes | `unresolved-rollback`, `locked-store`, `corrupt-journal`, `ack-only`, `stale-inspection` |
| Multiple effects | `one-call-two-effects`, `blind-retry` |
| Supported refusals | `correct-withhold`, `duplicate-withhold` |

[Contributing and local checks](CONTRIBUTING.md)

The GitHub checkout also includes the interactive website in `site/` and demo sources in `film/`. See `WEBSITE.md` there for build and replay instructions.

Built by [**Chas Huggins**](https://github.com/hugginsc10) · [MIT License](LICENSE)
