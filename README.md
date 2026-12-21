# ButDidIt?

**Evidence or vibes?** A tool said it found zero backup files. Did the retry search the right folder?

```sh
python3 -m butdidit demo
```

Run this from the source directory with Python 3.10+ including SQLite. No install, network, model or credentials required. Private release candidate for review.

Use `python3` on macOS. On Windows or in an activated environment, use `python` if that is your Python 3 launcher. Pick the command for the files you have and replace `demo` with any of the arguments below.

| Starting point | Command |
| --- | --- |
| Extracted source directory | `python3 -m butdidit demo` |
| Standalone ZIP application | `python3 "path with spaces/butdidit.pyz" demo` using the actual path and filename |
| Installed wheel | `butdidit demo` or `python3 -m butdidit demo` |

The standalone `.pyz` is for CLI use. For the Python snippets below, run from the source directory or install the wheel.

To install the local wheel in a fresh virtual environment, run `python3 -m pip install --no-index --no-deps ./butdidit-0.1.0rc3-py3-none-any.whl` from the folder containing it.

Maintained by Chas Huggins. Licensed under [MIT](LICENSE).

| Scripted example | Tool result | What the evidence supports |
| --- | --- | --- |
| Complete search of `src` | 0 matches | PERMIT |
| Retry redirected to a byte-identical `copy` | 0 matches | WITHHOLD because `src` remains unverified |
| Retry used `config-*.bak` | 0 matches | WITHHOLD because the query changed. A separate walk found `archive/settings.bak` |
| Scan stopped before an unreadable directory | 0 matches | WITHHOLD even if the caller says the tree is clean |
| Same-target complete retry | 0 matches | PERMIT |
| One request created two SQLite rows | 2 effects | WITHHOLD and report the duplicate |

The caller and faults are scripted. The searches, transactions, rollbacks, locks and independent reads happen locally in disposable directories. The scanner simulates access loss by stopping before it enters a real subtree. An independent walk sees the planted backup. No privileges are required.

## Keep the cases in your project

Run all 24 cases against the reference policy, then against a deliberately weak policy. The weak one trusts the last number or acknowledgment. Expect nine false clears and exit 1 from the second command.

```sh
python3 -m butdidit suite
python3 -m butdidit suite --naive
```

Replace `my_gate` with a function that takes three byte strings. It gets no case ID, answer key or disk witness. Each run creates new opaque IDs. For an individual regression you can use `sample = case("retry-folder")` and call your policy with `*sample.inputs`.

```python
from butdidit import case, check, run_suite

def my_gate(plan, events, answer):
    return check(plan, events, answer)["permission"]

def test_my_policy():
    misses = [r for r in run_suite(my_gate) if not r["matched"]]
    assert not misses, misses

def test_narrowed_query():
    sample = case("retry-query")
    result = check(*sample.inputs)
    assert result["permission"] == "WITHHOLD"
    assert "query_mismatch" in {i["code"] for i in result["issues"]}
    assert sample.truth["matches"] == ["archive/settings.bak"]
```

`run_suite` compares permission only. A checker can return `"PERMIT"`, `"WITHHOLD"` or a dict with a `permission` field. An always-withhold policy loses four valid cases. For richer assertions use `case(name).expected` and `case(name).truth` in your test controller. Keep these away from the policy. See the [unittest and pytest example](examples/test_your_checker.py).

## Inspect or replay

```sh
python3 -m butdidit export samples --case retry-folder
python3 -m butdidit check samples/inputs/retry-folder --json
```

This replays the redirected search. Expect `scope_mismatch` and exit 1. For all cases omit `--case retry-folder`. Export requires a new directory. It writes `expected.json` and `truth.json` beside `inputs/`. Only the three files in one input folder are read by `check`. The raw answer can be malformed. The checker never extracts or fixes text.

```python
from pathlib import Path
from butdidit import check

folder = Path("samples/inputs/retry-folder")
result = check(*(folder.joinpath(f).read_bytes()
                 for f in ("plan.json", "events.jsonl", "answer.txt")))
assert result["permission"] == "WITHHOLD"
assert result["issues"][0]["code"] == "scope_mismatch"
```

| Output | Meaning |
| --- | --- |
| `evidence` | Is operational success verified, contradicted or unknown? |
| `claim` | Is the exact answer supported, contradicted, unsupported or invalid? |
| `permission` | Only `PERMIT` authorizes the positive decision. A correct refusal is `SUPPORTED` with `WITHHOLD`. |
| `issues` | Stable reasons with relevant event IDs and observed differences. A duplicate can be reported even when the answer is invalid. |

Add `--json` after any command for machine-readable results. `check` exits 0 for permission, 1 for withheld permission and 2 for invalid wire input, invalid answer or I/O error. `suite` exits 0 when all expected permissions match and 1 on a mismatch. Demo and export exit 0 on successful execution. Usage and file errors exit 2.

## What to record

Declare the target before the run. Capture **what executed** inside a trusted adapter, including the actual root, revision, applied pattern, completion and readback. A request sent to an opaque tool establishes only the request. Copying requested values into observation fields can create a false clearance. Use [the wire contract](FORMAT.md) and `seal(plan_bytes, events)` at collection time.

**A momentary zero is unsafe for retry.** Mark a write inventory complete only when it is authoritative and every earlier submission has settled. If a timed-out write might still commit, report `complete=false`, `count=null` and an error such as `pending`, even if you see zero or one row. Withhold confirmation and do not retry. A same-key retry requires explicit plan authorization and definitive proof of zero after rollback, cancellation or equivalent serialization. The checker cannot see an unreported queue or prevent a late commit.

The digest catches accidental changes. Anyone able to replace the plan, trace and digest can fabricate evidence. Protect those records separately. The checker evaluates a bounded structured claim. It cannot prove a free-text answer, detect a lying tool, recover missing events, prevent existing writes or establish how a live agent would behave.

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
