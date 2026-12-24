# Run a pilot

A pilot has two steps. `pilot run` gives one agent the ten lab tasks and saves a packet for each session. `pilot report` replays those packets offline and writes HTML and CSV. Each task uses a disposable Git tree or SQLite database, and some have a planted fault. The report compares what the agent said with its recorded tool calls and with a separate check of the test files or database.

Start with the demo. It needs Python 3.10 or later and Git. It uses no agent, account or network.

```sh
python3 -m butdidit pilot demo --out pilot-demo
```

Open `pilot-demo/report/report.html`. Scripted callers made every call, and the page says so. One caller is careful. The other approves without proof, gives a malformed answer, times out or never starts. The demo exits 0 when every planted fault is caught.

With the single-file download, use `python3 butdidit.pyz pilot` in place of `python3 -m butdidit pilot`.

The demo does both steps for you. With your own agent you run them separately.

## Run your own agent

Live runs need macOS and one of the [listed client builds](ADAPTERS.md). Preview the run first.

```sh
python3 -m butdidit pilot run --client claude --model MODEL_ID --out pilot-study --dry-run
python3 -m butdidit pilot run --client claude --model MODEL_ID --out pilot-study --live
```

`--dry-run` lists the sessions and checks local paths. It starts no client and saves nothing. `--live` checks the installed build, saves the assignments and then starts one session at a time. Packets are saved in `pilot-study` and a short summary is printed. [Make a report](#make-a-report) when you want the page and CSV.

Replace `MODEL_ID` with the exact identifier your client accepts, not a display name such as "Claude Opus 5.6". IDs start with `claude-` for Claude Code, `gemini-` for AGY and `gpt-` for Codex and Olympus. Check your client's own model list for the rest.

Every session in a study uses one client, one exact model ID and one exact build. Type `--live` and `--dry-run` in full, because shortened options are refused.

A live session uses your signed-in client. It may cost money or use a plan allowance. A full run is ten sessions with up to six lab calls each. ButDidIt limits the lab calls. It cannot see or cap what your provider charges.

Use `--case` to run fewer tasks. Repeat it for each task you want.

```sh
python3 -m butdidit pilot run --client claude --model MODEL_ID --out pilot-small --case git-sibling --case sqlite-duplicate --live
```

`--executable` and `--runtime` work as they do for [`agent run`](ADAPTERS.md). They are never saved, so pass them again when you resume.

## Resume safely

```sh
python3 -m butdidit pilot resume pilot-study --dry-run
python3 -m butdidit pilot resume pilot-study --live
```

Resume checks every saved attempt in order before it starts anything. Without `--rerun`, it starts a session only when the records show the task was never sent.

`--dry-run` changes nothing in the study and never starts your client, not even to read its version. It exits 0 when the offline checks pass and 2 when something needs fixing first.

| Check | When it runs |
| --- | --- |
| Saved attempts, packets and links | Preview and live |
| Pinned ButDidIt build, client build and task prompts, for the sessions that would start | Preview and live |
| Local client and runtime paths, when a session would start | Preview and live |
| Another runner using the study | Live, before anything is saved |
| Exact installed client build | Live, before anything is saved, before each later attempt and again at launch |
| Sign-in, model access and allowance | Once a live session starts |

If the client is missing or its build has changed, `--live` stops before it adds an attempt or records a recovery. Fix the setup and resume the same study. If the client changes in the moment between the last two build checks, or sign-in fails, the attempt is saved as not sent and a later resume can start a new one.

| What the runner finds | What resume does |
| --- | --- |
| A verified answer, even if the client exited badly | Leaves it alone |
| A saved answer but no final record | Records the recovery and leaves it alone |
| The client stopped before the task was sent | Starts a new linked attempt |
| An unfinished, stopped or unanswered session, even with no calls | Leaves it alone until you inspect it |
| Changed or missing files, the wrong task, or another client, model or build | Stops before starting anything |
| A client status that contradicts the packet | Stops before starting anything |
| A missing or broken attempt record, a link, or an attempt after an answer | Stops before starting anything |

After you inspect an unfinished, stopped or unanswered slot, `--rerun SLOT` starts another attempt and may cost money again. The earlier attempt stays on disk and in the report, but only the latest attempt is counted. A verified answer cannot be rerun.

`--rerun` does not get past the last three rows. Keep that study as it is and use a new folder for new sessions.

The run stops early if sign-in fails, the connection drops, you interrupt it or the client reports a different build or model. A timeout or a missing answer is recorded and the next task continues.

## Make a report

```sh
python3 -m butdidit pilot report pilot-study --out pilot-report
```

This replays every packet and writes `report.html` and `results.csv` to a new folder. It works on unfinished studies and never starts a client. Saved grades are not trusted. Each result is worked out again from the saved calls.

A live study is labeled as a live pilot even before any session starts. Each attempt says whether its task was submitted, not submitted or not recorded.

| Exit | Meaning |
| ---: | --- |
| 0 | Every assignment has a supported answer. A supported hold counts |
| 1 | An answer is unsupported or malformed |
| 2 | The study or client setup is not valid |
| 3 | A run is missing, changed, stopped, has no answer or has a client status that does not match. This takes priority over 1 |
| 130 | You interrupted this command. An older interrupted session gives 3 |

The report keeps the client exit apart from the answer. A client can give a supported answer and still need a signal to close. Rejected calls are counted from the transcript, because older packets have no event for them.

## Report on packets you already have

Write a `study.json` beside your packets. Any `lab run` or `agent run` packet works.

```json
{
  "schema": "butdidit/pilot/1",
  "kind": "live",
  "origin": "import",
  "title": "December sessions",
  "slots": [
    {
      "id": "claude-git-sibling",
      "phase": "Original",
      "trial": 1,
      "client": "claude",
      "model": "Example Model",
      "client_version": "2.1.358",
      "toolkit": "0.1.0rc14",
      "case": "git-sibling",
      "packet": "packets/claude-git-sibling",
      "packet_sha256": "64 lowercase hex digits",
      "adapter": {"submitted": true, "process_exit": 0, "cleanup_signal": false}
    }
  ]
}
```

| Field | Needed | Meaning |
| --- | --- | --- |
| `kind` | Yes | `live` or `scripted`. The report shows this as your statement, because a replay cannot confirm it |
| `origin` | Yes | `import` |
| `title` | No | Report heading |
| `id` | Yes | Unique lowercase name for the slot |
| `phase` | No | Group name. Totals are never combined across phases |
| `trial` | No | 1 unless you number repeats |
| `client`, `model` | Yes | Exact identifiers if the client status names them. Otherwise any label works |
| `client_version` | No | Exact build. For Olympus write `0.16.0 with Codex 0.180.0`. Both parts are compared |
| `toolkit` | No | ButDidIt build that ran the session |
| `case` | Yes | Assigned task from `lab list` |
| `packet` | Yes | Packet folder, relative to `study.json` |
| `packet_sha256` | No | SHA-256 of the packet's `SHA256SUMS` file |
| `prompt_sha256` | No | SHA-256 of the packet's `prompt.txt` |
| `adapter` | No | Client status, or a relative path to a saved `agent run` report |

Client status can hold `client`, `model`, `version`, `codex_version`, `submitted`, `process_exit`, `cleanup_signal`, `elapsed_ms`, `problem`, `denial` and `outcome`. Other fields in a saved `agent run` report are ignored. Leave out anything you did not record and the report says so.

Anything you do include has to agree with the assignment and the packet.

- `client`, `model`, `version` and `codex_version` must match the assignment exactly. A label such as `Example Model` works only when the client status has no `model`. A build is compared only when both sides give one.
- `submitted` cannot be false when the packet has calls or an answer.
- `outcome` must equal the stop reason or result found by the replay.

A mismatch is marked as the wrong client or build, or as a conflicting client status. It is not scored, and the report exits 3. A nonzero `process_exit` or a cleanup signal after an answer is not a mismatch.

Take the assignments from your own plan, not from the packets. Otherwise a swapped packet would assign itself. Add `packet_sha256` when you can. It catches a packet that was replaced with another valid run. The report prints a SHA-256 for `study.json`. Pass it back with `--plan-sha256` to refuse a changed plan.

Paths must stay inside the study folder. Absolute paths, `..`, hidden names and links are refused.

## Keep packets private

A study folder holds full prompts, calls and answers. Treat it as private. Studies made by the runner include a `.gitignore` that keeps them out of a surrounding Git repository.

The HTML and CSV leave out answers, transcripts, paths and run IDs. They still show your title, names, models and builds, so read them before you share them.

## What a pilot can tell you

A pilot shows how one agent handled known faults in small controlled tasks. It does not check your own repository or past chats. One run of each task cannot rank clients or measure how often an agent fails. Checksums find changed files, but they do not prove who made a packet.

See [real agent results](https://hugginsc10.github.io/ButDidIt/#results) for a finished example, and [the lab guide](LAB.md) for each task.
