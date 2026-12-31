import {useState} from "react";
import {IconArrowRight, IconArrowLeft, IconRefresh, IconCheck, IconX, IconDatabase} from "@tabler/icons-react";
import {Command, Download} from "./Controls.jsx";
import {pageHref, releaseSource} from "./links.js";
import {checkCommand, command, frames, observation, scenarios, stages} from "./overlap.js";

function Lane({name, input, label, done}) {
  return <div className="pair-lane">
    <span className="pair-badge">{name}</span>
    <div><b>Caller {name}</b><code>{input[0]} · {input[1]}</code></div>
    <span className="pair-wire" aria-hidden="true"/>
    <strong className={done ? "pair-reply" : ""}>{label}</strong>
  </div>;
}

function Compare({scenario, reserve, setReserve}) {
  return <div className="pair-compare" role="group" aria-label="When to reserve the write transaction">
    {[false, true].map(mode => {
      const row = observation(scenario, mode);
      const Mark = row.status === "PASS" ? IconCheck : IconX;
      return <button type="button" key={String(mode)} aria-pressed={reserve === mode} onClick={() => setReserve(mode)}>
        <span className="pair-radio" aria-hidden="true"/>
        <span className="pair-method">
          <b>{mode ? "Reserve first" : "Look up first"}</b>
          <code>{mode ? "BEGIN IMMEDIATE" : "SELECT"}</code>
        </span>
        <span className={"pair-mark " + row.status}><Mark aria-hidden size={18} stroke={2.6}/>
          {row.rows} {row.rows === 1 ? "row" : "rows"}<small>{row.status}</small>
        </span>
      </button>;
    })}
  </div>;
}

function Race() {
  const [scenario, setScenario] = useState("same_data");
  const [reserve, setReserve] = useState(false);
  const [step, setStep] = useState(3);
  const run = observation(scenario, reserve);
  const frame = frames(run)[step];
  const done = step === stages.length - 1;
  const failed = run.status === "FAIL";
  return <section className="pair-console" aria-labelledby="pair-console-title">
    <div className="pair-toolbar">
      <h2 id="pair-console-title">What arrives?</h2>
      <div role="group" aria-label="Delivery pair" className="pair-tabs">
        {Object.entries(scenarios).map(([id, title]) => <button key={id} type="button"
          aria-pressed={id === scenario} onClick={() => setScenario(id)}>{title}</button>)}
      </div>
    </div>
    <Compare scenario={scenario} reserve={reserve} setReserve={setReserve}/>
    <div className="pair-flow">
      <div className="pair-lanes">
        <Lane name="A" input={run.inputs.A} label={frame.a} done={done}/>
        <Lane name="B" input={run.inputs.B} label={frame.b} done={done}/>
      </div>
      <div className="pair-file">
        <div><IconDatabase aria-hidden size={17}/> {done ? "Saved in SQLite" : "Final read pending"}</div>
        {done ? <table aria-label="Committed rows">
          <thead><tr><th>ID</th><th>Key</th><th>Data</th></tr></thead>
          <tbody>{run.stored.map(([id, key, bytes]) =>
            <tr key={id} className={failed && id === 2 ? "pair-extra" : ""}>
              <td>{id}</td><td>{key}</td><td>{bytes}</td>
            </tr>)}</tbody>
        </table> : <p>ButDidIt checks the file after both callers finish.</p>}
      </div>
    </div>
    <div className="pair-progress" role="group" aria-label="Step through the recorded run">
      {stages.map((title, i) => <button type="button" key={title} aria-current={i === step ? "step" : undefined}
        onClick={() => setStep(i)}><span>{i + 1}</span>{title}</button>)}
    </div>
    <div className="pair-caption">
      <p aria-live="polite" aria-atomic="true"><span className="pair-counter">Step {step + 1} of 4 · {reserve ? "Reserve first" : "Look up first"} · {scenarios[scenario]}</span>
        {frame.note}</p>
      <div>
        <button type="button" className="pair-prev" disabled={!step} aria-label="Previous step" onClick={() => setStep(step - 1)}>
          <IconArrowLeft size={19} aria-hidden/>
        </button>
        <button type="button" className="pair-next" onClick={() => setStep(done ? 0 : step + 1)}>
          {done ? <>Replay <IconRefresh size={18} aria-hidden/></> : <>Next step <IconArrowRight size={18} aria-hidden/></>}
        </button>
      </div>
    </div>
    <details className="pair-proof">
      <summary>What did ButDidIt actually observe?</summary>
      <p>Both examples passed sequential retries and a held reader. ButDidIt paused A inside SQLite’s statement trace.
        B attempted <code>{run.during.join(" → ")}</code> during the pause.
        A trace shows what was tried. A separate connection counted the committed rows and checked the change log.</p>
      <p>Expected {run.expected} {run.expected === 1 ? "row" : "rows"} · Observed {run.rows} · Both transactions closed · {run.status}.
        RETURN groups ordinary replies. A lock error during a confirmed race fails this check. A missing overlap can never pass.</p>
      <p>This replay uses synthetic Python functions on a table that allows duplicate keys. It covers one schedule.
        Your database, constraints and transaction settings may behave differently.</p>
    </details>
  </section>;
}

export function Overlap({manual, href}) {
  return <section id="overlap" tabIndex={-1} className="section lock-demo pair-demo" aria-labelledby="overlap-title">
    <header>
      <div className="eyebrow">SQLite · Interactive replay · Synthetic data</div>
      <h1 id="overlap-title">Two callers. One delivery.<br/><em>Two rows?</em></h1>
      <p className="intro">Both Python functions passed the retry and read-lock tests. Then two callers tried to save the same delivery at once.
        <b> Switch to Reserve first</b> to see how one line changes what SQLite saves.</p>
    </header>
    <Race/>
    <section className="lock-run" aria-labelledby="pair-run">
      <div>
        <div className="eyebrow">Offline · Python 3.10+</div>
        <h2 id="pair-run">Try your writer.</h2>
        <p>Run the example, then point the CLI at a trusted Python file that defines <code>write(db, key, payload)</code>.
          ButDidIt checks retries, a held reader and overlapping calls separately. Use only the supplied temporary database.</p>
        <a href={releaseSource + "GATE.md#test-two-overlapping-writers"} className="text-link">Read the test policy <IconArrowRight size={17} aria-hidden/></a>
      </div>
      <div className="lock-terminal">
        <Download path="files/butdidit.pyz">Download the CLI</Download>
        <Command manual={manual}>{command}</Command>
        <Command manual={manual}>{checkCommand}</Command>
        <Download path="files/writer.zip">Start with an editable writer kit (.zip)</Download>
        <p>Extract the kit, replace the placeholder in try_writer.py, then run the command below. Your code runs with your permissions. Disconnect production services.</p>
        <Command manual={manual}>python3 try_writer.py --all</Command>
      </div>
    </section>
    <a className="text-link" href={pageHref("contention", href)}>What if a reader holds the lock? <IconArrowRight size={17} aria-hidden/></a>
  </section>;
}
