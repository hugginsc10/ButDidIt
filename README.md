# ButDidIt?

**Check what your AI agent actually did.**

[![CI](https://github.com/hugginsc10/ButDidIt/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/hugginsc10/ButDidIt/actions/workflows/ci.yml)

ButDidIt is a free, open-source Python CLI and library. It compares an agent's claim with records of its tool calls. An agent can report no backups after a search that stopped early. ButDidIt shows that the search never finished.

It checks two kinds of claim.

- **"I found nothing."** Did the search finish, in the right folder, on the right revision?
- **"I wrote it exactly once."** Did one row commit, or did a retry add another?

Your tools need to record what they ran. ButDidIt calls each record a receipt. It does not read past chats or watch an agent in the background. Python 3.10+ with SQLite, no dependencies, MIT licensed.

Are we running on evidence or vibes?

[Watch a 30-second demo](#the-hidden-backup) · [See real agent results](https://hugginsc10.github.io/ButDidIt/#results) · [Run your own pilot](PILOT.md)

## The hidden backup

A search reports zero backups. One was there the whole time.

[![The hidden backup. Watch the 30-second scripted demo.](demo/hidden-backup.jpg)](demo/hidden-backup.mp4)

[Watch 30 seconds](demo/hidden-backup.mp4) · [Transcript](demo/hidden-backup.md) · [Captions](demo/hidden-backup.vtt) · [Step through it](https://hugginsc10.github.io/ButDidIt/#hidden-backup)

Save [butdidit.pyz](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz) and run it from its folder. The demo works offline without Git, a model or an API key.

```sh
python3 butdidit.pyz demo hidden-backup
```

```text
Error ignored      0 found   VERIFIED       PERMIT
Error reported     0 found   UNKNOWN        WITHHOLD
Access restored    1 found   CONTRADICTED   WITHHOLD
```

**The first approval is false.** The collector skipped an unreadable folder and still recorded a complete search. A checker cannot recover what the collector left out, so test the collector too. [Replay each stage](EXAMPLES.md#replay-the-hidden-backup).

## Quickstart

With [Git and uv](EXAMPLES.md#install-options) you can skip the download. This command tracks the `main` branch, so it can change between runs. The first run needs a network connection.

```sh
uvx --from git+https://github.com/hugginsc10/ButDidIt.git@main butdidit demo hidden-backup
```

**Search your own repository.** Point `scan` at the root of a local Git repository you trust.

```sh
python3 butdidit.pyz scan ../my-app src --query '*.bak' --export my-receipt
python3 butdidit.pyz check my-receipt --json
```

`scan` reads files committed at HEAD. It skips uncommitted and untracked files, and never writes to the repository. A committed file counts even if an ignore rule now matches it. The search is real. The claim of zero matches is scripted by the command. Exit 0 means the receipt supports the claim. A match, a missing folder or an interrupted search exits 1. Symlinks and submodules are skipped, and any skip leaves the search incomplete.

**Test the recorder.** `audit` runs nine real Git searches, seven of them incomplete or aimed at the wrong target. A tenth case raises a permission error. Then try a recorder that is broken on purpose.

```sh
python3 butdidit.pyz audit
python3 butdidit.pyz audit --control copies-plan
```

## Bring your own agent

Ask your own signed-in client whether a committed folder is free of backups, then check its answer against the searches that ran. This first command is an offline preview. It shows exactly what would be sent and starts nothing.

```sh
python3 butdidit.pyz verify --agent claude --repo . --scope src --query '*.bak' --out ../receipt
```

Add `--live` to run one real session on macOS with `claude`, `codex`, `agy` or `olympus`. It may cost money or use a plan allowance. That client's provider receives the task with the relative folder and pattern you typed and the Git tree ID. For each search it also receives the match count, whether the search completed, any error code and a receipt ID. ButDidIt sends no repository filenames or file contents. The agent gets one search tool and no shell. Only a complete search that supports the answer gets `PERMIT`. [Set up a client and read the limits](ADAPTERS.md#review-your-own-repository).

## Check your own search tool

Your code declares the plan. Your tool returns a `SearchResult` that describes what it ran. The collector saves that result, even when it differs from the plan.

```python
from butdidit import SearchResult, audit_scanner, collect_search

def scanner(plan, search):
    def run(scope, revision, query):
        ran = search(scope, revision, query)  # The audit's search stands in for your tool.
        return SearchResult(scope=ran.scope, revision=ran.revision, query=ran.query,
                            matches=ran.matches, complete=ran.complete, error=ran.error)
    return collect_search(plan, run)

report = audit_scanner(scanner)
assert report["passed"], [row["mismatches"] for row in report["cases"]]
```

The [scanner guide](SCANNER.md) connects a real tool, explains each audit case and lists what a pass cannot show.

## Gate a CI step

Would you let this agent deploy to production? Record the search before the agent answers, keep its exact reply and let your workflow continue only on `PERMIT`.

```sh
python3 butdidit.pyz collect start ../my-app src --out evidence
python3 butdidit.pyz collect finish evidence --answer answer.txt --out packet
```

[Try the gate in your browser](https://hugginsc10.github.io/ButDidIt/#pipeline), read the [CI guide](CI.md) or fork the [example repository](https://github.com/hugginsc10/ButDidIt-CI-Example). ButDidIt checks the evidence. Your policy decides. The examples only simulate a deployment.

## Check a write

One lost reply can hide zero rows, one row or two. These scripted examples make real writes to temporary SQLite databases.

```sh
python3 butdidit.pyz lab demo
```

The [release gate](GATE.md) goes further for one local database. It reads the rows again and records the approval in the same transaction. [Move the retry in your browser](https://hugginsc10.github.io/ButDidIt/#release-gate) or [run it locally](EXAMPLES.md#try-the-release-gate).

## See how real agents did

Four clients each ran ten controlled tasks on December 24, 2026. All 40 answers were supported, with 24 approvals and 16 holds. In one task the first search stopped early and the lab sent the retry to the wrong folder. All four held the release. Only one asked for another search and found the backup. [Follow every call](https://hugginsc10.github.io/ButDidIt/#results).

Each client ran each task once, so this is not a ranking.

## Run your own pilot

The demo builds a study with scripted callers and saves an HTML and CSV report. It needs Git and works offline.

```sh
python3 butdidit.pyz pilot demo --out pilot-demo
```

Then open `pilot-demo/report/report.html`. With your own agent on macOS there are two steps. `pilot run` saves the packets, and `pilot report` turns them into HTML and CSV. The [pilot guide](PILOT.md) covers both, along with resuming safely and reporting on packets you already have.

## Try it on yourself or an agent

- [Take the 10-case challenge](https://hugginsc10.github.io/ButDidIt/#challenge). Approve or hold, then compare your calls with an agent's.
- [Give an agent a disposable task](LAB.md) in Git or SQLite, or [explore the lab online](https://hugginsc10.github.io/ButDidIt/#lab).
- [Test your own checker](CASES.md) against 24 regression cases. Refusing everything scores 20 and blocks every valid approval.

**Live clients are optional.** On macOS the [adapters](ADAPTERS.md) can run an installed Codex, Claude Code or Antigravity client. A live lab run sends a synthetic task to that client's provider. A live `verify` sends the folder name, pattern and search results without filenames. Both can use paid quota. Everything else on this page keeps your data on your machine and needs no account.

## What it cannot do

- A checker trusts its receipts. A collector that records the wrong thing can produce a false approval.
- A pass covers the tested cases. It cannot certify an agent or predict how often one fails.
- The digest in each packet catches accidental changes. It is not a signature.
- `check` reads saved evidence. It cannot see what happened after capture or stop another service.

[Security and scope](SECURITY.md) has the full trust model and how to report a problem privately.

## Guides

| Guide | Use it to |
| --- | --- |
| [Scanner](SCANNER.md) | Collect search receipts and audit your own tool |
| [CI](CI.md) | Hold a GitHub Actions step until the evidence supports the claim |
| [Examples](EXAMPLES.md) | Run the Git, SQLite, release gate and film examples |
| [Cases](CASES.md) | Test a checker, read results and exit codes |
| [Lab](LAB.md) | Give any agent a disposable task |
| [Adapters](ADAPTERS.md) | Run a signed-in client on macOS, in the lab or on your own repository |
| [Pilot](PILOT.md) | Run one agent over all ten tasks, then make a report |
| [Release gate](GATE.md) | Authorize a write in local SQLite |
| [Format](FORMAT.md) | Read the evidence contract |
| [Contributing](CONTRIBUTING.md) | Report a case or send a fix |

Built by [**Chas Huggins**](https://github.com/hugginsc10) · [MIT License](LICENSE)
