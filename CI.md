# Gate a CI step on evidence

Would you let this agent deploy to production? It says "No backups found." Its search read three of four folders.

ButDidIt checks the evidence. Your CI policy decides what runs next. [Try both outcomes in your browser](https://hugginsc10.github.io/ButDidIt/#pipeline) or fork the [example repository](https://github.com/hugginsc10/ButDidIt-CI-Example).

You need Git and Python 3.10+ with SQLite. There is nothing to install and no account or token to add.

## How it fits together

1. **Your workflow** picks the folder, revision and pattern.
2. **The collector** searches the committed files and saves what it saw.
3. **Your agent** gets a copy of `request.json` and replies.
4. **The action** checks the original reply against the evidence.
5. **Your policy** runs the next step only on `PERMIT`.

## Collect the evidence

Run the search before the agent answers.

```sh
python3 butdidit.pyz collect start ../my-app src --query '*.bak' --out evidence
```

This searches files committed at HEAD and creates a private folder. `request.json` holds the subject, a fresh receipt ID, the assignment, what the search observed and the reply format. It counts matches without naming them. Give the agent a copy of that file and keep the folder out of its reach.

The agent replies with one JSON object. Save its original bytes, then finish the packet.

```sh
python3 butdidit.pyz collect finish evidence --answer answer.txt --out packet
```

The reply is copied exactly. A missing ID stays missing and a malformed reply stays malformed. A reply over 4,096 bytes, a link or a pipe is refused. Both commands need a new output folder and never overwrite one.

Neither command grades the claim. Exit 0 means the folder was saved, whatever the search found. Exit 1 means `start` timed out and has no receipt, so no claim can pass. Exit 2 is a setup or input error. [`scan`](SCANNER.md#scan-a-repository) is a separate command that tests its own scripted claim.

To let a signed-in client on your own Mac choose when to search, use [`verify`](ADAPTERS.md#review-your-own-repository). It saves the same three files.

The same two steps work in Python.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from butdidit import finish_search, start_search

def ask_agent(request):
    # Scripted stand-in. Call your agent here and return its original bytes.
    return json.dumps(dict(subject=request["subject"], receipt_id=request["receipt_id"],
                           decision="approve", count=0)).encode()

with TemporaryDirectory() as tmp:
    request = start_search(".", "src", "*.bak", Path(tmp) / "evidence")
    packet = finish_search(Path(tmp) / "evidence", ask_agent(request), Path(tmp) / "packet")
    print(packet.check((Path(tmp) / "packet/answer.txt").read_bytes())["permission"])
```

## Check it in GitHub Actions

Replace `FULL_COMMIT_SHA` with the 40-character ButDidIt commit you reviewed. The [example repository](https://github.com/hugginsc10/ButDidIt-CI-Example) shows a whole workflow with the pin in place. Finish the packet with `--out "$RUNNER_TEMP/packet"` so the action finds it.

```yaml
permissions:
  contents: read

steps:
  # First check out your code, collect the evidence and save the packet in $RUNNER_TEMP/packet.
  - id: tree
    run: |
      tree=$(git rev-parse 'HEAD^{tree}')
      echo "id=$tree" >> "$GITHUB_OUTPUT"
  - id: evidence
    uses: hugginsc10/ButDidIt@FULL_COMMIT_SHA
    with:
      packet: ${{ runner.temp }}/packet
      scope: src
      revision: ${{ steps.tree.outputs.id }}
      query: "*.bak"
  - if: steps.evidence.outputs.permission == 'PERMIT'
    run: echo "Your deploy step goes here"
```

Run the `tree` step in the repository you searched, on the same commit. The action compares that ID with the packet. It never opens your repository, so it cannot tell whether the tree exists there.

The runner needs `python3` 3.10 or later on its path. Our CI runs the action on Ubuntu. Tests run its command on macOS and Windows too.

| Input | Set it to |
| --- | --- |
| `packet` | The folder that `collect finish` saved |
| `scope`, `query` | The assigned folder and pattern, taken from your workflow and never from the packet |
| `revision` | The assigned Git tree ID in full, 40 or 64 lowercase hex digits. A branch, tag or short ID is `invalid_input` |
| `subject` | The value passed to `--subject`, or leave it out for `repository` |

| Reason | Gate | Exit | Meaning |
| --- | --- | ---: | --- |
| `permitted` | PERMIT | 0 | A complete search of the assigned target supports the claim |
| `held` | WITHHOLD | 1 | The search was incomplete, found a match or does not fit the answer |
| `assignment_mismatch` | WITHHOLD | 1 | The packet is for another subject, folder, revision or pattern |
| `invalid_packet` | WITHHOLD | 2 | A file is missing, linked, damaged or malformed |
| `invalid_input` | WITHHOLD | 2 | An action input is empty or not valid |
| `check_error` | None | 2 | The check did not finish, so the outputs are empty |

Every reason except `permitted` fails the step, which stops the job. The outputs are `permission`, `evidence`, `claim` and `reason`. **Always compare `permission` with `PERMIT`.** Do not test for `WITHHOLD`, because a crashed step has no output.

**An error is not a finding.** `held` and `assignment_mismatch` mean the check finished and did not clear the claim. `invalid_packet` and `invalid_input` mean the files or inputs could not be used as given. With `check_error`, or a failed step with no outputs, the check did not finish and says nothing about the claim.

If the deployment is a separate job, pass `permission` through the first job's `outputs` and test it in the second job's `if`. Leave `continue-on-error` off a real gate. The example uses it only to show expected holds, then compares each `reason` with the one it expects. A failed step alone could be a crash.

### Why the gate held

The GitHub Actions step summary gives a reason and a next step for a valid reply
to the assigned search. If a search stopped early, a truthful hold can show
`UNKNOWN` evidence, a `SUPPORTED` reply and a `WITHHOLD` gate together. A claim
of zero on the same partial search can show `UNSUPPORTED` instead. A mismatched
assignment gets no explanation derived from the other search.

For an approved local packet folder, use `python3 butdidit.pyz check packet --markdown`
to draft a review note without paths or raw answers. This checks the packet's own plan.
Keep the action's independent assignment check in place.

### What the log can show

The action's own program writes only fixed words to its output, the summary and the four outputs. It never repeats the agent's text, filenames, folders or receipt IDs. It does not control the rest of the log.

- GitHub can print the action's inputs and environment. That includes the packet path, subject, scope, query and revision.
- `collect start --json` prints the whole request, including the receipt ID, the assignment and what the search observed. Leave off `--json` to keep the request out of the log.
- Your other steps and your agent can print anything they can read.

Do not put a secret in an input, a path or a pattern.

## What you have to trust

- **The workflow sets the assignment.** Someone who can edit the workflow can change the target or remove the gate. Protect it with code review.
- **The collector produces the evidence.** The seal catches accidental edits. It is not a signature. Someone who can write to the evidence folder can forge a packet that passes. Run the agent where it can read a copy of `request.json` and write only its answer.
- **The action comes from a commit you reviewed.** It loads its code from its own folder with Python's isolated mode, so modules in the checkout cannot replace it. The packet is data and is never run.
- **A pull request controls its own code and workflow.** Use the `pull_request` event with read-only permissions. Do not run untrusted code under `pull_request_target` or give this job a deployment secret.
- **The answer covers one tree.** A permit says nothing about later commits, untracked files, build output or the server you deploy to. Deploy the revision you checked.

This action covers the search claim only. It holds a write packet. Read [security and scope](SECURITY.md) before you rely on it.

## Try it from a checkout

The example commits a fixture, runs three real searches and prints which simulated deployment ran.

```sh
python3 -m examples.ci_gate
```

```text
clean        VERIFIED      PERMIT    deploy ran
interrupted  UNKNOWN       WITHHOLD  deploy did not run
backup       CONTRADICTED  WITHHOLD  deploy did not run
```

The [source](examples/ci_gate.py) is short. Its agent is scripted and always claims zero.
