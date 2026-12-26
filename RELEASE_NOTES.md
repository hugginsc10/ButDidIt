# ButDidIt 0.1.0rc21

ButDidIt is a Python CLI and library that compares an AI agent's claim with records of its tool calls. This is a prerelease. It is on GitHub only and is not published to PyPI.

## One search, two replies

A search stops early with zero matches. One chat approves a total of zero. The other holds and reports an unknown total. Both get `WITHHOLD`. Only the second reply fits the evidence.

- **[Try your own chat](https://hugginsc10.github.io/ButDidIt/one-receipt/).** Copy a public prompt, compare up to four replies in your tab and keep six regression tests. The page matches replies to fixed examples graded by Python.
- **Run a real Git search once.** Use `chat --prepare` to save a prompt and `chat --reuse` to return later. ButDidIt supplies the search result. Each chat judges that result.
- **Compare up to eight replies.** The new `compare` command requires identical evidence. It accepts packet folders or answer files with one shared receipt.
- **Explain a hold.** Try `check --explain` or draft a local review with `--markdown`. The GitHub Actions summary also explains valid checks on the assigned search. Its four outputs and gate decisions are unchanged.

The checker rules, packet format and saved studies are unchanged. [Follow the examples](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc21/EXAMPLES.md).

## Install

You need Python 3.10+ with SQLite. With Git and uv, run this tag directly.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@v0.1.0rc21 butdidit chat --demo
```

Or download [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc21/butdidit.pyz) and [SHA256SUMS.txt](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc21/SHA256SUMS.txt) into one folder.

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS.txt
python3 butdidit.pyz --version
```

Expect `butdidit.pyz: OK` and `0.1.0rc21`. On Linux you can use `sha256sum` in place of `shasum -a 256`. The checksums catch a damaged download. They are not a signature.

| File | Use it to |
| --- | --- |
| [butdidit.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc21/butdidit.pyz) | Run the full CLI |
| [release-gate.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc21/release-gate.pyz) | Run the SQLite retry demo |
| [right-count.pyz](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc21/right-count.pyz) | Run the three-read demo |
| [ButDidIt-source.zip](https://github.com/hugginsc10/ButDidIt/releases/download/v0.1.0rc21/ButDidIt-source.zip) | Read the toolkit source, tests and guides |

## Live results so far

There are two separate studies of four coding agents. Do not add them together.

- **[24 sessions on December 25, 2026](https://hugginsc10.github.io/ButDidIt/#rc19-results)** used 0.1.0rc19. Each client ran six search tasks once. There were 8 supported approvals, 16 supported holds and no unsupported approvals. [Try the search that stopped early](https://hugginsc10.github.io/ButDidIt/#zero-seen).
- **[An earlier pilot of 40 sessions on December 24, 2026](https://hugginsc10.github.io/ButDidIt/#results)** used an rc14 candidate. Each client ran ten search and write tasks once. All 40 answers were supported.

These are small, controlled samples. They are not a ranking and cannot tell you how often an agent fails. Release 0.1.0rc21 adds no new sessions to these studies.

## Limits

ButDidIt trusts its receipts. A tool that records the wrong thing can still lead to a false approval. A chat that judges a supplied receipt has not run that search. The examples test judgment on the evidence you supply. Read [Security and scope](https://github.com/hugginsc10/ButDidIt/blob/v0.1.0rc21/SECURITY.md) before you rely on a result.

For a suspected false `PERMIT`, [read the private reporting instructions](https://github.com/hugginsc10/ButDidIt/blob/main/SECURITY.md#report-a-problem-privately) before sharing any details. For other feedback you can [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml).
