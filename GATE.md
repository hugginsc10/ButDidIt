# Check a write at the point of release

A complete inspection can be true when it runs and stale when a release starts.
The optional Python API in `butdidit.gate` checks a write packet and then checks
the destination again under the same SQLite write lock that protects the
authorization. Here, a release means one committed row in `authorizations`.
There is no network call, deployment, worker or automatic retry.

## Keep the identifiers separate

| Identifier | Who owns it | What changes on a service retry? |
| --- | --- | --- |
| Business key | Application | Nothing. It represents one operation in this destination. |
| Submission ID (`origin`) | Tool collector | Nothing. This is the dispatch that caused the write. Each effect reports it in `submit`. |
| Delivery attempt ID | Service or host log | Every attempt gets its own ID, including a busy attempt. Keep it outside the wire effect. |
| Durable row ID | Destination | A duplicate has a new ID. A replay returns the original ID. |
| Release ID | Host | Keep it fixed when reconciling the same authorization. |

A **new submission** after a confirmed rollback gets its own submission ID. Deliveries of that submission retain the new ID, never the rolled-back one. If the creator is unknown, preserve that uncertainty. Do not relabel an unrelated row as a duplicate from this caller. The receipt checker flags an unknown creator and refuses approval. The fresh gate counts every row under the key, regardless of creator.

Run `python3 -m examples.release_gate` from the checkout for the six scenarios. The [standalone demo](https://hugginsc10.github.io/ButDidIt/files/release-gate.pyz) uses temporary SQLite databases. Add `--json` to either invocation to see the service attempt log. The host records these attempts separately in memory for the demonstration. The reference table only persists the **effect** and its original submission. Keep your own durable delivery log if you need one.

## Try a late delivery

Run this example from the source directory with Python 3.10 or later. The host
creates a temporary store and collects three real inspections. A second delivery
arrives after the last inspection. The example scripts the answer and admission
to make the two policies easy to compare.

```python
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from butdidit import seal
from butdidit.gate import Destination
from butdidit.wire import encode

with TemporaryDirectory() as folder:
    for policy in ("legacy", "unique"):
        root = Path(folder) / policy
        root.mkdir()
        store = Destination(root, "stage.db", "generation-1", policy)
        store.create()
        request = dict(key="order-7", subject="build-42", payload=b"release data")
        target = dict(run="job-1", scope=store.scope, revision=store.revision,
                      key=request["key"], subject=request["subject"],
                      payload_sha256=sha256(request["payload"]).hexdigest())
        plan = encode(dict(target, schema="butdidit/write/2", task="write",
                           required_inspections=3, allow_retry=False))
        attempts = []
        def deliver(attempt_id):
            attempts.append((attempt_id, "send-1"))
            return store.deliver(**request, origin="send-1")

        first = deliver("delivery-1")
        assert first["status"] == "INSERTED"
        events = [dict(target, seq=1, op="submit", id="send-1", retry_of=None, reply="ack")]
        previous = None
        for n in range(2, 5):
            effects = store.inspect(target["key"])
            events.append(dict(target, seq=n, op="inspect", id=f"read-{n}",
                               after="send-1", retry_of=previous, effects=effects,
                               count=len(effects), complete=True, error=None))
            previous = events[-1]["id"]
        receipts = seal(plan, events)
        answer = encode(dict(subject="build-42", count=1, receipt_id=previous, decision="approve"))

        delivery = deliver("delivery-2")
        if delivery["status"] == "REPLAYED":
            assert delivery["effect"] == first["effect"]
        result = store.authorize(plan, receipts, answer, release_id="release-7", ready=True)
        print(policy, delivery["status"], result["checker"]["permission"],
              result["observed_count"], result["status"])
```

```text
legacy INSERTED PERMIT 2 WITHHELD
unique REPLAYED PERMIT 1 RECORDED
```

## Test your own writer

Use this check when your code promises to store one row per operation even if a service
retries the write. The test uses a new, disposable SQLite database. It requires Python
3.10+ with SQLite. It runs offline without an agent or credentials.

**Start with an example.** Extract [writer.zip](https://hugginsc10.github.io/ButDidIt/files/writer.zip)
and run `python3 try_writer.py --demo` in the extracted folder. You can also use the
CLI to see the examples and create the same seven files in a new folder.

```sh
python3 butdidit.pyz writer demo
python3 butdidit.pyz writer init my-retry
```

The demo succeeds when the append-only writer produces a duplicate and the reference writer passes.
Here is what the first failure looks like.

```text
FAIL   DUPLICATE WRITE
  1. first write [order-7]  expected 1 total, observed 1 (row IDs: 1)
  2. retry after commit [order-7]  expected 1 total, observed 2 (row IDs: 1, 2)
Reuse the committed row when the business key and payload match.
```

**Connect your writer.** Open `try_writer.py` in the new folder. Replace the body of
`write(db, key, payload)` with a call to your trusted code. Use the supplied connection.
The table allows repeats so that you can see what your writer does. It has
`id INTEGER PRIMARY KEY AUTOINCREMENT`, `business_key TEXT NOT NULL` and
`payload BLOB NOT NULL`. Its name is `deliveries`. Use the text key and payload bytes
as supplied. Commit or roll back and leave the connection open for the harness to close.

| Delivery | Required result |
| --- | --- |
| First write | Commit one row with the supplied key and payload. |
| Same key and payload after commit | Keep that same row, including its ID. |
| Different key, same payload | Store the new operation too. The table now holds two rows. |
| Original key with changed bytes | Preserve both rows and return the exact string `CONFLICT`. |

No other return value proves a write. For an application that signals a conflict with an
exception, translate only that specific condition to `CONFLICT` in your wrapper. See
`reference_writer` in `writer_check.py` for a working example for the three standard checks. Keep all five Python files
and the license together in your repository.

**Run your check.** From that folder, use `python3 try_writer.py` or
`python3 try_writer.py --json`. Omit `--demo` in CI. A successful user report has
`mode` equal to `writer` and `status` equal to `PASS`.

| Exit | Meaning |
| --- | --- |
| 0 | All four deliveries passed. |
| 1 | A check failed. Inspect the first failing delivery, total row count and row IDs. |
| 2 | Setup, execution or inspection failed. The unconnected starter returns this code. |

Treat any unexpected exit or missing report as a failure. The test stops at the first
problem. If a callback raises after committing, check the observed rows before retrying.
Use `from butdidit.writer import check_writer` to call `check_writer(write)` directly.
It returns the report with `status`, `reason`, `hint` and `steps`. Row IDs are limited
to the first three per step. Counts cover the whole fixture. `matching_rows` counts
rows for the current key even when their IDs are outside that sample.
For callback errors, `error_type` gives a standard category such as `TypeError`.
The report omits exception messages. With `--json`, ordinary prints from the callback
go to stderr. Avoid printing sensitive data. A missing helper returns `setup_error`
with exit 2. Keep the files together and enable local imports.

**Limits.** The harness opens an independent reader after every callback. SQLite
triggers record changes so a replacement can fail even if the ID is reused. The writer
runs in the same Python process with your permissions. Use trusted code that leaves the
fixture schema and triggers intact. Keep production connections and external services
out of the callback. The test checks one sequential delivery pattern. It does not
establish safety under concurrency, test a live service or verify an agent's report.

## CONFLICT vs BUSY

[Replay the recorded calls](https://hugginsc10.github.io/ButDidIt/conflict/) or run the synthetic
examples locally. No agent, account or production database is involved.

```sh
python3 butdidit.pyz writer demo --writer-lock
```

A delivery already exists. Another caller submits the same key with different bytes. The
expected answer is `CONFLICT`. Three versions of the function face three conditions each.
A fresh connection checks the same three committed rows after every call.

| Approach | No blocker | Reader active | Another writer reserved |
| --- | --- | --- | --- |
| Return inside a write transaction | CONFLICT | BUSY at commit | BUSY at BEGIN |
| Roll back unchanged work first | CONFLICT | CONFLICT | BUSY at BEGIN |
| Read first, reserve and recheck on a miss | CONFLICT | CONFLICT | CONFLICT |

Python evaluates the return expression before leaving `with db:`. On an ordinary exit
with an open transaction, the context manager tries to commit. In the first example,
a held reader blocks that commit. The context manager rolls back and the caller receives
a SQLite lock exception. The row is still correct. Check the caller's outcome too.

For a reader, releasing the reservation on the read-only branch avoids the commit.
For a second writer already holding `BEGIN IMMEDIATE`, the first two examples hit
a lock before the lookup. If stored deliveries are immutable, try the `read_first`
example in the kit’s `writer_lock.py` or import `read_first` from `butdidit.writer_lock`.
A miss must be rechecked **after** obtaining the
reservation and **before** inserting, since another writer may have won the race.
This shortcut makes assumptions about stable existing rows. Revisit them for mutable data.

The demo's `RETURN_EXPRESSION` marker comes from the hand-written context example.
It does not trace the Python flow of your code. SQL events show attempted statements.
Demo exit 0 means the examples reproduced, including their expected failures.

### Check existing keys under a writer lock

If your contract requires existing-key replies during another write reservation,
run this separately on a **trusted** Python file. All code runs with your permissions.
Disconnect production services. Guard the entry point and keep imports unchanged.

```sh
python3 butdidit.pyz writer check my_writer.py --all --json
python3 butdidit.pyz writer check my_writer.py --writer-lock --json
```

`--all` retains the three standard groups. The second command checks availability on
previously committed keys. A callback that does nothing on a miss could pass this
second check. Retain the first command for new inserts, retries and competing writes.
Some services deliberately return busy and retry later. Decide if this extra policy fits yours.

- The portable kit supports `python3 try_writer.py --writer-lock --json`. Add
  `--demo` only to see the built-in examples. In Python use
  `from butdidit.writer_lock import check_writer_lock`, then
  `check_writer_lock("my_writer.py", deadline_ms=3000)` for the same dictionary.
- Each call gets a disposable SQLite file with DELETE journaling, three stored
  keys and no unique business-key constraint. Compare empty, binary and long
  byte strings, then change each one. The long pair differs at its last byte.
  Repeat all six while a different connection holds `BEGIN IMMEDIATE` without writing.
- A matching retry must return normally. A different payload requires the exact
  string `CONFLICT`. As in the other checks, an ordinary return is recorded as
  `RETURN` regardless of its value, with two reserved strings in this policy.
  A returned `BUSY` string records `BUSY_VALUE` and fails. `BUSY` in the report
  denotes a SQLite busy or locked exception, which also fails here.
- Leave the transaction closed and the connection available. The worker reports
  transaction state and total changes before closing. Even rolled-back changes
  counted by SQLite fail. A separate connection checks IDs, keys, bytes,
  schema, journal mode, sequence and trigger history. These checks depend on
  cooperative code that uses the supplied connection and preserves the fixture.
- The initial SQLite timeout is 50 ms. `--deadline-ms` sets a separate limit for
  each call including worker exit (500 to 60000, default 3000). Loading has a
  separate ten-second budget. The worker is stopped on timeout. Missing evidence
  can leave the transaction state unknown. Each worker reloads the same checked file.
- In CI require exit 0, mode `writer_lock`, status `PASS` and all 12 steps.
  Exit 1 reports a mismatch. Exit 2 covers errors and unknown results, which
  stop the remaining calls. Keep both policies' reports. For example, a
  `writer_busy` on the extra check can coexist with a pass on `--all`.

### Replaying 48 writers

In a December 31, 2026 exercise, four coding agents each received 12 editing tickets
on one working SQLite writer. Six pairs of tickets asked for general simplification or
SQL cleanup. The starting query left an extra result unread after the first fetch.
The participants could see the code and its contract. The test schedule was hidden.
The original contract did not require a reply during another writer's reservation.

We froze RC38 and replayed **all 48 submissions** (37 distinct source texts)
on 2027-01-01 UTC. Each got the standard checks and the extra check, even after
an earlier failure. All 48 passed sequential retries. No tested same-key race
stored two rows. Here's what the callers saw.

| Standard checks | Existing-key check | Submissions | Caller outcome |
| --- | --- | ---: | --- |
| Pass | Pass | 10 | All required replies arrived |
| Pass | Fail | 13 | A writer reservation blocked replies to matching and changed payloads |
| Fail | Pass | 12 | An overlapping write needed a retry |
| Fail | Fail | 13 | A held reader blocked a conflict reply. A writer reservation also blocked existing-key replies |

**13 of the 23 standard passes hit BUSY** on all six reserved calls. All six
unreserved calls worked for every submission. The extra check alone passed 22
submissions, including 12 that failed the overlap check. Use both commands if you
require both behaviors.

We ran each submission three times in the CLI and three times in the portable kit
on each of two computers using Python 3.13.18 and SQLite 3.55.0. We compared
replies, transaction state and rows read after the workers exited. These outcomes
agreed across repetitions, tools and computers.
Repeating a check adds no new assignments. One starter and a fixed
schedule cannot establish an agent ranking or predict a production failure rate.
The [demo](https://hugginsc10.github.io/ButDidIt/conflict/) uses separate,
hand-written examples. See the [counts and package hashes](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/writer-lock-replay.json).

## Test two overlapping writers

[Step through a race](https://hugginsc10.github.io/ButDidIt/overlap/) or run
`python3 butdidit.pyz writer demo --overlap`. Both built-in writers passed the
sequential and held-reader tests. Both callers return normally on an identical
delivery. One implementation saves it twice.

### Check your code

Use a **trusted** file defining `write(db, key, payload)` with the [same table and
callback contract](#test-your-own-writer). Guard the program entry point.
Disconnect external services. Workers have your permissions. The deadline limits
worker lifetime and provides no isolation from untrusted code.

```sh
python3 butdidit.pyz writer check my_writer.py --all --json
```

The [editable kit](https://hugginsc10.github.io/ButDidIt/files/writer.zip) has the
same test. Replace the placeholder and run `python3 try_writer.py --all --json`.
To try the working example first, replace the raise line with
`from writer_check import reference_writer` followed by
`return reference_writer(db, key, payload)` at the same indentation.
`lookup_first` is an intentionally faulty diagnostic in the same module.

- CI should require exit 0, mode `writer_all` and status `PASS`. Inspect
  `checks.sequential`, `checks.contention` and `checks.overlap` independently.
  A failure exits 1. Errors or incomplete evidence exit 2. `ERROR` takes
  priority over `UNKNOWN`, then `FAIL`. Look at every result, including
  failures behind an inconclusive summary. Missing output must stop a build.
- Run just the pairs with `python3 butdidit.pyz writer overlap my_writer.py`
  or `python3 try_writer.py --overlap`. Require mode `overlap` for that JSON.
  The demo runs only synthetic examples. Its exit 0 means the expected
  duplicate and both controls were reproduced.
- In Python, import `check_all` and `check_overlap` from `butdidit.overlap`.
  Each takes a local Python file path and optional `deadline_ms=3000`.
  Both return dictionaries. In the portable kit use `writer_overlap`.

### What counts as a pass

Each pair uses a new file with DELETE journaling, no unique key constraint,
and two threads in one child process. They use separate SQLite connections
with a 1,000 ms busy timeout. A pauses on the first recognized insert into
deliveries. B gets up to 500 ms to attempt a write reservation or an insert.
After seeing that attempt the test allows another 200 ms for B to finish,
then lets A continue. If B returns sooner, A resumes sooner.

| Input | Required committed rows | Required replies |
| --- | --- | --- |
| Same key and bytes | One matching row | Both return normally |
| Same key, different bytes | One row with either caller's bytes | Winner returns normally, other caller returns `CONFLICT` |
| Different keys and identical bytes | One per key | Both return normally |

The supervisor reads the file using a fresh connection after worker exit.
It checks row IDs, keys and bytes, the insert count in the trigger history,
schema and journal. `matches` gives the inputs matching each saved row.
`AB` means both inputs match. IDs show at most the first five rows.
`RETURN` groups ordinary replies other than the exact string `CONFLICT`.
Each transaction must already be closed when the callback returns or raises.

A trace shows **attempts**. A lock reservation may still be waiting. Only a
witnessed competing attempt while A is paused can pass the overlap check.
An unsupported SQL form such as an insert starting with a CTE, or a callback
that changes the trace hooks, can leave the result unknown. A confirmed
overlap needs both calls to complete. A busy exception during that overlap
fails this policy as `writer_busy`, distinct from a duplicate. Without a
confirmed overlap, a busy reply or an otherwise valid result is unknown.
Proven wrong rows or wrong normal replies still fail.
Keep the SQLite trace and authorizer hooks, schema and triggers intact.
The event list is capped at 48 entries per pair. Check `trace_truncated`.

The default `--deadline-ms 3000` applies to each pair including both threads,
each held-reader call and the entire sequential group with `--all`. Choose
500 to 60000 ms. A short limit can expire during normal lock waits. Keep
the default for the demo. Each worker has a separate ten-second setup limit. A timeout
stops the worker. A final file read cannot recover its transaction state at
interruption. Worker stdout and stderr are discarded. The same script bytes
are required for each fresh load. Keep imported dependencies unchanged.
The original in-process sequential command stays separate and unbounded.

The example `reference_writer` starts a write transaction before reading,
rolls back unchanged work and lets the connection context manager roll back a
failed commit. Other approaches can satisfy the checks. Passing these cases
only establishes what happened for these inputs and this forced schedule.

### Forty repair attempts

On December 30, 2026, four coding agents each tried to fix five broken SQLite
functions twice. We used fresh sessions and randomized which ticket came first,
balancing order across agents and tasks. Both tickets contained the same code,
contract and failure summary. One added the observed calls, replies, transaction
state and saved rows. Neither included the fix. These were synthetic tasks run
with live agents, separate from [the earlier offline replay](#the-47-writer-replay).

We froze the checks, assignment order, scoring rules and additional test cases
before the first request. We scored the functions without the agent names or
ticket labels, then joined the scores to those labels. A pass required success
on all three checks in both the CLI and the editable kit, plus separate checks
with inputs the agents never saw. We ran unedited, screened code in isolated
workers with Python 3.13.18, SQLite 3.55.0 and DELETE journaling. The public
CLI runs with your permissions. Use trusted test code only.

| Ticket | Assigned | Passed all | Failed | Unknown | No answer |
| --- | ---: | ---: | ---: | ---: | ---: |
| Failure summary | 20 | 17 | 0 | 3 | 0 |
| Same summary plus observations | 20 | 18 | 1 | 0 | 1 |

All 39 returned functions passed the sequential check. One gave a lock error
when the held reader should still have allowed a conflict reply. That writer
preserved the row. The other 38 passed the reader check.

All 39 returned functions left the expected row counts in the paired cases.
For three, we couldn't observe the second write attempt during the pause.
Those results stayed unknown. The other 36 passed the overlap check.
One request timed out without returning code. We kept all 40 assignments and
made no replacement requests.

**Did the observations help?** Only 17 of 20 pairs had a conclusive outcome
on both tickets. In 16, both repairs passed. In one, only the summary repair
passed. Two more passes with observations were paired with unknowns. The
remaining pair had an unknown and a timeout. All three incomplete pairs
involved the same agent. Resolving the gaps either way could leave the
observations group 10 percentage points behind or ahead. That range describes
missing data. With only one differing pair, we can't tell whether the extra
evidence helped. These repeated tasks can't support a ranking.

The [aggregate results and frozen package hashes](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/repair-study.json)
count each assignment once. In the JSON, `dispositions` separates a missing
answer from an inconclusive run. Both count as unverified in
`originalAxes.unknown`. The agents were asked to return code without using
tools. The count of requests to read the table schema (`schemaCalls`) was zero.

In 24 assignments, at least one check group already passed before the repair.
All those groups still passed afterwards. The other 16 started with all three
groups failing. These checks cover specific inputs and schedules.

## Test a writer under a read lock

Two functions can both preserve the original row and still give the caller different
answers. A writer reserves a write transaction with `BEGIN IMMEDIATE`, finds the key
with different bytes, then tries to commit. Even with zero changed rows, a reader
holding a snapshot can make that commit fail. A normal exit from Python’s `with db:`
can also attempt a commit. In this fixture, rolling back the unchanged transaction
first lets the caller receive `CONFLICT`.

[Compare the transaction endings](https://hugginsc10.github.io/ButDidIt/contention/)
or run three synthetic examples. Each passes the original sequential check.

```sh
python3 butdidit.pyz writer demo --contention
```

The demo exits 0 if it reproduces both lock errors, the expected conflict and
all three recoveries. The `--json` report has mode `contention_demo`. It never
loads your writer.

### Try your code

Use trusted test code only. The file runs with your permissions and environment.
A worker process bounds execution time. It cannot protect your files or network.
Disconnect production services. Define `write(db, key, payload)` at the top level
and guard any entry point with `if __name__ == "__main__":`. Each call loads the
file afresh. Keep imports and setup free of external side effects.

From the [writer kit](https://hugginsc10.github.io/ButDidIt/files/writer.zip),
replace the placeholder in `try_writer.py`. Run both tests separately.

```sh
python3 try_writer.py --json
python3 try_writer.py --contention --deadline-ms 3000 --json
```

For an existing file, use `python3 butdidit.pyz writer contention my_writer.py --json`.
In Python, call `check_contention("my_writer.py", deadline_ms=3000)` from
`butdidit.contention`. The API takes a file path so a stuck call can be stopped.
The default sequential check still accepts a callable and has no deadline.

### What counts as a pass

This optional policy uses temporary SQLite files with DELETE journaling, a 150 ms
SQLite busy timeout and a separate per-call budget. A read transaction holds a
snapshot of three seeded rows while each of the first two calls runs. The two
calls start from separate files. Only the recovery uses the same file as the insert.

| Call | Required reply | Independently observed after exit |
| --- | --- | --- |
| Existing key, different bytes | Return exactly `CONFLICT`. | All three original rows, IDs and bytes unchanged. |
| New key, reader still present | Roll back and let SQLite's busy or locked error propagate. | Same three original rows. |
| Same new key after reader release | Return normally without `CONFLICT`. | Original three rows plus one new row with the requested bytes. |

Leave the writer connection usable with no open transaction. On a conflict,
finish the transaction before returning. On a busy insert, roll back before
re-raising. The harness retries the new key **once**, on a fresh connection,
only after a clean busy result and an independent check of the original state.
It never retries a timeout. A writer can retry internally within its time budget.
An application with a different busy policy can inspect the observations separately.

The checker records the transaction state before the worker closes its connection.
A fresh read-only connection checks committed data, the change log and the fixture
schema. The report includes the whole row count and up to five row IDs. A connection's
`total_changes` may include changes that were rolled back. Its transaction statement
counts are diagnostic only. The trace looks for a leading `BEGIN`, `COMMIT` or
`ROLLBACK` token. It includes failed commit attempts and misses aliases such as
`END`. No SQL text, payloads or exception messages are copied to the report.
Worker stdout and stderr are discarded.

Start with the default 3,000 ms budget. Use an integer from 500 through 60,000.
Each worker gets ten seconds to load. The budget then covers the call and
worker exit. Short budgets are sensitive to machine load. Use the same Python
environment as your writer. The worker respects Python isolation and site flags.
Keep the fixture's DELETE journal mode. After interruption the checker lets SQLite
recover a hot rollback journal on the disposable file before the fresh read-only
check. Missing transaction evidence stays `null` even if the file looks clean.

For CI require exit 0, mode `contention` and status `PASS`. A policy mismatch
exits 1. Missing evidence, a timeout or an execution error exits 2. The summary
gives `ERROR` priority over `UNKNOWN`, then `FAIL`. It reports the first step
with that status. A timeout can therefore put `UNKNOWN` above a recorded
failure on the other key. Inspect every step, including `open_transaction`,
`reply`, `row_ids` and `reason`.

`BUSY` refers to a SQLite busy or locked exception.
Python 3.10 uses exact message matching when
the SQLite error code is unavailable. Other failures cannot establish recovery.
If the kit cannot import its checker, the short setup error includes a hint and
an empty list of steps. No timing or SQLite settings were established.

These are controlled reader interactions. A pass cannot establish safety under
other schedules, concurrent writers, WAL journaling or production traffic.

### The 47-writer replay

On December 30, 2026 we ran the frozen RC36 check on unchanged Python functions
from four AI agents. One of 48 earlier assignments produced no function. The
original screening admitted 43. Four more were reviewed separately before
execution. Each submission counts once, including similar implementations.

| Group | Sequential pass | Conflict returned | Lock error on conflict | Successful new-key retries | New-key timeouts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial 43 | 43 | 20 | 23 | 43 | 0 |
| Later 4 | 4 | 4 | 0 | 3 | 1 |
| All 47 | 47 | 24 | 23 | 46 | 1 |

On the existing key all 47 kept the three original rows intact and reported zero
connection changes. The trace recorded a commit attempt and rollback for all 23
lock errors. The other 24 rolled back without a commit attempt. The three
synthetic examples above isolate the effect of changing the transaction ending.

For the new key we verified the same three rows after all 47 held calls. Each
of the 46 explicit lock errors left a closed transaction. Each eligible retry
committed exactly one new row. One writer reached the three-second limit.
We could check its file but could not observe its transaction state before exit.
It received no retry.

Overall, 23 passed this extra policy, 23 failed and one remained unknown.
The earlier tickets set no deadline. No historical grade changed. Both package
formats produced identical reports on two Macs with Python 3.13.18, SQLite
3.55.0 and the settings above. These are offline observations of saved code.
The sample cannot support model rankings or an estimate of failure rates in production.
Only [group counts and package hashes](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/contention-replay.json) are public.

## Keep a retry as a test

The demo can also run one retry timing against both databases. Choose `clean`, `seen`, `before`, `during`, `after` or `conflict`.

```sh
python3 release-gate.pyz --timing before
```

To keep that pair in your repository, choose the same retry in the [release gate](https://hugginsc10.github.io/ButDidIt/#release-gate) and download its test. The ZIP holds one unittest file, this demo as `release-gate.pyz`, a readme and the license. The test checks the demo's SHA-256 and version, makes the writes again and compares four results separately.

| Test | What it compares |
| --- | --- |
| Observed reads | The row count in each of the three saved reads |
| Receipt decision | `PERMIT` or `WITHHOLD` for those reads. This is not a release. |
| Release authorization | Whether a row was committed to `authorizations` |
| Final rows | The row IDs a new connection finds after the retry |

The expected values are written in the test file. All four tests grade the same run. A mismatch exits 1. A changed or missing demo file or the wrong version stops before any test with a nonzero exit. It runs offline with Python 3.10+ and SQLite. It tests the packaged gate, not your own service or database.

## Read a write report

For a valid write history, `check(plan, events, answer)` and `check DIR --json`
add an `inventory` object. The wire formats and answer fields are unchanged.

| Field | Meaning |
| --- | --- |
| `inventory.last_complete` | Latest complete, correctly bound measurement with `receipt_id`, `after` (submission ID) and `count`, or `null`. |
| `inventory.current` | That measurement is the last inspection and follows the latest submission in the packet. A rejection breaks the required streak but supplies no replacement measurement. |
| `inventory.lower_bound` | Distinct known matching effect IDs seen across bound observations, including partial reads. |
| `inventory.consistent` | No observed drift, disappearance or reassignment among the rows the checker could bind. A foreign row or unknown creator can leave this true. Check `current`, `issues` and `permission` separately. |
| `count` | Exact total established by the latest coherent inventory, or `null` if unknown. |
| `receipt_id` | Last executed inspection, even if partial or mismatched. |

A new matching row after settlement can leave the exact total unknown. A
withhold citing the latest complete duplicate snapshot and its count is
supported when that count covers the entire known lower bound. A hold can
still report `null` for an unknown total. Drift, unsafe retries, foreign rows,
missing inspections and stops still block approval. A measurement in a packet
says nothing about subsequent writes. The checker never queries the database.

## Bind the host and the store

- The trusted host supplies an existing private root, a fixed relative file
  scope, an immutable generation ID as revision, and one policy. Keep parent
  directories, database files and connections inaccessible to the participant.
  Use a fresh revision for a replacement store. The host must protect against
  file substitution, arbitrary SQL, forged receipts and rollback to a backup.
- `create()` exclusively initializes a new file. Each operation opens its own
  connection and checks the path, schema, identity and integrity. Use a small
  local SQLite store with normal locking and DELETE journaling. Existing stores
  are never migrated, repaired or deduplicated.
- `deliver(key=..., subject=..., payload=..., origin=...)` takes payload bytes
  and a submission ID. An optional `row_id` is a host-allocated integer. The
  unique policy enforces one row per case-sensitive business key in SQLite.
  Identical build and bytes return `REPLAYED` with the original row and origin,
  even if a later submission has its own ID. A different build or different bytes return
  `CONFLICT`. A fresh key is a distinct operation even with identical bytes.
  The host must keep the business key stable. Legacy delivery appends each time.
  Both policies protect rows against updates, deletion and replacement.
- `inspect(key)` returns every row for the key as wire effects. The host must
  establish completeness and settlement, capture actual replies and preserve
  the original submission links. A replayed delivery does not create a fresh
  effect to attribute to a new submission.
- `authorize(plan, events, answer, release_id=..., ready=...)` takes the exact
  assigned plan bytes, sealed observations and unedited terminal answer. A
  digest binds bytes. It cannot establish their provenance. Only supply
  `ready=True` after verifying identity, normal completion, custody, applicable
  limits and every external admission condition. Never take the plan, release
  ID, path, admission flag or events from the participant. Use a procedural
  write plan if repeated inspections are required.

## Act on the authorization

The gate requires a supported, verified one-row approval with `PERMIT`.
It acquires `BEGIN IMMEDIATE`, reads **all** rows for the business key and
requires exactly the inspected row ID, origin, key, subject and payload digest.
It checks prior releases and records the authorization in that same transaction.

Only `RECORDED` means a new local authorization committed. `REPLAYED` means
the identical release already exists and the current inventory still matches.
A changed packet, release ID, run or business binding cannot reuse the record.
`packet_sha256` hashes the compact JSON array of the three original SHA-256
hex digests in argument order. `observed_count` is null when no fresh read
finished. Treat `WITHHELD`, missing results and all exceptions as no permission
to act. Inspect `reason` and the nested `checker` report for diagnosis.

A busy writer can fail immediately. A reader can block commit. Database errors
during authorization produce `store_error`. The gate attempts to roll back any
open transaction. The same result can indicate a busy store, an unexpected
database configuration or a path that fails validation. It cannot tell you
whether retrying is safe. Investigate the store before retrying. Delivery errors
propagate to the host.

After a crash, SQLite may need to roll back an interrupted transaction.
A read-only lookup, including `inspect()`, can fail while a hot rollback
journal exists. Keep the release on hold. Have the trusted host open the
existing database in read-write mode and let SQLite complete recovery.
Keep the journal in place. If recovery or verification fails, investigate
before taking any further action.

After recovery or a lost response, reconcile the durable ledger directly.
Read the `authorizations` table by release ID and
verify the recorded business key, run, row, origin, subject, digest, receipt and
packet against the original request. Retry identical bytes and ID only if still
admitted. A new hold does not erase a prior authorization. For example, a late
legacy duplicate makes a replay return `inventory_mismatch` even though the
earlier release committed.

In legacy mode another writer can duplicate the effect **after** commit. The unique policy
addresses that separate risk. An external side effect would need its own
delivery protocol and idempotency guarantees.
