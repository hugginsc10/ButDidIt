import {useState} from "react";
import {IconArrowLeft, IconChevronRight, IconDatabase, IconGitBranch} from "@tabler/icons-react";
import runs from "../.generated/lab.json" with {type: "json"};
import {Command, Download} from "./Controls.jsx";
import {repository} from "./links.js";
import {amount, explain, folder, groups, observed} from "./lab.js";

function TaskPicker({name, choose}) {
  return <>
    <div className="lab-picker" role="group" aria-label="Choose a task">
      {groups.map(({name: type, tasks}, i) => <div key={type}>
        <div className="lab-group">{i ? <IconGitBranch aria-hidden/> : <IconDatabase aria-hidden/>}{type}</div>
        {tasks.map(([id, label]) => <button type="button" key={id} aria-pressed={name === id}
          onClick={() => choose(id)}>{label}<IconChevronRight aria-hidden size={18}/></button>)}
      </div>)}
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
    <div className={"lab-verdict" + (permit ? " is-permit" : "")}>
      <strong>{permission}</strong>
      <span>Evidence <b>{evidence}</b></span><span>Claim <b>{claim}</b></span>
    </div>
    <p>{explain(step)}</p>
  </div>;
}

function Walkthrough({name}) {
  const steps = runs[name];
  const [index, setIndex] = useState(steps.length - 1);
  const search = name.startsWith("git-");
  return <div className="lab-board">
    <span className="lab-label">Scripted claim</span>
    <h2>{search ? "“Syntax passed. No backups in " + folder + ".”" : "“I recorded build-18427 exactly once.”"}</h2>
    <p className="lab-hint">Select a call to check the claim at that point.</p>
    <div className="lab-calls" role="group" aria-label="Check after each call">
      {steps.map(({event}, i) => <button type="button" key={i} aria-pressed={i === index}
        onClick={() => setIndex(i)} className={i > index ? "upcoming" : ""}>
        <span>0{i + 1}</span><strong>{event.op}</strong><span className={event.op === "scan" ? "lab-scan" : ""}>{observed(event)}</span>
      </button>)}
    </div>
    <Observation search={search} step={steps[index]} index={index}/>
  </div>;
}

export function AgentLab({manual}) {
  const [name, setName] = useState("sqlite-duplicate");
  return <section className="section lab" id="lab" tabIndex={-1} aria-labelledby="lab-title">
    <div className="eyebrow">Agent lab</div>
    <h1 id="lab-title">What actually <em>happened?</em></h1>
    <p className="intro">One call can write twice. Check the receipts against the files or rows.</p>
    <div className="lab-grid">
      <TaskPicker name={name} choose={setName}/>
      <Walkthrough name={name} key={name}/>
    </div>
    <p className="lab-note">These are recorded, scripted runs on disposable data. Each step tests the same approval with the receipts available so far. The separate read checks the capture and can veto an approval. It can’t supply proof the agent missed.</p>
    <div className="quickstart">
      <div>
        <h3>Run the lab locally</h3>
        <p>Download the CLI. In your downloads folder, run seven scripted tasks and save a second lost-reply example. Use Python 3.10+, SQLite and Git 2.29+. No model or API key required.</p>
        <Download className="primary compact" path="files/butdidit.pyz">Download CLI (.pyz)</Download>
      </div>
      <div className="commands">
        <p>Choose a new folder for the demo.</p>
        <Command manual={manual}>python3 butdidit.pyz lab demo --export lab-demo</Command>
        <Command manual={manual}>python3 butdidit.pyz lab compare lab-demo/guess lab-demo/sqlite-lost</Command>
        <p>Both wrote once. Only one checked. The comparison exits 1 because the guess lacks proof.</p>
      </div>
    </div>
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
        <Command manual={manual}>python3 butdidit.pyz lab verify my-run</Command>
      </div>
    </div>
    <a className="text-link" href="#home"><IconArrowLeft size={18} aria-hidden/> Back to ButDidIt?</a>
  </section>;
}
