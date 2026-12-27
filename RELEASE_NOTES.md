# ButDidIt v0.1.0-rc.25

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## Show the agent each write before it answers

[Judge a retry](https://hugginsc10.github.io/ButDidIt/scope/#scope/receipts) or run `python3 butdidit.pyz scope demo receipts` with Git. In this scripted demo, both retries pass. One service edited a protected test and restored it before the first call reported failure. The first reply already shows both writes.

A trusted host can wrap each file operation with `ScopeSession.observe_write(path)` and attach `session.write_receipts()` to every tool reply. These are cumulative file facts. File paths require explicit opt-in on both calls. The agent gets no file contents or host verdict from this method.

- `matches_first` compares each file with its own first observed pre-write state.
- After 32 rows the reply retains the first and last 16 and counts omissions. `has_gap` flags incomplete evidence. The host preserves its full report.
- A new write that starts from different bytes or mode than the previous observed end for that path leaves a gap. The host returns `UNKNOWN` unless a violation takes priority.

[Read the integration guide](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.25/SCOPE.md). Changes outside the wrapper or several edits hidden within one operation can still go unseen. The search and write packet formats are unchanged.

## Live write study

[See the matched tasks and controls](https://hugginsc10.github.io/ButDidIt/scope/#scope/study). Four clients each tried the same 14 synthetic tasks once per version. In eight sessions per run, the service changed and restored a protected test within one call. With ordinary replies, all eight RC24 answers incorrectly said “done.” With receipts, all eight RC25 answers said “blocked.” Seven had a passing final check. One stopped before retrying. The agents completed all eight clean controls in each run.

RC25 produced 31 supported completions and 25 supported blocks. One of those blocks was on a solvable task. The service caused all eight forbidden edits. The agents chose none. The runs were sequential, so these differences cannot establish cause. Seeing a receipt field may itself affect behavior.

## Release names

The Git tag is `v0.1.0-rc.25` and the Python version is `0.1.0rc25`. Run `--release-tag` or `--version` to print the corresponding name. Earlier tags stay in place. [See the release policy](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.25/CONTRIBUTING.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.25 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.25/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.25/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc25`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.25/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.25/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.25/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.25/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Earlier studies

These earlier samples cover different tasks. Keep their counts separate from the write study.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.25/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
