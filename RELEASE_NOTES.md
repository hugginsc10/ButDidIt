# ButDidIt 0.1.0rc20

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## What's new

- **Keep a retry as a test.** Choose any of the six retry timings in the [release gate](https://hugginsc10.github.io/ButDidIt/#release-gate) and download a test for your repository. It makes the SQLite writes again and checks the reads, receipt decision, release and final rows separately. [What it checks](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc20/GATE.md).
- **Receipt commands that match your choice.** The release gate page now gives the right paths for both databases. It also separates a receipt's `PERMIT` from the gate's decision and the final row count.
- **One timing at a time.** `release-gate.pyz` accepts `--timing` and `--version`. Existing commands and exports work as before.
- **A clearer challenge ending.** After all ten decisions, the [challenge](https://hugginsc10.github.io/ButDidIt/#challenge) shows how you judged two searches that both found zero, and which one had stopped early.
- **A way to challenge ButDidIt.** [Propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml) in public. For a suspected false `PERMIT`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) first.

The checker's rules, the receipt formats and the saved study data have not changed.

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0rc20 butdidit demo hidden-backup
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc20/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc20/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc20`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc20/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc20/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc20/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc20/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Live results so far

There are two separate studies of four coding agents. Do not add them together.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails. Release 0.1.0rc20 adds no live sessions.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. The retry tests cover the packaged SQLite gate, not your own service. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc20/SECURITY.md) before you rely on a result.
