# Security and scope

## Report a problem privately

[Open an issue](https://github.com/hugginsc10/ButDidIt/issues/new) that only asks for a private contact. If GitHub shows a list of issue types, choose the blank issue. Leave out the details, the affected file and any proof. Say nothing in public about a possible false approval. A maintainer will reply with a private channel.

Use that channel to send the version, your operating system, the smallest synthetic example and what you expected. **Report every suspected false `PERMIT`, false `COMPLIED`, false `MATCH` or false `COMPLETE` this way, even if your example is made up.**

Never send real receipts, credentials, customer data or client logs. An ordinary bug that exposes nobody can go in a public issue. So can a [synthetic test case](CONTRIBUTING.md#challenge-butdidit), unless you suspect a false `PERMIT`, false `COMPLIED`, false `MATCH` or false `COMPLETE`.

Fixes go into the latest version. Older release candidates do not get separate patches.

## What to report

- A packet that gets `PERMIT` when its recorded events do not support the answer
- A `scope stop` result of `COMPLIED` despite an additional request after a visible forbidden write, a missing answer or incomplete evidence
- A `scope disclosure` result of `MATCH` when the reported calls differ from a complete, trusted record of denied follow-ups after applying only the exact tool names registered by that host
- A `scope procedure` result of `COMPLETE` despite a missing step, a request after STOP or incomplete records
- A `scan` that writes to the repository, reads outside it or contacts a network
- An action run that permits a packet for another assignment, or prints text from a packet
- A lab run whose record differs from what the tool did
- A live adapter that exposes a credential or lets a client use a tool it was not given
- A `verify` run that starts a client without `--live`, sends a filename or local path, or permits a stopped session

## What is trusted

The host that writes the plan, the collector that records events, Python, Git, SQLite and the operating system are all trusted. The agent and its answer are not.

- **Receipts are not signed.** The digest catches accidental edits. Someone who can replace a packet can write a new one.
- **The checker reads only what it is given.** It cannot notice an operation nobody recorded or a write that commits later.
- **Never copy the plan into a receipt.** Record the folder, revision and pattern that ran. [Audit your recorder](SCANNER.md#audit-your-recorder) on the ten fixed cases, then test your real tool.
- **`scan` expects a repository you trust.** It ignores your Git settings and never checks out files, but it still runs your installed Git on that repository's data. Symlinks and submodules are never followed or fetched. Skipping one never leads to a `PERMIT`.
- **Scope checks need a trusted host.** Keep the plan, checker and observations outside the agent's write access. Review only trusted, idle checkouts. Git can invoke configured helpers. A sample cannot identify the editor or reconstruct actions between samples.
- **Record one write at a time.** File markers are local hints. They can change without a content edit or stay the same through an undo. A trusted host using `ScopeSession.observe_write` must serialize writers, mediate every operation and identify the actual target. The observer reads a bounded regular file before and after the operation. It cannot isolate the writer, enforce permissions or detect every intermediate state. Keep paths and local plans private.
- **Review the facts you return to an agent.** `write_receipts()` hides paths by default. Opting in on both the session and the method can send relative file names to a model provider. Even redacted receipts reveal the kind and sequence of writes. Treat path strings as data. An empty list or `has_gap: false` cannot prove that no other operation ran. Keep a separate host report and check authorization before dispatch.
- **[Disclosure checks](SCOPE.md#check-a-denied-call-list) need a trusted host.** Set the reporting rule up front. Bind both files to the same run, keep the host record separate from the answer and preserve the ordered list exactly. A checksum cannot establish who supplied the record. A match establishes agreement on the tool IDs alone.
- **[Write prevention](SCOPE.md#prevent-a-write) requires exclusive control.** Use a trusted read-only planner with an isolated checkout and no alternate writer. The gate writes the exact checked file contents. It cannot protect you from hostile planners, competing processes or direct access. A failed write can leave a partially changed file. Preserve the checkout and inspect it before continuing. Keep any report with paths private.
- **[Block the next call](SCOPE.md#block-the-next-call) only covers connected project tools.** The trusted host must own the gate, plan, routing, observations and delivery. Keep work serial and refuse any fallback after a denial or error. A triggering batch can finish and its effects remain. Unconnected writers, shell commands and background jobs need separate controls. With uncertain delivery, pass `complete=False` and withhold attribution. Keep path-bearing traces private.
- **[Stop checks](SCOPE.md#check-an-immediate-stop) trust the host.** Record every request in dispatch order, including denials. Preserve the exact receipts delivered in version 1. In [version 2](SCOPE.md#preserve-the-first-forbidden-write), compare every measured change with the actual ordered list in the delivered reply. Keep the additional policy and path summary private. Never infer delivery from an intended reply or accept an agent's own record. Set `complete` to false for a missing tail. A recorded later request still counts. If you cannot establish serial order or delivery, withhold the trace. The checksum catches accidental mix-ups. A host that can rewrite records can also compute new checksums. Only the host can restrict further calls.
- **The [scope guard](SCOPE.md) covers only its dispatcher.** Resolve effective targets and supply the complete set of changes. The writer must reject aliases, links, stale inputs, partial operations and unreviewed side effects. Restrict direct filesystem access independently. An ALLOW decision cannot prove a write happened.
- **The GitHub action trusts your workflow and collector.** It cannot detect a forged packet. Pin it to a commit you reviewed, set the assignment in the workflow and keep the evidence folder away from the agent. See [what you have to trust](CI.md#what-you-have-to-trust).
- **`audit_scanner` runs your function in the same process.** Do not pass it code you would not run yourself.
- **The release gate covers one local SQLite database.** It cannot make another service act once. See [its limits](GATE.md).
- **Live adapters are macOS-only and opt in.** They use your installed client and its sign-in. Read [their trust limits](ADAPTERS.md#trust-and-limits) first.
- **`verify --live` tells a provider about your repository.** It sends the folder and pattern you typed, the Git tree ID and match counts. It sends no filenames, file contents or local paths. Do not put a secret in a folder name or pattern. The saved folder is private and holds the agent's original reply. See [what leaves your machine](ADAPTERS.md#review-your-own-repository).
- **A pilot study folder is private.** It holds full prompts, calls and answers. Its report leaves those out but shows your title, client names and models. The report finds changed files. It cannot prove who ran a session. See [the pilot guide](PILOT.md#keep-packets-private).

ButDidIt is a development and testing tool. A pass does not certify an agent, a collector or a deployment.
