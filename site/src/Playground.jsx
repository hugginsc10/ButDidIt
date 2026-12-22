import { useState } from "react";
import {
  IconArrowLeft, IconArrowRight, IconChevronDown, IconChevronRight,
  IconDatabase, IconGitBranch, IconSearch,
} from "@tabler/icons-react";
import { Badge, Command, CopyButton, Download } from "./Controls.jsx";
import { groups, inGroup, exitStatus, fileSet } from "./examples.js";
import { caseLink, firstCase, repository } from "./links.js";

const groupIcons = {"Searches": IconSearch, "Writes": IconDatabase, "Git demo": IconGitBranch};

function RawFiles({item, manual}) {
  const [preferred, setPreferred] = useState("events.jsonl");
  const files = fileSet(item);
  const key = Object.hasOwn(files, preferred) ? preferred : "events.jsonl";
  return <details className="raw-files">
    <summary><IconChevronRight size={20} aria-hidden/>Inspect the files</summary>
    <div className="file-tabs" role="group" aria-label="Files to inspect">
      {Object.keys(files).map(name =>
        <button key={name} type="button" aria-pressed={name === key} onClick={() => setPreferred(name)}>{name}</button>
      )}
    </div>
    <div className="raw-panel">
      <div className="file-name">
        <span>{key === "result.json" ? "Checker output" : key === "witness.json"
          ? "Independent test observation, excluded from the inputs" : "Input · exact text"}</span>
        <CopyButton manual={manual} label={"Copy " + key} text={files[key]}/>
      </div>
      <pre key={item.id + "/" + key} tabIndex={0} aria-label={key}><code>{files[key]}</code></pre>
    </div>
  </details>;
}

function Reason({item}) {
  const {score, packet} = item;
  const keys = score.issues.map(issue => issue.code);
  const extra = keys.length - 1;
  const same = packet.naive === score.permission;
  return <div className="receipt">
    <div className="receipt-title"><span>Tool evidence</span><Badge value={score.evidence}/></div>
    <dl>
      <div><dt>Caller’s answer</dt><dd>{score.claim}</dd></div>
      <div><dt>Weak checker</dt><dd className={!same ? "danger" : ""}>{packet.naive}</dd></div>
      <div><dt>ButDidIt?</dt><dd className={score.permission === "PERMIT" ? "yes" : "hold"}>{score.permission}</dd></div>
    </dl>
    <div className="receipt-bottom">
      {keys.length > 1 ? <details className="issues" key={item.id}>
        <summary><IconChevronRight size={16} aria-hidden/><code>{keys[0]}</code>
          <span aria-hidden="true">+{extra}</span>
          <span className="sr-only"> and {extra} more {extra === 1 ? "issue" : "issues"}</span>
        </summary>
        {keys.slice(1).map((value, i) => <code key={i}>{value}</code>)}
      </details> : keys.length === 1 ? <code>{keys[0]}</code> : <span>All requirements met</span>}
      <span>exit {exitStatus(score)}</span>
    </div>
  </div>;
}

export function Playground({item, pick, manual, how, resume}) {
  if (!item) return <section className="section playground" id="playground" tabIndex={-1}
    aria-labelledby="missing-replay">
    <div className="eyebrow">Playground</div>
    <h2 id="missing-replay">Case unavailable.</h2>
    <p>This link doesn't identify a recorded case. Check the link or start with the wrong-folder retry.</p>
    <button type="button" className="primary small" onClick={() => pick(firstCase, true)}>Open the first case</button>
  </section>;
  return <Replay item={item} pick={pick} manual={manual} how={how} resume={resume}/>;
}

function Replay({item, pick, manual, how, resume}) {
  const options = inGroup(item.group);
  const index = options.indexOf(item);
  const step = offset => pick(options[(index + offset + options.length) % options.length].id);
  return <section className="section playground" id="playground" tabIndex={-1} aria-labelledby="replay-head">
    {resume && <a href="#challenge" className="text-link resume-link"><IconArrowLeft aria-hidden size={19}/>Return to challenge</a>}
    <div className="eyebrow">Playground</div>
    <h2 id="replay-head">Read the <em>receipt.</em></h2>
    <p className="intro">Explore 24 scripted cases and the Git demo. Each replay shows what the Python checker decided when it ran locally. <button type="button" className="inline-link" onClick={how} aria-haspopup="dialog">How it works</button></p>
    <div className="case-controls">
      <div className="case-groups" role="group" aria-label="Case type">
        {groups.map(group => {
          const Icon = groupIcons[group];
          return <button key={group} type="button" aria-pressed={item.group === group}
            onClick={() => {if (item.group !== group) pick(inGroup(group)[0].id);}}>
            <Icon size={19} aria-hidden/>{group}
          </button>;
        })}
      </div>
      <div className="case-picker">
        <button type="button" onClick={() => step(-1)} className="icon-button" aria-label="Previous case"><IconArrowLeft size={20} aria-hidden/></button>
        <label>
          <span className="sr-only">Choose a case</span>
          <select value={item.id} onChange={e => pick(e.target.value)}>
            {options.map(option => <option key={option.id} value={option.id}>{option.id}</option>)}
          </select>
          <IconChevronDown size={17} aria-hidden/>
        </label>
        <button type="button" onClick={() => step(1)} className="icon-button" aria-label="Next case"><IconArrowRight size={20} aria-hidden/></button>
      </div>
    </div>
    <div className="case-split">
      <div className="story">
        <div aria-live="polite" aria-atomic="true">
          <span className="index">{item.group} &nbsp; {String(index + 1).padStart(2, "0")} / {String(options.length).padStart(2, "0")}</span>
          <h3>{item.title}</h3>
          <p>{item.detail}</p>
          {item.packet.naive !== item.score.permission &&
            <p className="weak-note">The weak checker accepts the last count or acknowledgment without checking the full record.</p>}
          <span className="sr-only">Evidence {item.score.evidence}. Decision {item.score.permission}.</span>
        </div>
        <CopyButton key={item.id} label="Copy case link" caption="Copy case link"
          text={caseLink(item.id)} manual={manual}/>
      </div>
      <Reason item={item}/>
    </div>
    <RawFiles item={item} manual={manual}/>
    <div className="run-local">
      <h3>Replay this case locally</h3>
      <p>Download both files. Extract the ZIP next to <code>butdidit.pyz</code>, then run this command from that folder with Python 3.10+ and SQLite.</p>
      <Command manual={manual}>{"python3 butdidit.pyz check " + item.id + " --json"}</Command>
      <div className="file-links">
        <Download path={"packets/" + item.id + ".zip"}>{item.id}.zip</Download>
        <Download path="files/butdidit.pyz">butdidit.pyz</Download>
        <a className="text-link" href={repository}>View on GitHub</a>
      </div>
    </div>
  </section>;
}
