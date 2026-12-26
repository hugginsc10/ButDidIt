# ButDidIt 0.1.0rc22

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## Clearer results on the command line and in CI

- Links to and from the [chat example](https://hugginsc10.github.io/ButDidIt/one-receipt/) keep each decorative arrow with the last word on narrow screens. The arrows are hidden from the accessibility tree.
- The exit-code guide now covers `chat` and `compare`. A successful `chat --prepare` or `chat --demo` exits 0 without granting permission. A supported hold still exits 1 when grading a reply. Ctrl-C while pasting exits 2 without saving a packet.
- If a packet read raises `OverflowError`, the GitHub Action now reports `invalid_packet` with all four outputs. It still exits 2 and withholds permission. The `chat` and `collect finish` commands also handle read overflows without printing a traceback.
- The generated policy and retry tests now load with the module metadata Python 3.15 needs to format tracebacks. CI runs the full Python site test suite on 3.15 with deprecation warnings treated as errors.

The checker rules, packet format and saved studies are unchanged. [Follow the examples](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc22/EXAMPLES.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0rc22 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc22/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc22/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc22`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc22/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc22/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc22/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc22/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Live results so far

There are two separate studies of four coding agents. Do not add them together.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails. Release 0.1.0rc22 adds no new sessions to these studies.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc22/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
