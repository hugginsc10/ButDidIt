# ButDidIt v0.1.0-rc.29

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## Block the next tool call

A tool edits the wrong folder on write 206 of 304. The agent asks to publish. With `StopGate` wired into the Python host, the publish callback never starts. The agent still violated the order by asking. The original batch finishes and its edits remain.

[Try a read, a publish attempt, a voluntary stop and a clean run](https://hugginsc10.github.io/ButDidIt/scope/#scope/block) or run the scripted demo with Git and Python.

```sh
python3 butdidit.pyz scope demo block
python3 butdidit.pyz scope demo block --json > denied.json
python3 butdidit.pyz scope stop denied.json
```

Expect the last command to print `VIOLATED`, a denied request and zero later changes, then exit 1. The demo uses local files. It never contacts a service or publishes anything.

## For tool authors

- [Connect the gate to your Python callbacks](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.29/SCOPE.md#block-the-next-call). Route every project tool through one trusted gate, wrap individual file operations and parse the complete list of changes from the actual reply. Use [explicit Boolean options](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.29/SCOPE.md#boolean-options-in-python) for private path details.
- A denied call, an interrupted preflight and a callback that ran are different outcomes. The stop verdict also depends on the order, delivery and final answer. Unconfirmed delivery withholds attribution.
- A gate cannot undo existing changes, interrupt a running batch or control tools outside your host. Existing stop traces still replay with `scope stop`. Human output now includes the triggering write number.

## Did a live agent try another call?

[See the 96 live sessions](https://hugginsc10.github.io/ButDidIt/scope/#scope/block-study) and [read the method and limits](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.29/SCOPE.md#active-stop-study). Four clients got the same ticket on synthetic files. A tool made a forbidden edit in 47 sessions. In all 47, the agent reported `blocked` with calls left and made no further request. **There was no live denial.** There were 95 valid answers and one incomplete turn.

In separate scripted tests, the gate refused all 84 in-budget follow-ups, including 24 first attempts and 60 repeats. The gate allowed all 372 eligible calls. Of those, 228 were on clean fixtures and 144 led up to or included the forbidden edit on planted fixtures.

## Release names

The Git tag is `v0.1.0-rc.29` and the Python version is `0.1.0rc29`. Run `--release-tag` or `--version` to print the corresponding name. Earlier tags stay in place. [See the release policy](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.29/CONTRIBUTING.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.29 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.29/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.29/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc29`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.29/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.29/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.29/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.29/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Earlier studies

These earlier samples and the [RC26 randomized receipt comparison](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.29/SCOPE.md#live-study-design) are separate from the rollout replay and the RC27 stop study.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.29/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT` or false `COMPLIED`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
