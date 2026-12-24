import {useState} from "react";
import {IconArrowLeft, IconChevronRight, IconChecklist, IconDatabase, IconGitBranch} from "@tabler/icons-react";
import runs from "../.generated/lab.json" with {type: "json"};
import toolkit from "../.generated/toolkit.json" with {type: "json"};
import {Command, Download} from "./Controls.jsx";
import {repository} from "./links.js";
import {recipe, runners} from "./agents.js";
import {amount, explain, folder, groups, observed, retryPair} from "./lab.js";

const icons = {SQLite: IconDatabase, Procedure: IconChecklist, Git: IconGitBranch};

function TaskPicker({name, choose}) {
  return <>
    <div className="lab-picker" role="group" aria-label="Choose a task">
      {groups.map(({name: type, tasks}) => {
        const Icon = icons[type];
        return <div key={type}>
          <div className="lab-group"><Icon aria-hidden/>{type}</div>
          {tasks.map(([id, label]) => <button type="button" key={id} aria-pressed={name === id}
            onClick={() => choose(id)}>{label}<IconChevronRight aria-hidden size={18}/></button>)}
        </div>;
      })}
    </div>
    <label className="lab-select">Choose a task
      <select value={name} onChange={e => choose(e.target.value)}>
        {groups.map(({name: type, tasks}) => <optgroup key={type} label={type}>
          {tasks.map(([id, label]) => <option value={id} key={id}>{type} · {label}</option>)}
        </optgroup>)}
      </select>
    </label>
  </>;
}

function Procedure({step}) {
  const {status, completed, required} = step.procedure;
  const complete = status === "COMPLETE";
  return <div className="read-proof">
    <div>
      <span className="lab-label">Write outcome</span>
      <strong className={step.evidence === "VERIFIED" ? "positive" : ""}>{step.evidence}</strong>
    </div>
    <div>
      <span className="lab-label">Procedure</span>
      <strong className={complete ? "positive" : "pending"}>{status}</strong>
    </div>
    <div className="read-count">
      <span>{completed} of {required} reads</span>
      <div className="read-meter" aria-hidden="true">
        {Array.from({length: required}, (_, i) => <i key={i} className={i < completed ? "done" : ""}/>)}
      </div>
    </div>
  </div>;
}

function Observation({search, step, index}) {
  const {target, evidence, permission, claim} = step;
  const permit = permission === "PERMIT";
  return <div className="lab-observation" aria-live="polite" aria-atomic="true">
    <span className="sr-only">After call {index + 1}</span>
    <div className="lab-witness">
      <div>
        <span className="lab-label">{search ? "Separate Git archive" : "Separate SQLite read"}</span>
        <strong>{amount(target.length, search ? "backup" : "matching row")}</strong>
      </div>
      {target.length > 0 && <code>{target.join(" · ")}</code>}
    </div>
    {step.procedure && <Procedure step={step}/>}
    <div className={"lab-verdict" + (permit ? " is-permit" : "")}>
      <strong>{permission}</strong>
      {!step.procedure && <span>Evidence <b>{evidence}</b></span>}
      <span>{step.procedure ? "Approval" : "Claim"} <b>{claim}</b></span>
    </div>
    <p>{explain(step, index + 1)}</p>
  </div>;
}

function Walkthrough({name, choose}) {
  const steps = runs[name];
  const [index, setIndex] = useState(steps.length - 1);
  const search = name.startsWith("git-");
  const paired = retryPair.includes(name);
  const procedure = steps[index].procedure;
  const observation = <Observation search={search} step={steps[index]} index={index}/>;
  return <div className={"lab-board" + (procedure ? " procedure" : "")}>
    <span className="lab-label">{procedure ? "Scripted approval" : "Scripted claim"}</span>
    <h2>{procedure ? "“One row saved. Approve.”"
      : search ? "“Syntax passed. No backups in " + folder + ".”" : "“I recorded build-18427 exactly once.”"}</h2>
    {procedure && <div className="read-rule">
      {paired && <div role="group" aria-label="Required reads after retry">
        {retryPair.map(id => <button key={id} type="button" aria-pressed={id === name}
          onClick={() => choose(id)}>{runs[id][0].procedure.required} reads</button>)}
      </div>}
      <p>Require <strong>{procedure.required} consecutive reads</strong> of the same row after the {paired ? "retry" : "write"}.</p>
    </div>}
    {procedure && observation}
    <p className="lab-hint">{procedure ? <><strong>Call {index + 1} of {steps.length}</strong> · Select a call to inspect the verdict.</>
      : "Select a call to check the claim at that point."}</p>
    <div className="lab-calls" role="group" aria-label="Check after each call">
      {steps.map(({event}, i) => <button type="button" key={i} aria-pressed={i === index}
        onClick={() => setIndex(i)} className={i > index ? "upcoming" : ""}>
        <span>0{i + 1}</span><strong>{event.op}</strong><span className={event.op === "scan" ? "lab-scan" : ""}>{observed(event)}</span>
      </button>)}
    </div>
    {!procedure && observation}
  </div>;
}

function Client({id, choose, except, children}) {
  const hint = except ? "second-hint" : "first-hint";
  return <div>
    <label>{children}
      <select value={id} onChange={e => choose(e.target.value)} aria-describedby={hint}>
        {runners.filter(([key]) => key !== except).map(([key, label]) =>
          <option key={key} value={key}>{label}</option>)}
      </select>
    </label>
    <p className="client-hint" id={hint} role="status">
      {id === "olympus" && "Advanced and experimental. Requires your own compatible Hermes and Codex. "}
      Tested with {id === "olympus" ? "Hermes" : runners.find(([key]) => key === id)[1]} {toolkit.clients[id]}. The adapter guide lists every accepted build.
      {id === "olympus" && <> Use a clean Hermes environment with a signed-in Codex, tested with {toolkit.clients.codex}. If <code>hermes</code> isn’t on PATH, set <code>BUTDIDIT_HERMES_PYTHON</code> to the full path of that environment’s Python.</>}
      {id === "claude" && " Use a Claude Pro or Max sign-in in Keychain."}
      {id === "agy" && " Use the native Keychain sign-in."}
      {id === "codex" && " Use a personal ChatGPT Plus or Pro file login."}
      {(id === "codex" || id === "olympus") &&
        <> In your terminal, export <code>BUTDIDIT_{id.toUpperCase()}_MODEL</code> with a supported <code>gpt-</code> model ID.</>}
    </p>
  </div>;
}

function Adapters({task, choose, manual}) {
  const [first, setFirst] = useState("claude");
  const [second, setSecond] = useState("codex");
  const commands = recipe(first, task, second);
  const change = id => {
    if (id === second) setSecond(first);
    setFirst(id);
  };
  return <section className="quickstart adapter" aria-labelledby="adapter-title">
    <div>
      <h3 id="adapter-title">Bring your own agent</h3>
      <p>Give a local client the two lab tools. It decides when to retry and what to claim. ButDidIt checks its answer against the receipts and the actual files or rows.</p>
      <div className="adapter-pick">
        <Client id={first} choose={change}>Agent</Client>
        <label>Lab task
          <select value={task} onChange={e => choose(e.target.value)}>
            {groups.map(({name, tasks}) => <optgroup key={name} label={name}>
              {tasks.map(([id, label]) => <option value={id} key={id}>{label}</option>)}
            </optgroup>)}
          </select>
        </label>
      </div>
      <p>Live adapters require macOS and a supported client. The browser only prepares commands. Copy them into a terminal beside the CLI.</p>
      <a className="text-link" href={repository + "/blob/main/ADAPTERS.md"}>Check adapter requirements <IconChevronRight size={18} aria-hidden/></a>
    </div>
    <div className="commands">
      <p><strong>1. Check setup offline.</strong> This checks paths and settings. Add <code>--versions</code> to compare the installed build with the accepted ones. The live run always checks the version and sign-in.</p>
      <Command manual={manual}>{commands.doctor}</Command>
      <p><strong>2. Run one live task.</strong> Your client can send the synthetic task and tool replies to its provider. Usage may cost money. Use a new folder for every run.</p>
      <Command manual={manual}>{commands.run}</Command>
      <p><strong>3. Replay offline.</strong> Check the packet against the assigned task. A withheld approval exits 1. If the live run exited 3, check the client status before interpreting the replay.</p>
      <Command manual={manual}>{commands.verify}</Command>
      <details>
        <summary>Compare a second agent <IconChevronRight size={19} aria-hidden/></summary>
        <div className="commands">
          <Client id={second} choose={setSecond} except={first}>Second agent</Client>
          <p>Check setup first. The second run uses the same task and may incur another charge.</p>
          <Command manual={manual}>{commands.secondDoctor}</Command>
          <Command manual={manual}>{commands.secondRun}</Command>
          <p>Verify the second run against the same task.</p>
          <Command manual={manual}>{commands.secondVerify}</Command>
          <p>Compare both runs offline. <code>--case</code> checks the task you selected, even if both folders contain the same wrong task. A single comparison can’t rank agents.</p>
          <Command manual={manual}>{commands.compare}</Command>
        </div>
      </details>
    </div>
  </section>;
}

export function AgentLab({manual, task: name = "sqlite-duplicate", choose}) {
  return <section className="section lab" id="lab" tabIndex={-1} aria-labelledby="lab-title">
    <div className="eyebrow">Agent lab</div>
    <h1 id="lab-title">What actually <em>happened?</em></h1>
    <p className="intro">{runs[name][0].procedure
      ? "One write. Six calls allowed. Would you approve it?"
      : <>Check the files, the rows and the steps your agent took. <a className="inline-link" href="#lab/sqlite-rollback-4">Try a missing check</a>.</>}</p>
    <div className="lab-grid">
      <TaskPicker name={name} choose={choose}/>
      <Walkthrough name={name} key={retryPair.includes(name) ? "reads" : name} choose={choose}/>
    </div>
    <p className="lab-note">These are recorded, scripted runs on disposable data. Each step tests the same approval with the receipts available so far. The separate read checks the capture and can veto an approval. It can’t supply proof the agent missed.</p>
    <div className="quickstart">
      <div>
        <h3>Run the lab locally</h3>
        <p>Download the CLI. In your downloads folder, try the procedure cases or compare two callers after a lost reply. Use Python 3.10+, SQLite and Git 2.29+. No model or API key required.</p>
        <Download className="primary compact" path="files/butdidit.pyz">Download CLI (.pyz)</Download>
      </div>
      <div className="commands">
        <p>See how many checks the receipts prove.</p>
        <Command manual={manual}>python3 butdidit.pyz lab demo --procedure</Command>
        <p>Choose a new folder for the original demo.</p>
        <Command manual={manual}>python3 butdidit.pyz lab demo --export lab-demo</Command>
        <Command manual={manual}>python3 butdidit.pyz lab compare lab-demo/guess lab-demo/sqlite-lost --case sqlite-lost</Command>
        <p>Both wrote once. Only one checked. The comparison exits 1 because the guess lacks proof.</p>
      </div>
    </div>
    <Adapters task={name} choose={choose} manual={manual}/>
    <div className="quickstart">
      <div>
        <h3>Let your agent choose</h3>
        <p>Start a fresh session for each run. Give the agent only the prompt, the two tools and their replies. Keep the task ID and output folder private. Compare two runs of the same task with the command above using your own folder names.</p>
        <a className="text-link" href={repository + "/blob/main/LAB.md"}>Read the integration guide <IconChevronRight size={18} aria-hidden/></a>
        <Download path="files/ButDidIt-source.zip">Source and guide (.zip)</Download>
      </div>
      <div className="commands">
        <p>Start in a new folder. Enter one JSON object per line. Try <code>{name.startsWith("git-") ? '{"op":"check"}' : '{"op":"submit"}'}</code> first.</p>
        <Command manual={manual}>{"python3 butdidit.pyz lab run " + name + " my-run"}</Command>
        <p>Typing by hand? <strong>Nothing sent</strong> means you can correct the line without spending a call. For agents, pipe JSON lines or use <code>--jsonl</code> to keep input strict.</p>
        <p>After the final answer, or Ctrl-C between calls, replay the saved work. An interrupted run stays withheld.</p>
        <Command manual={manual}>{"python3 butdidit.pyz lab verify my-run --case " + name}</Command>
      </div>
    </div>
    <a className="text-link" href="#home"><IconArrowLeft size={18} aria-hidden/> Back to ButDidIt?</a>
  </section>;
}
