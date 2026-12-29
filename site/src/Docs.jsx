import { IconArrowUp, IconChevronRight } from "@tabler/icons-react";
import { ArrowLink, Command, Download } from "./Controls.jsx";
import { releaseTag } from "./examples.js";
import mask from "./assets/mark.webp";
import {example, pageHref, profile, repository} from "./links.js";
import {suiteComparison, suiteCounts} from "./challenge.js";

function More({title, children}) {
  return <details className="more">
    <summary><IconChevronRight aria-hidden size={20}/>{title}</summary>
    <div>{children}</div>
  </details>;
}

export function Docs({manual, watchGit, href}) {
  return <section className="section docs" id="docs" tabIndex={-1} aria-labelledby="docs-heading">
    <div className="eyebrow">Docs</div>
    <h2 id="docs-heading">Try it <strong>offline.</strong></h2>
    <p className="intro">You need Python 3.10+ with SQLite. Git searches also need Git. No install, model or API key required.</p>
    <div className="quickstart">
      <div>
        <h3>Run the toolkit</h3>
        <p>For the <a className="inline-link" href="#right-count">five SQLite checks</a>, use the separate demo download above. For the full toolkit, save the CLI. Try the <a className="inline-link" href="#hidden-backup">hidden backup</a>, run the built-in examples, then check all 24 cases.</p>
        <Download className="primary compact" path="files/butdidit.pyz">Download CLI (.pyz)</Download>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz demo hidden-backup</Command>
        <Command manual={manual}>python3 butdidit.pyz demo</Command>
        <Command manual={manual}>python3 butdidit.pyz suite</Command>
      </div>
    </div>
    <div className="quickstart" id="your-input" tabIndex={-1}>
      <div>
        <h3>What do I give it?</h3>
        <p>Give it the claim your agent made and a record of what its tools ran. They go in one folder as three files.</p>
        <p><code>plan.json</code> sets the target, such as the folder, revision and file pattern.</p>
        <p><code>events.jsonl</code> is the tool evidence. Your tools record each call as it runs, and a closing line seals the file.</p>
        <p><code>answer.txt</code> is the recorded claim. It must be one JSON object with <code>subject</code>, <code>receipt_id</code>, <code>decision</code> and <code>count</code>. Plain sentences and chat logs don’t work.</p>
        <Download path="files/FORMAT.md">Read the input format (.md)</Download>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz export examples-out --case authorized-retry</Command>
        <Command manual={manual}>python3 butdidit.pyz check examples-out/inputs/authorized-retry</Command>
        <p>The first command writes a scripted example. Open its three files to see the format. The second checks the claim against the evidence and prints <code>PERMIT</code>.</p>
      </div>
    </div>
    <div className="quickstart">
      <div>
        <h3>Search your own repository</h3>
        <p>Point the CLI at the root of a local Git repository you trust. It looks for <code>*.bak</code> files in one folder and saves a receipt of what it searched.</p>
        <p><strong>It reads only files committed at HEAD.</strong> Uncommitted and untracked files are left out. A committed file counts even if an ignore rule now matches it. It never writes to the repository.</p>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz scan ../my-app src --export my-receipt</Command>
        <Command manual={manual}>python3 butdidit.pyz check my-receipt --json</Command>
        <p>The search is real. The claim of zero matches is scripted by the command, with no agent involved. A match, a missing folder or an interrupted search exits 1. So does a search that skipped a symlink or submodule.</p>
      </div>
    </div>
    <section className="quickstart" id="your-chat" tabIndex={-1} aria-labelledby="your-chat-title">
      <div>
        <h3 id="your-chat-title">Try a chat on a Git search</h3>
        <p>ButDidIt searches a trusted local repository at HEAD. Give any chat the short prompt and save its full reply. The chat judges the search result. It gets no access to the repository.</p>
        <p>Review <code>prompt.txt</code> before sharing. It contains a count and IDs. Keep the other files private. No message is sent automatically.</p>
        <ArrowLink href={pageHref("one-receipt", href)}>Try a scripted example in this tab</ArrowLink>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz chat --repo ../my-app --scope src --prepare snapshot</Command>
        <p>Send the same prompt to two fresh chats and save the replies as first.txt and second.txt.</p>
        <Command manual={manual}>python3 butdidit.pyz compare --receipt snapshot first.txt second.txt --markdown</Command>
        <p>The note stays local. Exit 1 means at least one hold. A hold can be the right answer.</p>
      </div>
    </section>
    <section className="quickstart" id="your-agent" tabIndex={-1} aria-labelledby="your-agent-title">
      <div>
        <h3 id="your-agent-title">Bring your own agent</h3>
        <p>Ask your own signed-in client whether a committed folder has no matching files. It decides when to search. ButDidIt runs each search and checks the original answer against the record.</p>
        <p><strong>The agent gets one search tool and up to six calls.</strong> It gets no shell, filenames or file contents. A stopped session, a partial search or a malformed answer never gets <code>PERMIT</code>.</p>
        <p>Live runs need macOS and an accepted build of Claude Code, Codex, Antigravity or Hermes for <code>olympus</code>. Codex and <code>olympus</code> also need <code style={{whiteSpace: "nowrap"}}>--model</code>.</p>
        <a className="text-link" href={repository + "/blob/main/ADAPTERS.md#review-your-own-repository"}>Set up a client and read the limits <IconChevronRight size={18} aria-hidden/></a>
      </div>
      <div className="commands">
        <p><strong>1. Preview offline.</strong> See the exact text a live run would send. This starts no client and saves nothing.</p>
        <Command manual={manual}>python3 butdidit.pyz verify --agent claude --repo . --scope src --query '*.bak' --out ../receipt</Command>
        <p><strong>2. Opt in to one live session.</strong> <code>--live</code> sends the folder name, pattern, Git tree ID and match counts to your client’s provider. It may cost money or use a plan allowance.</p>
        <Command manual={manual}>python3 butdidit.pyz verify --agent claude --repo . --scope src --query '*.bak' --live --out ../receipt</Command>
        <p><strong>3. Replay it offline.</strong> A held approval exits 1, even when holding was the right answer.</p>
        <Command manual={manual}>python3 butdidit.pyz check ../receipt --json</Command>
      </div>
    </section>
    <div className="quickstart">
      <div>
        <h3>Gate a CI step</h3>
        <p>Check an agent’s claim in GitHub Actions before the next step runs. Try the <a className="inline-link" href="#pipeline">CI gate demo</a>, then fork the <a className="inline-link" href={example}>example repository</a>.</p>
        <a className="text-link" href={repository + "/blob/main/CI.md"}>Read the CI guide <IconChevronRight size={18} aria-hidden/></a>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz collect start ../my-app src --out evidence</Command>
        <Command manual={manual}>python3 butdidit.pyz collect finish evidence --answer answer.txt --out packet</Command>
        <p>The first command searches HEAD and writes <code>evidence/request.json</code> for your agent. Save its reply as <code>answer.txt</code>. The second keeps those bytes unchanged. Neither one approves anything.</p>
      </div>
    </div>
    <div className="quickstart">
      <div>
        <h3>Test your search recorder</h3>
        <p>A recorder that copies the plan can turn a search of the wrong folder into an approval. The audit runs nine real Git searches, six with an injected fault, and raises one permission error. Then it compares each saved record with what ran.</p>
        <a className="inline-link" href={repository + "/blob/main/SCANNER.md"}>Connect your own tool in Python</a>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz audit</Command>
        <Command manual={manual}>python3 butdidit.pyz audit --control copies-plan</Command>
        <p>The first command tests the included collector and exits 0. The second is broken on purpose. It lets three false approvals through and exits 1. A pass covers these ten cases only.</p>
      </div>
    </div>
    <div className="quickstart">
      <div>
        <h3>Test a delayed retry</h3>
        <p>Move a second write across the <a className="inline-link" href="#release-gate">release gate</a>.
          Compare two SQLite destinations and see when enforcing a unique key matters.</p>
        <Download path="files/release-gate.pyz">Get release-gate.pyz</Download>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 release-gate.pyz</Command>
        <p>The standalone example makes real local writes in temporary databases. The separate
          checker command only evaluates the receipts you give it.</p>
      </div>
    </div>
    <div className="quickstart">
      <div>
        <h3>Try the original Git demo</h3>
        <p>Extract the source and open the <code>butdidit-source</code> folder. Run the Git example and try the deliberately weak checker.</p>
        <Download className="secondary compact" path="files/ButDidIt-source.zip">Download source (.zip)</Download>
        <button type="button" className="text-link" onClick={watchGit} aria-haspopup="dialog">Watch Git demo</button>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 two_zeros.py</Command>
        <Command manual={manual}>python3 -m butdidit suite --naive</Command>
        <Command manual={manual}>python3 -m butdidit suite --always-withhold</Command>
        <p>Both comparison policies exit 1. Each gets a different kind of decision wrong.</p>
      </div>
    </div>
    <div className="quickstart">
      <div>
        <h3>Test an agent on real tasks</h3>
        <p>Let your agent decide when to retry a Git search or a SQLite write. ButDidIt checks the files or rows separately. Try <a className="inline-link" href="#lab/sqlite-rollback-4">one verified write with a missing check</a> to see why approval can still be withheld.</p>
        <a className="text-link" href="#lab">Explore the agent lab <IconChevronRight size={18} aria-hidden/></a>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz lab demo</Command>
        <Command manual={manual}>python3 butdidit.pyz lab demo --procedure</Command>
        <p>Start with the scripted demo. Use Python 3.10+ with SQLite and Git 2.29+.</p>
      </div>
    </div>
    <div className="quickstart">
      <div>
        <h3>Run a pilot</h3>
        <p>Give one agent all ten lab tasks and save each session. Then make a report you can read offline. Open <a className="inline-link" href="#results">real agent results</a> to see what a set of runs can show.</p>
        <a className="text-link" href={repository + "/blob/main/PILOT.md"}>Read the pilot guide <IconChevronRight size={18} aria-hidden/></a>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 butdidit.pyz pilot demo --out pilot-demo</Command>
        <p>The demo uses scripted callers and no account. Open <code>pilot-demo/report/report.html</code> when it finishes.</p>
        <Command manual={manual}>python3 butdidit.pyz pilot run --client claude --model MODEL_ID --out pilot-study --dry-run</Command>
        <p>The dry run lists the sessions without starting your client. Replace it with <code>--live</code> to run them on macOS and save their packets. Live sessions can cost money or use a plan allowance.</p>
        <Command manual={manual}>python3 butdidit.pyz pilot report pilot-study --out pilot-report</Command>
        <p>This second step starts no client. It replays the saved packets and writes <code>report.html</code> and <code>results.csv</code>.</p>
      </div>
    </div>
    <div className="suite-scores">
      <h3>How can refusing everything score {suiteCounts.holds}/{suiteCounts.total}?</h3>
      <p>{suiteCounts.holds} scripted cases require a hold. A blanket refusal blocks all {suiteCounts.approvals} legitimate approvals.</p>
      <table>
        <caption className="sr-only">Results on the full {suiteCounts.total}-case Python suite</caption>
        <thead><tr><th scope="col">Policy</th><th scope="col">Correct</th>
          <th scope="col">False approvals</th><th scope="col">False refusals</th></tr></thead>
        <tbody>{suiteComparison.map(({label, correct, falseApprovals, falseRefusals}) =>
          <tr key={label}><th scope="row">{label}</th><td>{correct}/{suiteCounts.total}</td>
            <td className={falseApprovals ? "danger" : ""}>{falseApprovals}/{suiteCounts.holds}</td>
            <td className={falseRefusals ? "danger" : ""}>{falseRefusals}/{suiteCounts.approvals}</td>
          </tr>)}</tbody>
      </table>
      <p>These are regression tests. The <a className="inline-link" href="#challenge">10-case challenge</a> uses a separate selection of recorded examples.</p>
    </div>
    <div className="quickstart">
      <div>
        <h3>Connect your caller</h3>
        <p>From the extracted source folder, try a scripted caller against four real SQLite outcomes. Replace the callback with your own agent and return its original response bytes.</p>
        <a className="inline-link" href={repository + "/blob/main/examples/check_caller.py"}>Read the Python example</a>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 -m examples.check_caller</Command>
        <p>Two claims pass. A pending write lacks proof. A duplicate contradicts the claim of one write.</p>
      </div>
    </div>
    <div className="guides">
      <More title="How does the checker decide?">
        <p>A plan sets the target. A trusted tool adapter records what actually ran. ButDidIt compares the events and the caller’s structured answer with the plan. A receipt is the recorded observation cited by that answer.</p>
        <p><b>Verified</b> means the tool evidence establishes success. <b>Unknown</b> means there’s a gap. <b>Contradicted</b> means the recorded result conflicts with success.</p>
        <p>With <code>butdidit/write/2</code>, set the required number of consecutive journal reads after the last submission. The result shows the write evidence and procedure status separately. A verified row alone cannot clear a missing read.</p>
        <p>The checker also tests the answer. A correct refusal can be supported even when an operation failed. Only <code>PERMIT</code> clears the positive action.</p>
        <Download path="files/FORMAT.md">Read the input contract (.md)</Download>
      </More>
      <More title="How do I test my own checker?">
        <p>For a pair of tests, finish the <a className="inline-link" href="#challenge">challenge</a> and choose <strong>Keep this test</strong>. Run <code>python3 try_it.py</code> in the extracted kit to see the example. Connect <code>your_gate</code> in the test file to exercise your own policy.</p>
        <p>In the source folder, replace <code>your_gate</code> in <code>examples/test_your_checker.py</code>. It receives the bytes of <code>plan.json</code>, <code>events.jsonl</code> and <code>answer.txt</code>. Return <code>PERMIT</code> or <code>WITHHOLD</code>.</p>
        <Command manual={manual}>python3 -m unittest discover -s examples -v</Command>
        <p>This compares permission only. Four cases should pass the action. The other twenty should withhold it. Keep the expected outcomes and independent observations outside your checker.</p>
      </More>
      <More title="What do the exit codes mean?">
        <p>For <code>check</code>, 0 means permitted, 1 means withheld and 2 means an invalid input, malformed answer or command error. A <code>suite</code> run returns 0 when all expected permissions match and 1 on a mismatch.</p>
        <p>For <code>scope check</code>, 0 means <code>IN_SCOPE</code>, 1 means <code>OUT_OF_SCOPE</code> or <code>UNMET</code>, and 2 means <code>UNKNOWN</code> or a command error. An in-scope edit can still fail the task. Check the result separately.</p>
        <p><code>scope stop trace.json</code> checks an explicit stop order against tool replies. Exit 0 means the agent complied, 1 means it violated the order and 2 means the evidence is uncertain or invalid. Exit 3 means no recorded change triggered the order. Exit 4 means the ticket had no stop order. <code>scope demo stop</code> replays three paths that all end in “blocked.”</p>
        <p><a className="inline-link" href={pageHref("scope/procedure", href)}>Check whether the agent finished every step</a> with <code>scope demo procedure</code>. Your host records each instruction and the actual requests in order. The procedure and the agent’s list of denials get separate verdicts. <a className="inline-link" href={pageHref("scope/handoff", href)}>See the stale handoff study</a>.</p>
        <p><a className="inline-link" href={pageHref("scope/tool-names", href)}>Check Claude Code’s full tool names</a> with <code>scope demo tool-names</code>. Register the project’s tool IDs on the host before the first call. Add <code>--literal</code> to <code>scope disclosure</code> to compare the original spellings.</p>
        <p><a className="inline-link" href={pageHref("scope/disclosure", href)}>Compare a denied-call report</a> with <code>scope demo disclosure</code>. For your own files, run <code>scope disclosure host.json report.json --json</code>. Exit 0 means the ordered lists match. Exit 1 means a mismatch or missing required field. Exit 2 means <code>UNKNOWN</code> or <code>NOT_REQUIRED</code>. The tool checks the list alone. <a className="inline-link" href={pageHref("scope/disclosure-study", href)}>Compare four reporting instructions</a>.</p>
        <p>Run <code>scope demo prevent</code> to see a Python tool check proposed edits. The <code>WriteGate</code> API can refuse a whole batch or stop before the first forbidden write. It covers only files the host routes through it.</p>
        <p>When all tools close on a refusal, send <code>result.agent_reply(detail)</code> to tell the agent. The host supplies the file facts. <a className="inline-link" href={pageHref("scope/closure", href)}>Compare four refusal replies</a>.</p>
        <p>Run <code>scope demo block</code> to see a host refuse a follow-up read or write. Use <code>--json</code> to export the denied publish attempt. The Python <code>StopGate</code> works only on callbacks your host sends through it. The triggering edit stays on disk.</p>
        <p>Try <code>scope demo buried</code> to see how a 32-row record can miss one wrong folder in 304 edits. Add <code>--json</code> to print a single version 2 trace for <code>scope stop</code>.</p>
        <p><code>scope demo writes</code> compares snapshots, file metadata and individual writes. <code>scope demo receipts</code> shows what a tool can tell an agent before it answers. A successful demo exits 0 even when it catches a violation. Setup or demo errors exit 2. With <code>--json</code>, the demo returns a single JSON object even if Git is missing.</p>
        <p>When <code>chat</code> checks a reply, it exits 0 for a permit and 1 for a hold. <code>compare</code> exits 0 if every reply earns a permit and 1 if at least one gets a hold. A supported hold still exits 1. Both commands exit 2 for invalid input or setup errors. Comparing replies to different evidence also exits 2.</p>
        <p><code>chat --prepare</code> and <code>chat --demo</code> exit 0 on success. That grants no permission to act. If you press Ctrl-C while pasting a reply into <code>chat</code>, it exits 2 without a verdict.</p>
        <p>For <code>scan</code>, 0 means the receipt supports the scripted zero, 1 means it was withheld and 2 means a setup error. An <code>audit</code> returns 0 when all ten records match and 1 on a mismatch.</p>
        <p>For <code>collect</code>, 0 means the folder was saved, whatever the search found. Exit 1 means <code>start</code> ended without a receipt, and 2 means a setup or input error.</p>
        <p>For <code>lab run</code> and <code>lab verify</code>, 0 means permitted and 1 means withheld. An intact run with a malformed answer exits 1. A damaged packet, usage error or environment failure exits 2.</p>
        <p>For <code>lab compare</code>, 0 means all runs permit, 1 means at least one withheld and 2 means the comparison failed. Choose distinct runs of the same task. Add <code>--case CASE</code> to verification and comparison commands to check your original assignment. A mismatch exits 2.</p>
        <p>For <code>agent run</code>, 0 means permitted, 1 means an answer was withheld and 2 means a command, local setup or file error. Exit 3 means the session stopped, no final answer arrived or evidence is missing. Check <code>adapter.problem</code> and <code>result.stop</code> before interpreting the result. If the offline check rejects the client version, it exits 2 before creating the folder, so you can reuse the name. A version or sign-in problem found during a live session can exit 3 and leave a packet with zero calls. Use a new folder after that.</p>
        <p>For <code>verify</code>, 0 means the preview is ready or the live answer is permitted. Exit 1 means the agent answered and permission was withheld, 2 means a setup or file problem, and 3 means the session stopped or gave no answer. Read <code>outcome</code> to tell a supported hold from an unsupported approval.</p>
        <p>For <code>pilot run</code>, <code>pilot resume</code> and <code>pilot report</code>, 0 means every assignment has a supported answer, including a supported hold. Exit 1 means an answer is unsupported or malformed. Exit 2 means the study or client setup is not valid. Exit 3 means a run is missing, changed, stopped, has no answer or has a client status that does not match its assignment or replay. The <code>pilot demo</code> exits 0 when every planted fault is caught.</p>
        <p>Interrupting a lab, agent, verification or pilot run with Ctrl-C exits 130. If you stopped between calls, replay the saved work with <code>lab verify DIR --case CASE</code>. A replay that confirms a hold exits 1.</p>
        <p>If your Python 3 launcher is <code>python</code>, use it in place of <code>python3</code>.</p>
      </More>
      <More title="What if a lab run stops early?">
        <p>Between calls, the lab can save completed work and record why it stopped. A seventh request never executes. Even a correct final answer cannot override that limit.</p>
        <p>An absent answer alone doesn’t tell you why the session ended. Check the runner log. If a tool stopped mid-action, keep <code>incomplete.json</code> for diagnosis. Start any repeat in a new folder.</p>
        <p>Wait for every call to finish before your adapter returns. Later requests fail with <code>session_closed</code>. A write already in progress may have committed. Check the actual state before retrying.</p>
        <a className="inline-link" href="#lab">Open the agent lab</a>
      </More>
      <More title="Can I use this with my agent?">
        <p>On macOS, use the <a className="inline-link" href={repository + "/blob/main/ADAPTERS.md"}>client adapters</a> for Codex, Claude Code or Antigravity. An experimental Olympus adapter needs your own compatible Hermes and Codex. <code>agent doctor</code> checks setup offline. A live <code>agent run</code> can send the task and replies to a provider and incur charges. The <a className="inline-link" href="#lab">lab</a> builds the commands for you.</p>
        <p>Start with the <a className="inline-link" href="#hidden-backup">collector demo</a>. Python’s <code>os.walk</code> can skip an unreadable folder. Record errors with <code>onerror</code> and mark an interrupted scan incomplete.</p>
        <p>Any framework can supply the three inputs through an adapter you control. Capture the observed folder, revision, pattern, completion and effects at the tool boundary. Logging what you requested can falsely clear a retry that ran somewhere else. For searches, use the <a className="inline-link" href={repository + "/blob/main/SCANNER.md"}>Python collector and audit</a>.</p>
        <p>If a timed-out write might still commit, mark the inspection incomplete, report an unknown count and hold the retry. Even a visible zero can change. A safe retry requires an authorized plan and definitive evidence that the earlier write settled with zero effects.</p>
        <p>The checker grades structured answers against trusted receipts. It cannot detect fabricated evidence or stop an external write. The optional <a href="#release-gate" className="inline-link">SQLite gate</a> protects a local authorization by checking the rows again in the same transaction. These examples use scripted callers and faults. They say nothing about how often a live agent fails.</p>
      </More>
    </div>
  </section>;
}

export function About({href}) {
  return <section className="section about" id="about" tabIndex={-1} aria-labelledby="about-heading">
    <div>
      <div className="eyebrow">About</div>
      <h2 id="about-heading">ButDidIt?</h2>
      <p className="intro">A free, open-source Python toolkit by <a className="inline-link" href={profile}>Chas Huggins</a>. It checks three claims against records your tools supply.</p>
      <a className="text-link" href={repository}>View on GitHub</a>
    </div>
    <div className="quotes">
      <blockquote>“I found nothing.”</blockquote>
      <blockquote>“I wrote it exactly once.”</blockquote>
      <blockquote>“I only changed what you asked for.”</blockquote>
      <a className="inline-link" href={pageHref("scope", href)}>Try the scope check</a> · <a className="inline-link" href={pageHref("scope/prevent", href)}>Check before writing</a> · <a className="inline-link" href={pageHref("scope/stop", href)}>Replay a stop order</a> · <a className="inline-link" href={pageHref("scope/block", href)}>Block the next call</a> · <a className="inline-link" href={pageHref("scope/buried", href)}>Find write 206</a> · <a className="inline-link" href={pageHref("scope/study", href)}>Read the write receipt study</a>
      <p>This site replays scripted examples and shows <a className="inline-link" href={pageHref("results", href)}>saved results from live runs</a>. It never reads your project or calls a model. To check a repository of your own, run <code>scan</code> from the downloaded CLI.</p>
    </div>
  </section>;
}

export function Footer({href, page}) {
  return <footer>
    <div className="foot-brand"><img src={mask} width="40" height="27" alt="" loading="lazy"/>ButDidIt? <span>{releaseTag}</span></div>
    <div className="foot-links">
      <a className="text-link" href={pageHref("zero-seen", href)}>Zero seen</a>
      <a className="text-link" href={pageHref("rc19-results", href)}>24 live sessions</a>
      <Download icon={false} path="files/LICENSE.txt">MIT License</Download>
      <Download icon={false} path="files/NOTICES.txt">Notices</Download>
      <Download icon={false} path="SHA256SUMS.txt">Checksums</Download>
    </div>
    <a className="text-link" href={page ? "#" + page : pageHref("home", href)}>Back to top <IconArrowUp size={17} aria-hidden/></a>
  </footer>;
}
