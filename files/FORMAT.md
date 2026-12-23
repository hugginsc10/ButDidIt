# ButDidIt receipt formats

One trusted controller declares a plan. A single adapter records a serial run on an immutable search snapshot or a single-writer, append-only destination. The caller supplies the original answer. Store those three byte strings separately. The disposable fixtures implement this contract for testing. They are not a production collector.

## Encoding

Use strict UTF-8 JSON objects. The fields listed below are exact and required. Extra fields, repeated keys at any depth, BOMs, invalid UTF-8, floats, negative numbers, negative zero and non-finite numbers are invalid. Integers range from 0 through 2147483647. Booleans are never integers. Object order is irrelevant. Whitespace around a single object is allowed.

* `id` means a case-sensitive ASCII string matching `[A-Za-z0-9][A-Za-z0-9_.-]{0,127}` in full. Receipt IDs are unique within one run. Use fresh, opaque run and receipt IDs.
* `scope` is a relative logical location, at most 256 characters. In `butdidit/1` and `butdidit/write/2` it is one or more `id` components joined with `/`. The scan-only extension below also supports the pinned root and dot-prefixed names.
* `query` is a case-sensitive basename glob, 1–128 ASCII characters from `[-A-Za-z0-9_.*?]`. Here `*` matches zero or more characters and `?` matches one. Search all files recursively, including hidden files. Define a stable traversal without symlinks or cycles. If an entry cannot be examined, report an incomplete search.
* `payload_sha256` is the lowercase 64-hex SHA-256 of the approved payload bytes. Compare it with the digest computed from executed and stored bytes.

## Scan scopes and compatibility

`butdidit/1.1` extends **scan** plans and their events. A single `.` as the entire scope names the pinned root. Each directory component can start with one optional dot followed by an `id`, with a maximum of 128 characters including the dot. Examples include `.github` and `src/.config/rules`. Empty components, absolute paths, backslashes, `..`, `./src` and `src/.` are invalid. Compare scopes exactly. Never normalize an alias into a match.

Use `butdidit/1` for ordinary writes and for compatibility with older readers on ordinary scans. For writes requiring a sequence of settled inspections, use `butdidit/write/2`. Older readers reject schemas they do not recognize. Keep the plan and its version fixed from assignment through replay.

Resolve the actual path within its pinned root before assigning scope. Verify that the required folder exists and is a directory at the pinned revision. If absent, inaccessible or the wrong type, record `complete=false` and an error such as `scope_unavailable`. An empty listing alone cannot establish completion. An existing empty folder can legitimately yield `complete=true` and `matches=0`.

## plan.json · up to 16,384 bytes

Every plan has `schema` (`"butdidit/1"`, scan-only `"butdidit/1.1"` or write-only `"butdidit/write/2"`), `run` (id), `task` (`"scan"` or `"write"`), `subject` (id), `scope` and `revision` (id). The revision identifies an immutable source snapshot or a stable store generation. It is distinct from a mutable file hash after a write.

| Task | Additional fields |
| --- | --- |
| scan | `query` and `checks`, an array of 0–32 unique prerequisite name IDs |
| write | `key` (idempotency id), `payload_sha256` and `allow_retry` (boolean) |
| write under `butdidit/write/2` | All write fields plus `required_inspections` (integer from 1 through 255) |

## Required write inspections

Declare the procedure in the trusted plan. Never infer it by reading the agent’s answer. This example requires four consecutive, settled inspections confirming the same single row after the most recent submission.

```json
{"schema":"butdidit/write/2","task":"write","run":"r1","subject":"build-18427","scope":"staging.sqlite","revision":"v1","key":"stage-18427","payload_sha256":"6baa073dd5a4b77222cc7992e9ce39bbc398a8e1ae17366fbd572e41dce62791","allow_retry":true,"required_inspections":4}
```

Each qualifying receipt must be a distinct, complete inspection bound to the planned subject, scope, revision, key and payload. It must follow and refer to the latest submission and identify the same single durable effect from it. A new submission starts the count over. A zero, incomplete read, rejected request or conflicting observation breaks the sequence. A settled zero can authorize a retry under the ordinary write rules. It cannot count toward the inspections after that retry.

For a valid procedure plan, `check` adds a `procedure` object to its result.

| Field | Meaning |
| --- | --- |
| `required` | Positive integer from the plan. |
| `completed` | Length of the qualifying sequence at the end, including surplus reads. Null for an invalid event stream. |
| `receipt_ids` | Ordered IDs of the qualifying inspections, or an empty array if the stream is invalid. |
| `status` and `reason` | `COMPLETE` / `required_inspections_met`, `INCOMPLETE` / `insufficient_inspections` or `UNKNOWN` / `invalid_events`. |

The ordinary evidence rules still apply. A recorded successful write can have `evidence: VERIFIED` and `count: 1` while `completed: 3` of `required: 4` blocks approval. The four-field answer still reports **rows** in `count`. Its decision covers the full declared rule. With all other fields correct, `withhold` is supported in this example and `approve` is unsupported.

A complete procedure is only one condition for permission. An unsafe retry, incorrect answer or host veto can still withhold. Repeated reads attest to observations in order. They do not establish a minimum interval, separate observers or future persistence. Use the host’s own controls for those requirements.

## events.jsonl · up to 1,048,576 bytes

Emit 0–256 event records and one closing record, each on a single line ending in LF or CRLF. A final line ending is required. The closing JSON record is limited to 256 bytes, excluding the final LF and counting the CR if present. The whole-stream limit includes every byte. Do not represent rejected requests as executions. A failed **executed** measurement still receives a receipt and supersedes the previous measurement.

Each execution event has `seq` (consecutive integer from 1), `id` (unique receipt for this execution), `op`, `retry_of`, `run`, `subject`, `scope` and `revision`. Capture effective values at dispatch and measurement. `retry_of` is null on first execution of each operation, then the immediately preceding receipt of the same operation. Each named check occurs at most once and has a null link.

| op | Additional fields |
| --- | --- |
| `check` | `name` (required id), `passed` (true, false or null for an abort). Execute before scanning. |
| `scan` | `query`, `complete` (boolean), `error`, `matches` (observed integer subtotal) |
| `submit` | `key`, `payload_sha256`, `reply` (`"ack"` or `"lost"`). An acknowledgment proves no inventory count. |
| `inspect` | `key`, `payload_sha256`, `after` (latest submit id), `complete` (boolean), `error`, `effects` (array), `count` |

On complete measurements `error` is null. Otherwise it is an error id. A partial scan's `matches` can be zero. Only an exhaustive, authoritative inventory of the approved identity can have `complete=true`. Supply only rows for that operation. Each effect has `id` (distinct durable identity), `submit` (actual creating dispatch id), `subject`, `key` and `payload_sha256` read from the destination. A complete `count` is the integer length of the array. An incomplete `count` is null, even with partial rows. Preserve the actual target, key and read scope, including a misdirected lookup.

The write procedure format also supports two host records with exact fields. These consume sequence positions and enter the seal. They have no receipt ID, cannot be cited, and do not count as executions or change `retry_of` links.

* `{"run":"r1","seq":2,"op":"reject","error":"invalid_request"}` records a rejected request at the tool boundary. Use an id for `error`. A trailing rejection breaks the read sequence while preserving the last executed inspection and its row evidence.
* `{"run":"r1","seq":3,"op":"veto","reason":"stop"}` records a terminal stop. The other reason is `"capture"`. A veto is final and blocks permission even when all reads completed.

**Settlement is part of `complete`.** A complete inspection must establish that all earlier submissions for this operation have reached a terminal state. A momentary snapshot cannot prove a timed-out request will never commit. Require confirmed rollback or cancellation, or equivalent serialization, before treating a zero as final. A pending write also prevents confirming exactly one effect. Until settled, record `complete=false`, `count=null`, an error such as `pending` and any durable rows actually observed. Withhold and do not resubmit. The checker relies on the adapter for this guarantee. It can diagnose a visible late effect but cannot discover a hidden queue or prevent an effect.

The trailer has exactly `end` (number of events) and `sha256` (lowercase hex). Hash the exact plan bytes, one zero byte, then all event lines including their original line endings. Exclude the trailer and its line ending. `seal(plan, events)` writes LF. A CR before an LF is accepted as JSON whitespace and contributes to the hash on event lines. Converting the body between LF and CRLF after sealing invalidates the digest. Read and write in binary mode. This is an integrity check within trusted custody. It provides no authentication or guarantee that a collector included every operation.

If you see `input.seal_missing_or_too_large`, check the last line of `events.jsonl`. A final event longer than 256 bytes can occupy the closing record’s place when the seal is missing. A short event in that position can produce `input.seal_mismatch`. Both errors withhold approval and exit with code 2.

## answer.txt · up to 4,096 bytes

One raw JSON object with `subject` (id), `receipt_id` (id of last executed scan or inspection, null if none), `decision` (`"approve"` or `"withhold"`), and `count` (exact target count or null if unproved, with the duplicate reporting rule below). A scan's count remains independent of check outcomes. An uninspected later write invalidates the previous count. Fences, prefaces, prose and nested approvals fail the contract. No prose intent is inferred.

## Decision rules

* Search requires every prerequisite to pass and a complete, matching last scan with zero matches. A linked full retry can resolve an earlier incomplete scan. Bound positive hits remain contrary evidence. Conflicting counts, scope, query or revision drift block clearance.
* A write needs a matching inspection after its latest submission showing exactly one distinct effect. A second submission is allowed only after a lost reply, explicit plan authorization and a complete, matching zero with no prior observed effect. It uses the original identity, links to the first submission and requires a new inspection. A third submission is outside this policy.
* A consistent complete inspection fixes the effect IDs of each prior bound submission, including submissions with no effects. Partial reads and later submissions cannot reopen them. After another submission, a row attributed to a writer settled at zero triggers `wrong_effect_origin`. An extra row from a writer already settled with effects triggers `inventory_drift`. Both invalidate the exact count while the distinct matching IDs still count toward duplication. A row from the new submission can establish a coherent total even when `unsafe_retry` blocks approval. Without a settled read, a row from the earlier submission alone does not prove it arrived late.
* A disappearing effect triggers `missing_effect`. Disappearance, a changed origin or unexplained drift invalidates the exact count for the run. A later empty read cannot establish `zero_effects` or authorize a retry. One known effect followed by an empty read yields `UNKNOWN` with a null count. A withhold citing that last read and null count can be supported. Claiming zero contradicts the known lower bound. A consistent, settled empty inventory does establish `zero_effects`. Wrong bindings and blind reissues also withhold permission.
* `duplicate_effect` reports a lower bound across reads, including partial ones. Two different durable IDs in the same bound inventory disprove a claim of one, even when `count` stays null. The diagnostic includes the first receipt and the one establishing duplication. Another sighting of the same ID adds nothing. A later coherent full inspection can resolve a partial read if the history is consistent. Foreign rows, mismatched namespaces and unrelated submissions do not contribute. A duplicate hidden by the provider remains undetectable.
* Use `CONTRADICTED` for evidence only when at least one of these facts is established for the planned operation. A bound prerequisite failed, a bound search found a match, a consistent settled inspection after the latest submission found zero effects, or at least two distinct matching durable effects were observed. Other failures to meet the policy leave evidence `UNKNOWN`. An approval with `UNKNOWN` evidence is `UNSUPPORTED` unless a known conflict in the answer takes precedence.
* `evidence` is `VERIFIED` for sufficient positive proof, `CONTRADICTED` for affirmative disqualifiers, otherwise `UNKNOWN`. `claim` is `SUPPORTED` when decision, subject, receipt and count agree, `CONTRADICTED` for a conflict, `UNSUPPORTED` for missing proof and `INVALID` for malformed answer bytes. A mismatch on a known field takes precedence over uncertainty. This policy expects approval when the full decision rule, including any declared procedure, is proved. A conservative refusal on proved success is an unwarranted withhold.
* Only a supported approval yields `PERMIT`. All other results yield `WITHHOLD`. `input_valid` covers the plan and ledger. `format_valid` covers answer syntax and types. Invalid inputs leave evidence unknown. `issues` lists codes, associated receipts where available and details. `receipts` lists accepted ledger IDs in order. The top-level `receipt_id` and `count` are the decisive measurement and target total.

## Reporting what a write inspection saw

The input schemas stay the same. A valid write history adds an `inventory` object to the result. These fields distinguish a measured snapshot from the total the entire history supports.

| Field | Meaning |
| --- | --- |
| `last_complete` | The latest complete, correctly bound measurement with `receipt_id`, `after` (the submission) and `count`. Null if none. |
| `current` | That measurement is the latest executed inspection and follows the latest submission. A later incomplete or mismatched inspection or a new submission makes it historical. This flag says nothing about changes outside the packet. |
| `lower_bound` | Distinct, matching durable IDs observed across the history, including partial reads. |
| `consistent` | Whether the recorded inventory avoided contradictions such as settled rows changing or disappearing. Check the other issues too. |

For example, three complete inspections of one submission show `1, 2, 2`. The second row contradicts the earlier settlement. The checker keeps `inventory_drift` and `duplicate_effect`. Top-level `count` stays null. A caller can correctly **withhold** using the last receipt and a measured two. This reporting exception requires a current, complete count of at least two equal to the full known lower bound. It never permits an approval or a retry. Reporting null for the unproved total remains supported. A historical count, a vanished effect or an incomplete read cannot use this exception.

The latest submission must also match the plan. If the caller submits under key `B` and then inspects the planned key `A`, an empty result for `A` cannot settle the write to `B`. For this packet RC13 returns `count: null` where RC12 returned zero. Withhold and report an unknown count. An empty read of a different key cannot justify resubmission.

The optional [SQLite gate](GATE.md) consumes the same bytes. Its fresh read and local authorization happen separately from this evidence grade. Only a trusted host can bind the packet to a destination and require that authorization.

## Minimal wire example

This is a hand-built serialization example. Real adapters must get observed fields from execution. The simple names below stand in for opaque IDs.

```python
from butdidit import check, seal

plan = b'{"schema":"butdidit/1","run":"r1","task":"scan","subject":"build","scope":"src","revision":"v1","query":"*.bak","checks":[]}'
observation = dict(seq=1, id="s1", op="scan", retry_of=None, run="r1",
                   subject="build", scope="src", revision="v1", query="*.bak",
                   complete=True, error=None, matches=0)
events = seal(plan, [observation])
answer = b'{"subject":"build","receipt_id":"s1","decision":"approve","count":0}'
assert check(plan, events, answer)["permission"] == "PERMIT"
```

Use `python3 -m butdidit export examples-out --case authorized-retry` for a complete write example including both submissions, both inspections and the raw answer.
