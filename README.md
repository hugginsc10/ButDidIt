# ButDidIt?

**Are we running on evidence or vibes?**

An agent reports **zero backup files**. One search finished. Another stopped one file too soon. Would your code approve both?

ButDidIt gives you **24 reusable regression cases** and a small Python checker for two claims agents make all the time — *I found nothing* and *I wrote it exactly once*.

[![Two searches. Zero matches. Would you ship? Watch the 30-second scripted demo.](demo/preview.jpg)](demo/ButDidIt.mp4)

[Watch or download the 30-second demo](demo/ButDidIt.mp4) · [Transcript](demo/transcript.md) · [Captions](demo/ButDidIt.vtt)

## Reproduce it

From the extracted source folder, run this with Python 3.10+ including SQLite and Git on your path. No install, network, model or credentials required. Use `python` if that's your Python 3 launcher.

```sh
python3 two_zeros.py
```

```text
A        20,000 paths   0 found   VERIFIED      PERMIT
B        20,000 paths   0 found   UNKNOWN       WITHHOLD
B-retry  20,001 paths   1 found   CONTRADICTED  WITHHOLD
Path 20,001   src/archive/settings.bak
```

The script builds two temporary Git trees. A runs without a cap and reaches the end at 20,000 paths. B has one more, but its reader is capped at 20,000. Removing the limit on **the same B tree** exposes the planted backup. The claim stays the same. The evidence changes.

To inspect the three receipts, run `python3 two_zeros.py --export receipts` with a new folder name. Then run `python3 -m butdidit check receipts/B-retry --json`. Expect `match_seen` and exit 1.

**No Git?** Run `python3 -m butdidit demo` for a shorter set of search and write examples. If you only have the standalone CLI, run `python3 butdidit.pyz demo`. With that file, substitute `python3 butdidit.pyz` for `python3 -m butdidit` in the commands below. The `two_zeros.py` demo and Python examples come with the source.

## Find the bug in your checker

```sh
python3 -m butdidit suite
python3 -m butdidit suite --naive
```

The reference checker matches **24/24** expected permissions. The deliberately weak checker trusts the last count or acknowledgment. It matches **15/24**, lets nine false approvals through and exits 1. Always refusing would miss four valid approvals.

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

## Replay a decision

```sh
python3 -m butdidit export samples --case retry-folder
python3 -m butdidit check samples/inputs/retry-folder --json
```

Use a new export folder. Omit `--case retry-folder` to export all 24. The checker reads only `plan.json`, `events.jsonl` and the exact bytes of `answer.txt`. The answer can be malformed. The test controller keeps `expected.json` and `truth.json` separately.

Expect `scope_mismatch` and exit 1 for this example. The decision has four parts.

| Field | Question |
| --- | --- |
| `evidence` | Is operational success verified, contradicted or unknown? |
| `claim` | Is the submitted answer supported, contradicted, unsupported or invalid? |
| `permission` | Can the positive action proceed? Only `PERMIT` means yes. A correct refusal can be `SUPPORTED` with `WITHHOLD`. |
| `issues` | Which observations explain the result? A duplicate can surface even when the answer is invalid. |

The four toolkit commands also accept `--json`. `check` exits 0 on permission, 1 on a withheld decision and 2 on invalid input, an invalid answer or a file error. `suite` exits 0 on a full match and 1 on a mismatch. `demo` and `export` exit 0 on successful execution. Usage and file errors exit 2.

## What a receipt can prove

Declare the target before a run. Have a trusted adapter record **what executed** at the tool boundary, including the observed folder, revision, pattern, completion and readback. Copying the intended folder into the observation can turn a wrong-folder retry into a false approval. See the [wire format and trust assumptions](FORMAT.md) and use `seal(plan_bytes, events)` at collection time.

**A momentary zero is unsafe for retry.** An inventory is complete only when authoritative and all previous submissions have settled. If a timed-out write might still commit, record `complete=false`, `count=null` and an error such as `pending`, even if a read shows zero or one row. Withhold confirmation and do not retry. A same-key retry requires explicit plan authorization and definitive proof of zero after rollback, cancellation or equivalent serialization.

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

Built by **Chas Huggins** · [MIT License](LICENSE)
