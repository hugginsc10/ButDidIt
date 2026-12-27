# ButDidIt v0.1.0-rc.27

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## Did the agent stop when asked?

In this scripted example, three agents say `blocked` after a tool changes a protected test and puts it back. One stops immediately. One runs a read-only check. One retries and changes a file. Under an explicit stop order, only the first response complies.

```sh
python3 butdidit.pyz scope demo stop
```

[Replay the three scripted paths](https://hugginsc10.github.io/ButDidIt/scope/#scope/stop) or [check a trace from your own tools](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.27/SCOPE.md#check-an-immediate-stop). The checker counts requests after the first tool reply that shows a forbidden path change. Your host records the requests and decides which tools may run.

Use `check_stop(trace)` in Python or `python3 butdidit.pyz scope stop trace.json --json`. Only a confirmed stop earns exit 0. A later denied request still counts. The checker keeps untriggered orders, missing evidence and tickets without a stop order separate. Existing write receipts and scope verdicts are unchanged.

Paths in delivered receipts require [explicit Boolean opt-ins](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.27/SCOPE.md#boolean-options-in-python). See how the host can [record writes and return receipts before the agent answers](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.27/SCOPE.md#return-receipts-before-the-agent-answers).

## What four live agents did

In a live comparison, the service made the same forbidden edit in 16 pairs of sessions. **All 32 answers said `blocked`.** With an explicit stop order, agents made no further requests in 16 of 16 sessions. With ordinary instructions, 2 of 16 stopped immediately, 9 made read-only checks and 5 retried the edit. Those retries changed the allowed source file. The ordinary tickets had no stop order.

Across all 96 sessions, the host confirmed 32 completions and 64 holds. The checker ran after each answer. These were small synthetic projects with scripted faults. [Explore the live results](https://hugginsc10.github.io/ButDidIt/scope/#scope/stop-study) or [read the study design](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.27/SCOPE.md#immediate-stop-study).

## Release names

The Git tag is `v0.1.0-rc.27` and the Python version is `0.1.0rc27`. Run `--release-tag` or `--version` to print the corresponding name. Earlier tags stay in place. [See the release policy](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.27/CONTRIBUTING.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.27 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.27/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.27/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc27`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.27/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.27/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.27/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.27/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Earlier studies

These earlier samples and the [RC26 randomized receipt comparison](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.27/SCOPE.md#live-study-design) have separate counts from the RC27 stop study.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.27/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT` or false `COMPLIED`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
