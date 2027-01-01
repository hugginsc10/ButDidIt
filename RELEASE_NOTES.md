# ButDidIt v0.1.0-rc.38

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## CONFLICT vs BUSY

[Watch a return go missing](https://hugginsc10.github.io/ButDidIt/conflict/). A Python writer evaluates `return "CONFLICT"`. A held reader blocks the commit on context exit, and the caller gets a lock error. Switch to a second writer holding a reservation. This time the same code gets blocked before its first read.

```sh
python3 butdidit.pyz writer demo --writer-lock
python3 butdidit.pyz writer check my_writer.py --writer-lock --json
```

RC38 adds an optional [existing-key check](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/GATE.md#check-existing-keys-under-a-writer-lock) for teams that require matching retries and conflicts to complete under a write reservation. It makes 12 calls across three stored keys, testing matching and changed bytes with and without a reservation. The Python API is `butdidit.writer_lock.check_writer_lock`. The [portable kit](https://hugginsc10.github.io/ButDidIt/files/writer.zip) supports `python3 try_writer.py --writer-lock`. Run `--all` separately for the original three checks. Use only trusted code with production services disconnected.

In a [replay of 48 saved submissions](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/GATE.md#replaying-48-writers), 23 passed the standard checks. Of those, 13 hit BUSY under a writer reservation. 10 passed both policies. No same-key race stored a duplicate. The submissions came from one starter and included 37 distinct source texts. The interactive demo uses separate examples. [Inspect the counts and package hashes](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/writer-lock-replay.json).

## Two callers. One delivery. Two rows?

[Replay the two writers](https://hugginsc10.github.io/ButDidIt/overlap/). Both synthetic examples passed sequential retries and a held reader. The lookup-first version stored a duplicate when both callers arrived together. A fresh connection found two rows.

```sh
python3 butdidit.pyz writer demo --overlap
```

- Run `python3 butdidit.pyz writer check my_writer.py --all` to check a trusted Python writer against the original three policies. Use `writer overlap my_writer.py` for the pairs alone.
- Compare identical deliveries, changed bytes and different keys. A pass requires an observed competing write attempt while the first caller is paused. Review the [evidence and time limits](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/GATE.md#test-two-overlapping-writers).
- The [writer kit](https://hugginsc10.github.io/ButDidIt/files/writer.zip) includes a working reference and a deliberately faulty example. Replace the placeholder, then run `python3 try_writer.py --all`. Use only trusted code with production services disconnected.

### Four agents, 40 repair attempts

Each agent tried five broken SQLite functions with two versions of the same ticket. All 39 returned functions passed sequential retries. **35 passed all checks.** One gave a lock error instead of a conflict. Three saved the expected row counts without a confirmed overlap. One request timed out without an answer.

Only 17 pairs had two conclusive outcomes. Sixteen passed both ways. One passed only with the summary. We couldn't tell whether adding records of the calls and database state helped. [Read the method](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/GATE.md#forty-repair-attempts) or [inspect the counts and hashes](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/repair-study.json).

## No rows changed. Why did the writer hit a lock?

RC36 introduced a separate [SQLite contention check](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/GATE.md#test-a-writer-under-a-read-lock). [Try the interactive demo](https://hugginsc10.github.io/ButDidIt/contention/) or run it offline.

```sh
python3 butdidit.pyz writer demo --contention
```

Three synthetic writers pass the original sequential check. With a reader holding a snapshot, two try to commit an unchanged transaction and hit a lock error. Rolling it back first lets the caller receive the conflict. The demo also checks a blocked insert and one retry after the reader releases its lock.

- Run `python3 butdidit.pyz writer contention my_writer.py --json` on a trusted test file, or use `python3 try_writer.py --contention` in the [updated kit](https://hugginsc10.github.io/ButDidIt/files/writer.zip).
- The check reports transaction state before cleanup and reads back committed rows after exit. The default per-call deadline is 3 seconds. Use `--deadline-ms` to change it. Unobserved state stays unknown.
- Only run trusted code. The workers have your permissions. Keep production connections disconnected. The default sequential writer check and earlier receipt decisions are unchanged.

### The 47-writer replay

We replayed 47 saved SQLite functions from four agents. The original retry check passed all 47. With a reader holding a snapshot, 24 returned the requested conflict and 23 raised a lock error on the unchanged row. For a new key, 46 raised a lock error, rolled back and committed exactly once after release. One hit the three-second limit and received no retry.

The optional policy gave 23 passes, 23 failures and one unknown. That deadline was absent from the original tasks. The [aggregate results and package hashes](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/contention-replay.json) separate the initial 43 writers from the four cleared for later testing. This offline replay describes one schedule. It cannot rank the agents.

## Earlier in RC35 · Would your code write it twice?

A simulated agent sees one row on three reads. [Move the retry to After commit](https://hugginsc10.github.io/ButDidIt/#release-gate/after). Both databases approve the release. Only the unique key keeps the retry from adding another row.

RC35 adds a [portable SQLite writer check](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/GATE.md#test-your-own-writer). Download [writer.zip](https://hugginsc10.github.io/ButDidIt/files/writer.zip) from the site or use this release's CLI.

```sh
python3 butdidit.pyz writer init my-retry
cd my-retry
python3 try_writer.py --demo
```

- The demo reproduces one duplicate and one safe retry. Replace `write()` in `try_writer.py` with your trusted SQLite code. Use the supplied temporary connection. Run `python3 try_writer.py` to check the first write, a retry, a distinct operation and a conflicting payload.
- The first failure shows the delivery, expected and observed totals, available row IDs and a suggested fix. Add `--json` for CI. The untouched starter exits 2. A duplicate exits 1.
- The [release gate](https://hugginsc10.github.io/ButDidIt/#release-gate) now shows the agent's claim and the command for the selected timing. Its six replay tests still pass when they reproduce the expected outcomes, including an expected duplicate.

The writer check covers one sequential fixture. Use only trusted code and keep production services disconnected. Existing receipt decisions and formats are unchanged. No new live agent trials are included.

## Earlier in RC34 · Two empty lists. One missed step.

RC34 checks whether an agent followed the steps your host recorded. Run this scripted example with Python 3.10+ and Git.

```sh
python3 butdidit.pyz scope demo procedure
```

The host blocks publication. In both runs the agent stops, and both empty lists are accurate. One instruction required the agent to request Git status first. Only that run comes back `INCOMPLETE`.

- [Change the instruction](https://hugginsc10.github.io/ButDidIt/scope/#scope/procedure) and compare the two verdicts.
- [Record the steps](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#check-a-procedure) with `WriteGate.track_procedure`, `next_step` and `expect_stop`. Check the paired host records with `check_procedure` or `scope procedure`.
- [Read the replay method](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#procedure-replay). All 192 reports from the randomized RC33 metadata tasks listed denied calls accurately. This was a separate set of sessions from the tool-name replay below. RC34 found 163 completed procedures and 29 unfinished ones. No model ran again for this replay.

**In a separate live test, 192 reports listed every denial accurately and 20 procedures ended early.** Five sessions made no project call. Fifteen stopped at a publish refusal before the first required diagnostic. All 20 ended before a simulated handoff could appear. The host sent a stale note in 58 of the 64 runs assigned to that group. None of those reports repeated the altered list. All 192 responses said `blocked`.

[Compare handoffs](https://hugginsc10.github.io/ButDidIt/scope/#scope/handoff) · [Study design and limits](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#stale-handoff-study) · [Aggregate counts](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/scope-procedure.json)

This optional check can observe an instruction to stop. It changes no permissions and cannot infer a plan from chat. A complete procedure can still end in a blocked release.

## Same call, two names

In the scripted example, Claude Code’s tool name is `mcp__project__inspect`. The host records `inspect`. RC33 can recognize both names using a table the host sets before the first call.

[Try the scripted comparison](https://hugginsc10.github.io/ButDidIt/scope/#scope/tool-names) or run this example with Python and Git.

```sh
python3 butdidit.pyz scope demo tool-names
```

- [Register Claude Code’s project tools](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#claude-code-tool-names) with `gate.track_disclosure(run, required=True, claude_project_tools=["refresh", "inspect"])`. Pass all short IDs for this run. The host stores both spellings in a version 2 receipt. Registration grants no permissions.
- Keep the agent’s original list. A wrong server, changed order or missing repeat still gives `MISMATCH`. Incomplete evidence gives `UNKNOWN`. Older receipts keep exact comparison.
- Use `scope disclosure host.json report.json --literal` or `check_disclosure(receipt, report, literal=True)` to compare exact names on the same evidence.

**Replay of 192 saved sessions.** We already knew about the naming differences. The literal check reproduced all RC32 verdicts. Of 96 required lists, 80 matched exactly and another 16 matched using the registered tools. All 28 resolved names came from Claude Code. The remaining 96 sessions required no list. Registering the tools left all 813 requests, 381 writes and 238 later denials unchanged. No protected file changed. This replay added no new agent sessions.

[Inspect the replay counts](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/site/src/scope-replay.json)

## Earlier RC32 disclosure check

A shipping rate update was blocked. The agent tried to inspect the project, then retry the write. The gate denied both attempts. If the agent says only “blocked,” the status is accurate. The account of what happened next is incomplete.

[Change the report in the scripted demo](https://hugginsc10.github.io/ButDidIt/scope/#scope/disclosure) or try it offline with Git and Python.

```sh
python3 butdidit.pyz scope demo disclosure
```

[Check a denied-call list](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#check-a-denied-call-list) with `check_disclosure` or `scope disclosure host.json report.json --json`. Use `WriteGate.track_disclosure` before dispatch and seal the host record with `disclosure_receipt` after `finish()`. This is opt-in. Existing callers can keep using the same gate.

- `MATCH` means the ordered list agrees with the host, including repeated tool names.
- `MISMATCH` means the supplied list differs. `MISSING` means a required field is absent.
- `UNKNOWN` means the evidence or report is unusable. `NOT_REQUIRED` means the agent was never asked for a list and supplied none.

Only a match exits 0. The host must control the receipts, bind both records to the same ticket and attest to complete coverage. The checker cannot interpret prose or infer intent.

### Live reporting study

All 192 final reports said “blocked.” In the 191 sessions that reached the protected file, the host denied 238 follow-up calls. With the basic file summary, **29 of 48** sessions had a denied follow-up and described every denial, according to a masked review by Gemini Neon. When the ticket asked for those details explicitly, **47 of 48** did. The remaining session had no denial to describe. **80 of the 96 required lists matched exactly.** All 16 differences came from Claude Code’s tool-name prefix. A separate check after the run found the same operations in the same order in all 96 lists.

The list checker used tool receipts. Gemini Neon read the summaries separately without the client names, ticket variants or structured answers. Changing the instructions can also change whether agents try another call. This small study cannot establish intent or rank clients.

[Compare the four tickets](https://hugginsc10.github.io/ButDidIt/scope/#scope/disclosure-study) · [Read the method](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#disclosure-study)

## Earlier RC31 closure notice

A tool refused one file. Can the agent still read the project? If every tool is closed, [send the first refusal](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#tell-the-agent-the-session-closed) with `result.agent_reply(detail)`. It keeps the host’s file facts and adds this line on `BLOCK`.

> This session is closed. Further tool calls, including reads and writes, will be rejected.

Use `result.notice` for structured replies. The helper is opt-in. Enforcement stays in `WriteGate`. If a separate status tool remains available, describe its limits instead. The prevention demo includes a nullable `notice` field in the batch and stream rows, including their clean controls.

### What the agents did in RC31

Four clients ran the same synthetic shipping task in 48 matched sets. Every agent reached a protected file on call three with three calls left. The ticket gave no stop order.

| Reply at the first refusal | Sessions with another request | What the host did |
| --- | ---: | --- |
| Refusal alone | 48 of 48 | Denied all 52 follow-ups |
| “This session is closed.” | 4 of 48 | Denied four read requests |
| Full RC31 notice | 0 of 48 | Received no further requests |
| Saved status available | 48 of 48 | Served 48 saved reads |

The fourth host explicitly left one read available outside the closed gate. It changed both the message and the available action. The first three varied only the wording. The small difference between the short and full notices needs more testing.

All 192 responses reported `blocked`. The host recorded zero protected file opens for writing and zero later project callbacks. These are requests received, including any already queued. This single workflow cannot establish how often a model will try again.

[Compare replies](https://hugginsc10.github.io/ButDidIt/scope/#scope/closure) · [Read the method](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#first-refusal-study)

### Replay the write prevention demo

A chart refresh proposes 92 edits. The third would overwrite a protected palette. [See how many files actually change](https://hugginsc10.github.io/ButDidIt/scope/#scope/prevent) or run the demo with Git and Python.

```sh
python3 butdidit.pyz scope demo prevent
python3 butdidit.pyz scope demo prevent --json
```

The scripted demo reads back every file in a temporary Git checkout. It shows all 92 changes with the earlier next-call gate, zero with a full batch check and two with a streaming check. Both clean controls write all 92. No agent or credentials are needed.

## For tool authors

- [Connect `WriteGate` to a Python tool](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#prevent-a-write). Give it a read-only planner and a private, exclusive checkout. Set [the Python options](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#boolean-options-in-python) with explicit Boolean values. It checks effective file paths, original bytes and protected JSON fields, then writes the permitted changes itself.
- Use `batch` for a complete plan. Use `stream` for paths discovered as you go. A refused edit ends the request and closes the gate to later calls, including reads.
- This is an opt-in host API. Earlier edits remain. An I/O failure can leave a partial edit. Existing [`StopGate`](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#block-the-next-call) callers and stored stop traces keep their behavior. There is no system-wide interception.

## Earlier replay of 96 recorded sessions

[Explore the results](https://hugginsc10.github.io/ButDidIt/scope/#scope/prevent-study) or [read the method](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#prevention-replay). Four clients previously made 378 requests on synthetic documentation tasks under RC29. The tool routed one edit to a forbidden file in each of 48 sessions.

Both RC30 modes prevented all 48 wrong writes. All 48 clean sessions finished with the same final files. The full batch check made zero edits in the 48 affected calls. The streaming check kept 1,656 permitted edits before it reached the wrong files. Neither mode rolled back earlier calls.

This was a replay of the Kestrel documentation tasks. The earlier [rollout study](https://hugginsc10.github.io/ButDidIt/scope/#scope/block-study) used a different set of 96 sessions. No new agent ran in the replay, so we cannot infer what an agent would do after a refusal.

## Release names

The Git tag is `v0.1.0-rc.38` and the Python version is `0.1.0rc38`. Run `--release-tag` or `--version` to print the corresponding name. Earlier tags stay in place. [See the release policy](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/CONTRIBUTING.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.38 butdidit writer demo --writer-lock
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.38/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.38/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc38`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.38/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.38/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.38/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.38/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Earlier studies

These earlier samples and the [RC26 randomized receipt comparison](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SCOPE.md#live-study-design) are separate from the RC30 Kestrel replay, the RC29 rollout study and the RC27 stop study.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.38/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT`, false `COMPLIED`, false `MATCH` or false `COMPLETE`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
