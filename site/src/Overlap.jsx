import {useState} from "react";
import {IconArrowRight, IconArrowLeft, IconRefresh, IconCheck, IconX, IconDatabase, IconChevronDown} from "@tabler/icons-react";
import study from "./repair-study.json" with {type: "json"};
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
          {row.rows} {row.rows === 1 ? "row" : "rows"}{" "}<small>{row.status}</small>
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
        onClick={() => setStep(i)}><span>{i + 1}</span>{" "}{title}</button>)}
    </div>
    <div className="pair-caption">
      <p aria-live="polite" aria-atomic="true"><span className="pair-counter">Step {step + 1} of 4 · {reserve ? "Reserve first" : "Look up first"} · {scenarios[scenario]}</span>
        {frame.note}</p>
      <div>
        {/* Keep keyboard focus when stepping back to the first frame. */}
        <button type="button" className="pair-prev" aria-disabled={step === 0} aria-label="Previous step"
          onClick={() => setStep(current => Math.max(0, current - 1))}>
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

function RepairStudy() {
  const {summary, evidence, pairs, clients, tasks, sessions, verifiedAnswers} = study;
  const passed = summary.supportedRepairs + evidence.supportedRepairs;
  return <section className="lock-replay pair-study" aria-labelledby="repair-title">
    <div className="eyebrow">RC37 · Live agent study · <time dateTime={study.completed}>{study.completed}</time></div>
    <h2 id="repair-title">Does more evidence help an AI agent fix the code?</h2>
    <p>In a separate experiment, {clients} coding agents each tried to fix {tasks} broken SQLite writers.
      Each agent saw each bug twice in fresh sessions. One ticket described the failure.
      The other added a record of the calls, replies and saved rows. Neither supplied a fix.</p>
    <div className="lock-split">
      <p><b>{summary.supportedRepairs} of {summary.assigned}</b> passed with the summary alone</p>
      <p><b>{evidence.supportedRepairs} of {evidence.assigned}</b> passed with the extra evidence</p>
    </div>
    <p><strong>Too close to tell.</strong> Only {pairs.complete} of the {pairs.assigned} pairs had a clear result on both tickets.
      In those pairs, {pairs.both + pairs.summaryOnly} repairs passed with the summary
      and {pairs.both + pairs.evidenceOnly} passed with the extra evidence. Just one pair differed.</p>
    <p>All {verifiedAnswers} returned functions passed the sequential retry check. <strong>{passed} passed every check.</strong> One
      raised a lock error instead of reporting a conflict. Three saved the expected number of rows, but we couldn’t
      confirm a competing write during the pause. One of the {sessions} sessions timed out without an answer.</p>
    <details className="lock-method">
      <summary>How we checked the repairs <IconChevronDown aria-hidden size={19}/></summary>
      <p>We randomized which ticket came first for each agent and bug. The ticket format and agent names
        stayed hidden during scoring. Each repair had to pass retries, a held reader and overlapping writes
        in both the CLI and the editable kit. Separate checks used inputs the agents never saw.</p>
      <p>The counts above include all assignments. An inconclusive result or a timeout cannot earn a pass.
        Two passes with extra evidence were paired with inconclusive results. The remaining incomplete
        pair had an inconclusive result and a timeout. All {pairs.unresolved} incomplete pairs involved the same agent.
        With so few pairs, we can’t rank agents or predict how often a real system would fail.</p>
      <a className="text-link" href={releaseSource + "site/src/repair-study.json"}>Inspect the counts and package hashes <IconArrowRight size={17} aria-hidden/></a>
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
    <RepairStudy/>
    <a className="text-link" href={pageHref("conflict", href)}>What if the caller never gets CONFLICT? <IconArrowRight size={17} aria-hidden/></a><br/>
    <a className="text-link" href={pageHref("contention", href)}>What if a reader holds the lock? <IconArrowRight size={17} aria-hidden/></a>
  </section>;
}
