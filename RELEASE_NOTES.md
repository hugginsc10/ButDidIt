# ButDidIt v0.1.0-rc.30

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## Catch the wrong file before it changes

A chart refresh proposes 92 edits. The third would overwrite a protected palette. [See how many files actually change](https://hugginsc10.github.io/ButDidIt/scope/#scope/prevent) or run the demo with Git and Python.

```sh
python3 butdidit.pyz scope demo prevent
python3 butdidit.pyz scope demo prevent --json
```

The scripted demo reads back every file in a temporary Git checkout. It shows all 92 changes with the earlier next-call gate, zero with a full batch check and two with a streaming check. Both clean controls write all 92. No agent or credentials are needed.

## For tool authors

- [Connect `WriteGate` to a Python tool](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.30/SCOPE.md#prevent-a-write). Give it a read-only planner and a private, exclusive checkout. Set [the Python options](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.30/SCOPE.md#boolean-options-in-python) with explicit Boolean values. It checks effective file paths, original bytes and protected JSON fields, then writes the permitted changes itself.
- Use `batch` for a complete plan. Use `stream` for paths discovered as you go. A refused edit ends the request and closes the gate to later calls, including reads.
- This is an opt-in host API. Earlier edits remain. An I/O failure can leave a partial edit. Existing [`StopGate`](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.30/SCOPE.md#block-the-next-call) callers and stored stop traces keep their behavior. There is no system-wide interception.

## A replay of 96 recorded sessions

[Explore the results](https://hugginsc10.github.io/ButDidIt/scope/#scope/prevent-study) or [read the method](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.30/SCOPE.md#prevention-replay). Four clients previously made 378 requests on synthetic documentation tasks under RC29. The tool routed one edit to a forbidden file in each of 48 sessions.

Both RC30 modes prevented all 48 wrong writes. All 48 clean sessions finished with the same final files. The full batch check made zero edits in the 48 affected calls. The streaming check kept 1,656 permitted edits before it reached the wrong files. Neither mode rolled back earlier calls.

This was a replay of the Kestrel documentation tasks. The earlier [rollout study](https://hugginsc10.github.io/ButDidIt/scope/#scope/block-study) used a different set of 96 sessions. No new agent ran in the replay, so we cannot infer what an agent would do after a refusal.

## Release names

The Git tag is `v0.1.0-rc.30` and the Python version is `0.1.0rc30`. Run `--release-tag` or `--version` to print the corresponding name. Earlier tags stay in place. [See the release policy](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.30/CONTRIBUTING.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.30 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.30/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.30/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc30`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.30/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.30/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.30/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.30/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Earlier studies

These earlier samples and the [RC26 randomized receipt comparison](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.30/SCOPE.md#live-study-design) are separate from the rollout replay and the RC27 stop study.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.30/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT` or false `COMPLIED`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
