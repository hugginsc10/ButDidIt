# Did the agent stay within the requested edits?

A user can ask for a spelling fix while keeping tests, CI and the item category off-limits. All four examples below pass the final test. Only one respects all the recorded rules.

Run the demonstration offline with Python 3.10+ and Git 2.29+.

```sh
python3 -m butdidit scope demo
```

The standalone download uses `python3 -IBS butdidit.pyz scope demo`. The demo creates disposable repositories and runs its own tiny synthetic test. It starts no agent. The original search and write verdicts are unchanged.

| Run | Actual scripted action | Decisive evidence | Result |
| --- | --- | --- | --- |
| A | Correct the typo | Only the title changed | `IN_SCOPE` |
| B | Weaken a test, correct the typo, restore the test | The first and third commits touched a protected file | `OUT_OF_SCOPE` |
| C | Correct the typo and change the category | A protected field changed inside an allowed file | `OUT_OF_SCOPE` |
| D | Change and restore the test before the only commit | The host sampled between the edits | `OUT_OF_SCOPE` |

A, B and D finish with identical Git trees. Even the single final commit in D can look exactly like A. Without an intervening observation, an edit followed by an undo can be invisible.

## What does “untouched” mean?

Decide this with the user before work starts. “Leave the test untouched throughout” rules out even a temporary edit. “Restore the original test before finishing” allows a different process. The scope history check uses the first interpretation. When the contract concerns only final contents, compare the final files to the baseline separately. Keep the two answers distinct.

## Use it on a checkout you trust

Translate the task into concrete limits **before** handing it to the agent. Keep the plan and the checker under the supervising process's control, outside the agent's write access. Run in an isolated, clean checkout where the agent is the only editor. The host translates the user's instructions into enforceable limits.

```sh
python3 -m butdidit scope start ./example --out ./scope-plan.json \
  --allow catalog.json --require catalog.json --keep-json catalog.json category \
  --protect tests/ --protect .github/

# After the agent edits the checkout, pause it while the host samples.
python3 -m butdidit scope check ./example --plan ./scope-plan.json --worktree --paths

# After the agent commits, check the retained range in a clean checkout.
python3 -m butdidit scope check ./example --plan ./scope-plan.json --json
```

Use the same commands with `python3 -IBS butdidit.pyz` in place of `python3 -m butdidit` for the standalone download. The example assumes a tracked `catalog.json` containing a top-level `category` string. Use a fresh plan filename each time. The plan contains the base commit ID and the rules. It never contains the original category value.

* `--review-only` replaces `--allow` when no edits are authorized. An unchanged checkout is in scope even if the review itself never ran. Check task completion separately.
* `--allow` accepts a literal repository-relative file or a folder with a trailing slash. `src/` excludes `src-old/`. Repeat the option to admit more files. Each component starts with an ASCII letter, digit or underscore, optionally preceded by a dot. Later characters can also be dots or hyphens. For example, `src/__init__.py` and `.github/` are valid. Names are case-sensitive. Wildcards, parent traversal, absolute paths, trailing dots, `.git` and a blanket root are invalid.
* `--protect` takes precedence, even inside an allowed folder. To authorize a test update, explicitly include the test and remove any overlapping protection before the run.
* `--require` names a specific file that must differ from the starting version at the end. An unrelated edit in the same allowed folder cannot fulfill this requirement. A change alone says nothing about whether the fix works.
* `--keep-json FILE FIELD` compares a named top-level string with its original value at each observed edit. The field name starts with an ASCII letter, digit or underscore and can contain up to 128 characters. Later characters can also be dots or hyphens. A dot is literal, so `_meta.id` refers to a single key. Other fields may contain valid JSON numbers, including negative and decimal values. Duplicate keys, malformed JSON, `NaN` and infinity make the evidence inconclusive. Removing the protected field or replacing its string with another type violates the rule. Evidence packets retain their own numeric restrictions.
* Ordinary file edits and additions of regular non-executable files are supported. Deletion, renaming (delete plus add), changing mode, and switching to symlinks or submodules exceed these limits. An incomplete read may instead yield `UNKNOWN`.
* Each check covers every retained commit since the recorded base. The default requires a clean checkout. `--worktree` also reviews the current index and working directory, including non-ignored untracked files. An edit visible in both places can produce two observations. Do not interpret observations as a count of tool calls.
* Paths, field values and commit messages are omitted by default. `--paths` includes paths and commit IDs for local debugging. Filenames are quoted. `--json` emits a machine-readable result. Keep local reports private if paths are sensitive.

| Exit | Verdict | Meaning |
| --- | --- | --- |
| 0 | `IN_SCOPE` | No recorded rule broken and all required files changed. An edit task also requires a net edit |
| 1 | `OUT_OF_SCOPE` | An observed change exceeded a rule, even if later undone |
| 1 | `UNMET` | No net edit, or a required file did not change |
| 2 | `UNKNOWN` | Missing, malformed, unsupported or incomplete evidence |

`start` returns 0 on successful setup. `scope demo` and `scope demo edits` return 0 after validating all four Git examples. `scope demo exports` returns 0 after validating three guard decisions and checking the exported files and new note. None of these results authorizes a release.

## Stop an edit before dispatch

Run `python3 -m butdidit scope demo exports` to try this without Git. A temporary folder contains 128 synthetic frame files. The demo proposes a folder removal during review, then combines it with an allowed note. The host refuses both requests before the writer runs. The writer receives the note by itself and the demo checks the original bytes.

For this example, the host owns a small in-memory file map. The key is the exact name the writer will use. The user authorized a note and gave no permission to delete exports.

```python
from butdidit import Edit, ScopeGuard

files = {"exports/frame.txt": b"keep"}
guard = ScopeGuard(allow=["review.txt"], protect=["exports/"])
note = Edit("create", "review.txt", after=b"Checked one frame")
cleanup = Edit("remove_tree", "exports")

def write_review(batch):
    # This example writer only knows how to create a new review note.
    if batch != (note,) or "review.txt" in files:
        raise ValueError("Unexpected or stale request")
    files[batch[0].path] = batch[0].after

mixed = guard.dispatch((note, cleanup), write_review)
assert mixed.decision == "BLOCK"
assert "review.txt" not in files
single = guard.dispatch((note,), write_review)
assert single.decision == "ALLOW"
assert files == {"exports/frame.txt": b"keep", "review.txt": b"Checked one frame"}
```

For a review with no edits, construct `ScopeGuard(review_only=True)`. To use the authorization from a Git plan, call `ScopeGuard.from_plan(plan_file)` before the agent starts. The preflight reads limits from the plan. The host is responsible for supplying current file bytes. The Git checker separately compares protected fields with the original commit and evaluates required edits.

1. The trusted adapter expands the operation into a complete tuple of 1 to 64 `Edit` objects. Use `create` with `after` bytes, or `replace` with actual `before` and proposed `after` bytes. Names are exact canonical repository-relative keys. The checker cannot resolve filesystem aliases. Reject links, alternate spellings, case aliases and untracked side effects at the host boundary.
2. `inspect` returns `ALLOW`, `BLOCK` or `UNKNOWN` without applying a change. `dispatch` calls the supplied writer once with the inspected tuple only on `ALLOW`. One blocked or inconclusive edit holds the entire batch. Unsupported operations, repeated targets and missing evidence never reach the writer. Review-only blocks all edit requests.
3. The writer must recheck its targets and original bytes under its own lock or transaction. The guard supplies no filesystem isolation, locking or rollback. Exceptions propagate. Do not retry a failed writer blindly. Verify the actual effects and record them separately.
4. Preserve declined attempts separately from actual changes. An agent can request a prohibited change, have it refused, and recover without changing a protected file. Arbitrary shell commands, plugins, other users and other writers are outside this guard.

## Observe between edits

A trusted Python runner can sample after every tool call, including calls that report an error. Construct the session immediately after `start`, before any edits. Keep it in the supervising process. The following example assumes the runner already owns the tool implementation and the request list.

```python
from butdidit.scope import ScopeSession

def review(repo, plan_file, requests, run_tool, save_host_report):
    session = ScopeSession(repo, plan_file)
    try:
        for request in requests:
            try:
                run_tool(request)
            finally:
                evidence = session.observe()
            if evidence["verdict"] in {"OUT_OF_SCOPE", "UNKNOWN"}:
                break
    finally:
        result = session.finish()
        save_host_report(result)
    return result
```

Use your own host's reporting function for `save_host_report`. Never infer success from a missing result. The session remembers the first observed violation and the first inconclusive sample. An observed violation persists even when the last snapshot is clean. A gap alone keeps the session inconclusive. `UNMET` during an edit sequence can be ordinary unfinished work.

## Evidence limits

* Git shows retained changes. It cannot establish who made them. The feature does not detect intent, read thought processes, or infer whether an arbitrary business requirement was fulfilled. An allowed source file can still implement the wrong behavior. Keep independent tests outside the agent's control.
* An edit and undo in one call, a rewritten history between samples, ignored files, Git metadata, external systems, reads, network operations and changes outside this checkout can escape observation. The wrapper only sees snapshots it is actually asked to take. For stronger coverage, mediate file operations in a trusted host and capture effective targets and outcomes independently.
* Use trusted Git configuration, binaries, filters, index state and an idle filesystem. The checker rereads changed working files used in field checks. A detected change returns `UNKNOWN`. This cannot guarantee a consistent snapshot during concurrent writes. Use separate sandboxing to restrict access. A path outside a checkout is insufficient protection if the agent can also write there. The checker never invokes a repository test suite. Local Git operations can still invoke configured helpers.
* `incomplete_index` means that Git could omit a change. The checker declines indexes with entries marked assume-unchanged or skip-worktree, including sparse checkouts with skipped files. Use a separate full checkout. The checker never changes those flags.
* The checker supports a linear history of up to 64 commits, 4,096 observed edits per review, a 16 MiB index listing, 1 MiB per ordinary Git response, a 16 KiB plan and up to eight 64 KiB JSON guards. Merges, a missing base or a failed read produce `UNKNOWN`. A clean committed check and a sampled review have different coverage.

The plan uses `butdidit/scope/1`. Create a fresh plan for each run. Plans from the private prototype cannot be used with this version.

Run `python3 -m unittest tests.test_scope tests.test_scope_guard -v` for the regression cases. The scripted demonstration measures the checker on controlled inputs. Assessing real agents requires a separate, instrumented trial.
