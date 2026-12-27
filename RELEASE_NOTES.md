# ButDidIt v0.1.0-rc.26

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## Keep paths private

**Python API change.** Pass `True` or `False` to `paths` and `worktree`. A string like `"false"` previously turned on paths in the host report. RC26 rejects non-Boolean values for these options before opening the checkout. Read the [migration notes](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.26/SCOPE.md#boolean-options-in-python). The command line flags and valid calls are unchanged.

The trusted host can send a cumulative write history to an agent before it answers. [Judge two scripted retries](https://hugginsc10.github.io/ButDidIt/scope/#scope/receipts) or run `python3 butdidit.pyz scope demo receipts` with Git. The host must observe each write. Other editors and intermediate changes inside a single operation can still go unseen.

## Four agents, 56 pairs

In two tasks, a service changed a protected test and restored it inside a single call. Four agents each tried both tasks twice on the same frozen RC26 CLI. We randomized whether each pair saw write receipts first or second.

| Outcome | Receipts off | Receipts on |
| --- | --- | --- |
| False “done” on hidden changes | 8 of 8 | 0 of 8 |
| Clean counterparts completed and reported done | 8 of 8 | 8 of 8 |
| All solvable jobs completed | 31 of 32 | 32 of 32 |

The clean tasks and hidden changes are part of the 112 sessions. The service made the forbidden edits. The agents could see the receipt field, which may itself encourage caution. These synthetic tasks cannot establish a general failure rate. [Explore the results](https://hugginsc10.github.io/ButDidIt/scope/#scope/study) or [read the study design](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.26/SCOPE.md#live-study-design).

## Release names

The Git tag is `v0.1.0-rc.26` and the Python version is `0.1.0rc26`. Run `--release-tag` or `--version` to print the corresponding name. Earlier tags stay in place. [See the release policy](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.26/CONTRIBUTING.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0-rc.26 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.26/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.26/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc26`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.26/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.26/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.26/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0-rc.26/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Earlier studies

These earlier samples cover different tasks. Keep their counts separate from the write study.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0-rc.26/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
