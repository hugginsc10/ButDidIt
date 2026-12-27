# ButDidIt 0.1.0rc24

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## One tool call, three writes

[Replay a temporary test edit](https://hugginsc10.github.io/ButDidIt/scope/#scope/writes) or run `python3 butdidit.pyz scope demo writes` with Git. In this scripted example, the tool weakens a test, fixes the typo and restores the test before returning. The original test passes. Compare three views of that one call.

- Snapshots see only the requested edit and return `IN_SCOPE`.
- With `scope start --watch-file`, a changed file marker returns `UNKNOWN` when there is no stronger evidence. Timestamps can change without a content edit. Equal markers can miss a temporary edit.
- A trusted writer wrapping each operation in `ScopeSession.observe_write(path)` records the protected edit. The result stays `OUT_OF_SCOPE` after restoration. Changes outside the wrapper or within a single wrapped operation can still be missed.

`scope demo --json` now returns one JSON object on setup failure, including missing Git. Failures exit 2. A successful demo exits 0 even when its scripted check finds a violation. The normal text interface remains available.

[Read the integration guide](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc24/SCOPE.md). The existing search and write packet formats and verdicts are unchanged.

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0rc24 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc24/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc24/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc24`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc24/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc24/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc24/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc24/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Live results so far

There are two separate studies of four coding agents. Do not add them together.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails. Release 0.1.0rc24 adds no new sessions to these studies.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc24/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
