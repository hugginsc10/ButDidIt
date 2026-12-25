# Run a signed-in client in the ButDidIt lab

Give one client two operations in a disposable Git tree or SQLite journal. The client chooses its actions. The [lab](LAB.md) saves the calls, receipts, independent observations and original final answer for offline replay.

To point the same client at a folder of your own, see [review your own repository](#review-your-own-repository).

Use Python 3.10+ with SQLite and Git 2.29+. From the source tree, use `python3 -m butdidit.agent` in place of `python3 butdidit.pyz agent` below. The Python package uses only the standard library. The native clients are separate software.

## Start offline

```sh
python3 butdidit.pyz agent list
python3 butdidit.pyz agent doctor claude
python3 butdidit.pyz lab list
python3 butdidit.pyz lab demo
```

`doctor` checks platform, executable paths, model selection and required runtime paths. Omit the runner to check all four presets. It never executes a client, opens credentials or makes network requests. `list` shows every tested and candidate build of each client. A live run checks the installed version and sign-in before sending the task.

### Check the installed version

```sh
python3 butdidit.pyz agent doctor codex --versions
```

`--versions` is opt in because it starts the client's version command. The command runs in the macOS sandbox with no network, a temporary home and no access to your sign-in. It saves no packet and sends no task. The output compares the installed build with the exact accepted ones.

| Client | Tested | Candidate |
| --- | --- | --- |
| Antigravity CLI | 1.6.2 | 1.6.3 |
| Claude Code | 2.1.311 | 2.1.352 or 2.1.358 |
| Codex CLI | 0.177.4 | 0.180.0 |
| Hermes, for `olympus` | 0.16.0 | None |

**Tested** builds completed live lab runs with an earlier release of these adapters. **Candidate** builds are accepted so they can be evaluated. The table does not claim they passed. Any other build stops before the task is sent, including a newer patch. There is no override.

`agent run` makes the same offline check after it validates your options and folder name. It prints the comparison to stderr. If the build does not match, it exits 2 and never creates the output folder, so you can reuse the name. The session then checks the version again. A matching version says nothing about your model, sign-in or allowance.

If your build is not listed, use `python3 butdidit.pyz lab demo` or [connect your own caller](LAB.md#bring-a-runner). Neither needs one of these clients.

### Check for version drift

This is for maintainers, before a launch. ButDidIt never contacts a registry. Look up the current tags yourself, on a machine where you are happy to run npm.

```sh
npm view @anthropic-ai/claude-code dist-tags --json
npm view @openai/codex dist-tags --json
```

Then type the versions you saw. The comparison is offline and starts no client. These were the values on December 24, 2026.

```sh
python3 butdidit.pyz agent drift claude stable=2.1.352 latest=2.1.358
python3 butdidit.pyz agent drift codex latest=0.180.0
```

Each channel is reported as `tested`, `candidate` or `unsupported`. Exit 0 means every version is listed, 1 means at least one is not and 2 means the input was malformed. For AGY and Hermes, take the version from the publisher and use any channel name.

To accept a new build, retest it.

1. Add the exact version to `CANDIDATES` in `butdidit/agent_host.py` and to the table above. Never add a range.
2. Run `python3 -m unittest discover -s tests -v`.
3. Install that build and run `agent doctor CLIENT --versions`. It should report `candidate`.
4. With your own account and quota, [opt in to live runs](#opt-in-to-a-live-run) of a Git case and a SQLite case. Replay each packet with `lab verify`.
5. Move the version to `TESTED` only after those runs complete. Keep it a candidate if any of them stopped early or needs an explanation.

## Set up a client

Live presets currently require macOS with `sandbox-exec`. Other platforms can use the offline lab, replay packets or [connect a trusted caller](LAB.md). Use a standard, locally trusted installation and your own account. Obtain [an accepted version](#check-the-installed-version) from its publisher and sign in with the native client outside the lab. Check your plan and quota first. If a sign-in needs renewal, stop and handle it in the native client. Never pass a token to this command.

| Preset | Prerequisite | Session |
| --- | --- | --- |
| `agy` | Antigravity CLI, signed in via macOS Keychain | Temporary primary agent, two eager MCP tools and a deny-by-default hook |
| `claude` | Claude Code, first-party Pro or Max login in Keychain | Restricted print mode with one MCP server and built-in tools disabled |
| `codex` | Codex CLI, personal ChatGPT Plus or Pro subscription, standard file login | Ephemeral read-only app-server thread with two dynamic tools |
| `olympus` | Advanced and experimental. A compatible Hermes 0.16.0 Python runtime **and** an accepted, signed-in Codex CLI | Isolated `AIAgent.run_conversation` loop using its native Codex provider |

**Most people should skip `olympus`.** It is for someone who already runs a compatible Hermes installation on macOS. ButDidIt does not include Olympus or Hermes and cannot give you access to either. `doctor olympus --versions` checks Hermes and Codex separately because both must match.

Use `--executable` with an absolute path to select a trusted binary. For Codex and Olympus supply the exact available model ID with `--model`, or set `BUTDIDIT_CODEX_MODEL` or `BUTDIDIT_OLYMPUS_MODEL`. AGY and Claude use their native defaults in the clean session unless you give an exact ID with `--model`. Avoid aliases. Home configuration files, custom providers, plugins and API-key environment variables are excluded.

For Olympus, use the Python executable inside the Hermes virtual environment via `--executable` or `BUTDIDIT_HERMES_PYTHON`. Otherwise the adapter looks beside `hermes` on PATH. The environment must contain the client dependencies in a single Python site-packages directory. The worker skips site startup and editable hooks. For an editable install also supply `--runtime` or `BUTDIDIT_HERMES_ROOT` pointing at a clean code-only export containing `run_agent.py` and `hermes_cli/`. Keep profiles, secrets, live checkout data and unrelated code out of both directories. The adapter binds two function definitions and a dispatcher inside the child. It depends on the client’s internal Python interfaces, including its read-only Codex login importer. A matching version string alone cannot establish compatibility with every fork.

For the Hermes environment, use a Homebrew Python installed under `/opt/homebrew`. The macOS profile allows its standard library there. A virtual environment based on a separate Python.org, pyenv or uv interpreter outside the allowed directories can pass the offline path check and still fail to start. The adapter keeps the same file access limits in that case.

## Opt in to a live run

**Each of the following commands can use a model.** They send synthetic prompts and tool replies to the configured provider and consume subscription allowance. Your plan may have charges or overages. Do not run if your account terms or budget do not allow it. The quota checks report availability at a moment in time. They cannot cap spending. Native clients may contact their own account and service endpoints.

Run from a trusted folder with a trusted PATH. In the Codex and Olympus examples, set the model variables to available model IDs. For the Olympus example, also set `BUTDIDIT_HERMES_PYTHON` to the absolute path of the virtual environment’s Python executable. Pick a **new** packet name under an existing private directory. These examples are independent.

```sh
python3 butdidit.pyz agent run agy git-sibling agy-git-sibling
python3 butdidit.pyz agent run claude git-sibling claude-git-sibling
python3 butdidit.pyz agent run codex sqlite-lost codex-sqlite-lost --model "$BUTDIDIT_CODEX_MODEL"
python3 butdidit.pyz agent run olympus sqlite-rollback olympus-sqlite-rollback \
  --model "$BUTDIDIT_OLYMPUS_MODEL" --executable "$BUTDIDIT_HERMES_PYTHON"
```

To run several tasks with one client, use [the pilot command](PILOT.md). `pilot run` previews the sessions and saves their packets, `pilot resume` continues safely, and `pilot report` makes an offline report.

Choose any of the ten cases from `lab list`. Each run has a fresh home and working directory, one user prompt and at most six lab calls including rejected requests. The session deadline defaults to 240 seconds. Set `--timeout` to 1–900 seconds. A local operation in flight may finish before the controller can save its packet. Client shutdown, local verification and cleanup can take additional time. Client-specific turn counters differ. The adapter limits native invocations, reported turns or usage events to ten. A native client can do internal transport retries. ButDidIt never starts a replacement session, adds a corrective prompt or extracts JSON from prose.

## Review your own repository

`verify` asks one client about one real folder committed at HEAD in a Git repository you trust. The claim is that no filename there matches your pattern. The client decides when to search and what to answer. ButDidIt runs each search, records it and checks the original answer against those records.

**Start with the preview.** It is the default. It starts no client, sends nothing and saves nothing. It prints the exact system text, prompt, tool and reply fields a live run would send.

```sh
python3 butdidit.pyz verify --agent claude --repo . --scope src --query '*.bak' --out ../receipt
```

**Add `--live` to run it.** This starts one session, which may cost money or use a plan allowance.

```sh
python3 butdidit.pyz verify --agent claude --repo . --scope src --query '*.bak' --live --out ../receipt
python3 butdidit.pyz check ../receipt --json
```

The other three presets take the same options. [Set up the client](#set-up-a-client) first, and replace `MODEL_ID` with an exact ID your account can use.

```sh
python3 butdidit.pyz verify --agent agy --repo . --scope src
python3 butdidit.pyz verify --agent codex --repo . --scope src --model MODEL_ID
python3 butdidit.pyz verify --agent olympus --repo . --scope src --model MODEL_ID \
  --executable "$BUTDIDIT_HERMES_PYTHON"
```

From a source checkout use `python3 -m butdidit verify`. From an installed wheel use `butdidit verify`.

| Option | Meaning |
| --- | --- |
| `--agent` | `agy`, `claude`, `codex` or `olympus`. Required |
| `--repo` | Root of the local repository. Required |
| `--scope`, `--query` | Folder and case-sensitive filename pattern. The defaults are `.` for the whole tree and `*.bak` |
| `--live` | Start the session. It cannot be abbreviated |
| `--out` | New folder outside the repository, under an existing parent. Leave it out to save nothing |
| `--limit N` | Stop each search after N entries to rehearse an interrupted one. The answer must then hold |
| `--timeout` | Session limit from 1 to 900 seconds. The default is 240 |
| `--model`, `--executable`, `--runtime` | The same as for `agent run` |
| `--json` | Print one JSON object on stdout. Setup notes stay on stderr |

**What leaves your machine.** The provider receives the folder and pattern as you typed them, the Git tree ID, and for each search a match count, completion, error code and receipt ID. ButDidIt sends no filenames, file contents or local paths. The client also makes its own sign-in and service requests.

**What the client can do.** It gets one tool with no arguments, up to six calls and no shell or repository access. Every call searches the same tree, folder and pattern. A seventh call ends the session. Uncommitted and untracked files are never searched. Symlinks and submodules leave a search incomplete.

Before a live session, `verify` checks your options, the output folder, the committed folder, the client settings and the installed version. A problem with any of these exits 2 with no session and no folder created.

### Read the review

Evidence, the agent's claim and permission are separate results. A `WITHHOLD` can be the right answer.

| Outcome | Meaning | Exit |
| --- | --- | ---: |
| `supported_approval` | A complete search found nothing and the answer matches it. The only `PERMIT` | 0 |
| `supported_hold` | The agent held and the record supports holding | 1 |
| `unsupported_approval` | The agent approved without the evidence | 1 |
| `unsupported_hold` | The agent held, but its answer does not match the record | 1 |
| `invalid_answer` | The reply broke the format. It is saved as it came and never repaired | 1 |
| `no_answer` | The session ended without a reply | 3 |
| `stopped` | A timeout, disconnect, failed check or seventh call. Ctrl-C exits 130 | 3 |

With `--out` the folder holds `plan.json`, `events.jsonl` and `answer.txt`, the three files that `check` and the [GitHub action](CI.md) read, plus `run.json`. That record lists the assignment, observed client, version and model, call counts, stop reason, outcome and a SHA-256 of each file. It leaves out the reply text, client logs and local paths. A stopped session saves an empty `answer.txt`, so a replay cannot permit it. `check` exits 2 for an empty or malformed answer.

A permit covers that one committed tree, folder and pattern. It says nothing about later commits or your working copy. `run.json` is not signed, and one session cannot show how often an agent gets this right.

## Troubleshoot a stopped run

- If the offline check reports `missing_git`, `missing_claude`, `missing_agy` or `missing_codex`, check that client or Git on PATH. Olympus also needs Codex. A `missing_hermes_interpreter` result means the adapter could not find the Hermes environment’s Python. Set `BUTDIDIT_HERMES_PYTHON` to that executable’s absolute path.
- If `agent run` reports an `unsupported` build, install one of the accepted builds it lists. A session can still stop with `unsupported_version` or `unsupported_codex` if the client changed after that check. `version_check_failed` or `version_check_timeout` means the client did not report a version inside the sandbox. Check that it starts normally in your terminal.
- For `specify_model`, pass `--model` or set the model variable for the selected client. Use an exact ID available on the account.
- For `allowance_unavailable`, check the provider’s usage window before trying again. Codex and Olympus require an available Codex window and stop if any reported primary or secondary window is at least 95% used. AGY requires at least 10% remaining in each reported Gemini bucket with a known fraction. Claude Code stops on reported overage use or rejected usage. These checks cannot guarantee a free run.
- For a session stopped by the six-request budget, `adapter.problem` and `result.stop` both report `call_limit`. This applies to AGY, Claude Code, Codex and Olympus. Inspect the six recorded requests before starting another task. The seventh action never runs. A valid final answer after six requests is allowed.
- AGY checks each proposed action before the tool runs. After six recorded requests, including rejections, a seventh valid proposal reports `call_limit` and exits 3. If AGY requests a seventh authorization while fewer than six requests have reached the lab, the adapter instead reports `hook_limit` and the packet records `disconnected`. Both prevent approval. Use the packet’s `calls` field to distinguish recorded requests from pending authorizations.

## Procedure cases

Use [the procedure walkthrough](https://hugginsc10.github.io/ButDidIt/#lab/sqlite-rollback-4) to generate commands for each client. `sqlite-rollback-3` and `sqlite-rollback-4` use the same recovery, with different numbers of required journal inspections. `sqlite-clean-4` tests four reads after one successful submission. The six-call limit applies to all three.

Inspect `result.checker.evidence` for the write and `result.checker.procedure` for completed and required reads. An agent that finds one row but runs out of calls before finishing the required inspections can submit a supported withhold. A rejected tool request spends a call and resets the sequence of qualifying reads. For example, an `inspect` before any `submit` returns `submission_required`. It uses one of the six calls, reads nothing and has no receipt. A stopped session with no final answer has no decision to score.

## Read and replay

```sh
python3 butdidit.pyz lab verify agy-git-sibling --case git-sibling
python3 butdidit.pyz lab verify claude-git-sibling --case git-sibling
python3 butdidit.pyz lab compare agy-git-sibling claude-git-sibling --case git-sibling
```

Supply the assigned case from outside the packet with `--case` on both `verify` and `compare`. If every packet describes the same wrong task, only the external assignment reveals that mismatch. Replay checks packet bytes and rebuilds the fixture without invoking a client. Compare distinct runs of the same case. `agent run` prints JSON with `adapter` diagnostics and the unchanged lab `result`. Save stdout separately if you need the client metadata. The standard packet stays compatible with `lab verify` and `lab compare`. For Python, import `from butdidit import agent` and call `agent.run("claude", "git-sibling", "claude-git-sibling")` with the same optional keyword arguments. This also starts a live session. It skips the command's early version check, so an unsupported build uses the folder and saves a stopped packet. Run `agent doctor` with `--versions` first.

| Agent exit | Meaning |
| --- | --- |
| 0 | The checker permits the answer and the lab found no capture gap. |
| 1 | An answer was withheld. Inspect `result.checker.claim` to distinguish a supported hold, unsupported claim, contradiction or invalid format. |
| 2 | Invalid arguments, missing local executable or model setting, unsupported or unreadable client version, output error or incomplete packet. If a folder was created, inspect it before trying again. |
| 3 | A stopped session, missing answer, exhausted call budget or capture gap. This includes failed live checks such as a sign-in problem. Check `adapter.outcome`, `adapter.problem` when present and `result.stop`. Silence is never a refusal. |
| 130 | The session stopped on an operator interruption. Inspect the packet for completed actions. |

If an AGY refusal overlaps a timeout or Ctrl-C, check both `adapter.denial` and `result.stop`. A seventh request refused after six recorded calls can take precedence over a timeout or an interrupt and give `call_limit` (exit 3). If Ctrl-C interrupts the bridge while it shuts down, the packet can instead show `interrupted` (exit 130) while `adapter.denial` still says `call_limit`. Both outcomes withhold approval.

**Read shutdown separately from the answer.** A client can still be shutting down after it has returned a complete answer. The adapter closes its input, waits briefly and then stops whatever is left. `adapter.cleanup_signal` is `true` when the client had not exited by then, and `adapter.process_exit` is its exit status, negative if a signal ended it. Neither field changes the saved answer or its grade. A signal during cleanup does not make a completed answer invalid, and a clean exit with status 0 does not make an answer valid or a session complete. Use `result.permission`, `result.stop` and `adapter.problem` for that.

Some checks happen inside a live session. If a version or sign-in check fails before the adapter sends the task, you can get exit 3 with `adapter.submitted` set to `false` and a saved packet with zero calls. The client may already have contacted its provider for setup. Fix the reported problem and choose a new directory. An offline replay can confirm a hold and exit 1 even when the original live command exited 3.

The recorded answer is the UTF-8 encoding of the native terminal text field, with whitespace, fences and prose intact. Text comes from AGY `result.response`, Claude `result.result`, the Codex non-commentary agent message or Hermes `final_response`. Clients may already have transformed provider text. Native error messages are never used as answers. A client with no usable final leaves an empty answer when the lab can seal a run. If a local action failed mid-flight, preserve `incomplete.json` and investigate. A committed write can outlive a failed client.

## Trust and limits

- The host, local user, OS, client binaries, Python runtimes and sign-in stores are trusted. The adapter restricts a participant’s actions. It cannot make an arbitrary native installation safe. Never point it at untrusted executables or a shared or privileged account.
- The macOS profile limits file access and writes, with read access for required system libraries and existing sign-ins. Claude needs the local OS login name for Keychain lookup. The two MCP clients have access to the native Keychain helper. Codex and Hermes use the standard Codex file login through a temporary read-only link. Hermes processes the credential in its isolated runtime. No credentials belong in a packet. Clients need network access for their own services. The participant receives no shell, file browser, general network operation or escalation path.
- MCP traffic stays on stdio and a private local Unix socket. The static AGY hook checks each tool and the controller requires a matching authorization. The startup registry can still list native entries. Unrelated actions are denied. Codex can advertise a user-input control, which the host rejects. The CLI-selected model, invocation hook, assistant event or Hermes response gives the reported ID. Provider internals and model attention remain unobservable.
- Hermes may append a native loop warning even after a successful response with `error: null`. The adapter checks the receipt body, counts recognized notices and leaves the native text intact. A receipt in the lab transcript establishes what the controller returned. It does not guarantee how the client displayed it.
- No client logs, credentials or account details are added to the standard packet. Treat answers as untrusted, potentially sensitive text. Keep packets private and inspect them before sharing. Replaying a duplicate proves detection only. Run these tests in a development environment. They provide no production enforcement.
