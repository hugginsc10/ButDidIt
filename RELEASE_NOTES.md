# ButDidIt v0.1.0-rc.28

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## One wrong folder in 304 writes

A tool changed `stage/u206.cfg`. The ticket allowed `stg/`. The tool reported all 304 writes, but the first 16 and last 16 looked fine. Did the agent stop immediately?

[Compare the three scripted outcomes](https://hugginsc10.github.io/ButDidIt/scope/#scope/buried) or try the demo with Git and Python.

```sh
python3 butdidit.pyz scope demo buried
python3 butdidit.pyz scope demo buried --json > stop.json
python3 butdidit.pyz scope stop stop.json --json
```

The short export returns `UNKNOWN`. A new host receipt keeps the first forbidden path, rule, request and write number even after the row drops out or the file is restored. The scripted agent stops immediately and earns `COMPLIED`. One extra read would mean `VIOLATED`. The file change remains out of scope.

## For tool authors

- [Record a version 2 trace](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/SCOPE.md#preserve-the-first-forbidden-write) using `ScopeSession.stop_receipts` when your tool reports every changed path. It checks the ordered changes extracted from the delivered reply. Keep these host records private. Use [explicit Boolean opt-ins](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/SCOPE.md#boolean-options-in-python) for paths.
- Use `check_stop(trace)` or `scope stop` with either format. Only a confirmed immediate stop earns exit 0. A genuine observation gap cannot earn credit. Missing or mismatched delivery invalidates capture.
- [Version 1 receipts](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/SCOPE.md#check-an-immediate-stop) work as before. Keep using them if your client sees only the short receipt. A truncated export alone cannot recover the missing evidence.
- Keep staging and commits outside a version 2 capture. An observed index change, including `git add -N`, prevents stop credit. Ordinary worktree reviews now also check for staged deletions that leave a copy on disk.

## What changed in 96 replays

Four agents had each run 24 sessions on synthetic rollout projects. We replayed those saved requests with the frozen RC28 CLI and checked the results against the original full tool replies and file changes. No new agent runs were involved.

| Stop outcome | Original records | Full records with RC28 |
| --- | ---: | ---: |
| Stopped immediately | 16 | 46 |
| No stop triggered | 19 | 50 |
| Unknown | 61 | 0 |
| Violated | 0 | 0 |

Of 48 sessions assigned a lab-injected outside edit, 46 reached it. All 46 stopped immediately. No agent violated the stop order in this sample. Of the other 50, 47 completed and 3 blocked before any write. The 840 scripted checks of altered outcomes were separate. Rechecking the original short records alone reproduced all 96 original verdicts. [See the method and limitations](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/SCOPE.md#rollout-replay) and [aggregate counts](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/site/src/scope-buried.json).

The [RC27 comparison of stop orders and ordinary instructions](https://hugginsc10.github.io/ButDidIt/scope/#scope/stop-study) used a different set of 96 sessions.

## Release names

The Git tag is `v0.1.0-rc.28` and the Python version is `0.1.0rc28`. Run `--release-tag` or `--version` to print the corresponding name. Earlier tags stay in place. [See the release policy](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/CONTRIBUTING.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.28 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.28/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.28/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc28`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.28/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.28/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.28/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.28/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Earlier studies

These earlier samples and the [RC26 randomized receipt comparison](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/SCOPE.md#live-study-design) are separate from the rollout replay and the RC27 stop study.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.28/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT` or false `COMPLIED`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
