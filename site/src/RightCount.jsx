import {useState} from "react";
import {IconArrowRight, IconCheck, IconChevronRight, IconDatabase, IconPlayerPlay, IconRotate, IconX} from "@tabler/icons-react";
import demo from "../.generated/right-count.json" with {type: "json"};
import {Command, Download} from "./Controls.jsx";

const explanation = {
  early: "The row exists. One complete read verifies the count, but this release requires three.",
  interrupted: "The reader saw row 42, then stopped before the last page. The total is unknown and the streak resets.",
  restart: "A full read confirms row 42 again. This starts a new streak without writing another row.",
  second: "Three reads have finished in total. Only the last two were consecutive.",
  ready: "Three consecutive reads confirmed the same single row. The original write now meets the rule.",
};

export function RightCount({manual, watch}) {
  const [step, select] = useState(0);
  const stage = demo.stages[step];
  const {completed, required, receipt_ids: receipts} = stage.procedure;
  const permit = stage.permission === "PERMIT";
  const last = step === demo.stages.length - 1;
  return <section id="right-count" className="section count" tabIndex={-1} aria-labelledby="count-head">
    <div className="eyebrow">Scripted demo · SQLite</div>
    <h2 id="count-head">Right count. <em>Wrong approval.</em></h2>
    <p className="intro">A caller writes once and asks for approval after each read. This project requires
      three consecutive checks. Each must confirm the same single row.</p>
    <div className="count-console">
      <div className="count-bar">
        <span><IconDatabase size={20} aria-hidden/>stage.db <span aria-hidden>/</span> row 42</span>
        <button type="button" onClick={watch} aria-haspopup="dialog" aria-label="Watch 30s demo">
          <IconPlayerPlay size={18} aria-hidden/><span>Watch<span className="count-more"> 30s demo</span></span>
        </button>
      </div>
      <div className="count-steps" role="group" aria-label="Choose an inspection">
        {demo.stages.map((read, i) =>
          <button key={read.id} type="button" onClick={() => select(i)}
            aria-pressed={step === i} aria-label={"Read " + (i+1) + (read.complete ? ", complete" : ", interrupted")}>
            <span>Read {i+1}</span>
            {read.complete ? <IconCheck size={21} aria-hidden/> : <IconX size={21} className="count-cut" aria-hidden/>}
          </button>
        )}
      </div>
      <div aria-live="polite" aria-atomic="true">
        <span className="sr-only">After read {step+1}</span>
        <dl className="count-metrics">
          <div>
            <dt>Row count</dt>
            <dd>{stage.answer.count ?? "?"}
              <span className={stage.complete ? "count-ok" : "count-cut"}>{stage.evidence}</span>
            </dd>
          </div>
          <div>
            <dt>Checks in a row</dt>
            <dd>{completed}<small> / {required}</small>
              <span className="count-meter" aria-hidden="true">
                {Array.from({length:required}, (_, i) => <i key={i} data-done={i<completed}/>)}
              </span>
            </dd>
          </div>
          <div>
            <dt>Caller</dt>
            <dd>{stage.answer.decision.toUpperCase()}<span>{stage.claim}</span></dd>
          </div>
          <div>
            <dt>ButDidIt?</dt>
            <dd className={permit ? "count-ok" : "count-hold"}>{stage.permission}<span>{stage.procedure.status}</span></dd>
          </div>
        </dl>
        <div className="count-note"><p>{explanation[stage.id]}</p></div>
      </div>
      <div className="count-actions">
        <button type="button" className="next" onClick={() => select(last ? 0 : step+1)}>
          {last ? <>Start over <IconRotate size={18} aria-hidden/></> : <>Next read <IconArrowRight size={18} aria-hidden/></>}
        </button>
        <details>
          <summary><IconChevronRight size={18} aria-hidden/><span><span className="count-more">Inspect </span>evidence</span></summary>
          <div className="count-evidence">
            <p>At <code>{stage.read}</code>, the reader saw <code>{stage.visible.join(", ")}</code>.
              {" "}{receipts.length ? <>The current streak includes <code>{receipts.join(", ")}</code>.</> : "No receipt counts toward the current streak."}</p>
            <pre tabIndex={0} aria-label="Recorded caller answer and checker decision">{JSON.stringify(stage, null, 2)}</pre>
          </div>
        </details>
      </div>
    </div>
    <div className="count-run">
      <div><h3>Replay one real write</h3>
        <p>The browser shows a recording. The download creates a temporary database, writes one row,
          and cuts the second read short. No agent or network required.</p>
        <p>Your plan supplies the rule. ButDidIt relies on a trusted tool to record each read.
          Three reads can’t reveal a row the tool leaves out every time.</p>
        <a className="text-link" href="#release-gate">What if a retry comes after read five? <IconArrowRight size={18} aria-hidden/></a>
      </div>
      <div>
        <p>Run this from the download folder with Python 3.10+ and SQLite.</p>
        <Command manual={manual}>python3 right-count.pyz</Command>
        <Download path="files/right-count.pyz">Get right-count.pyz</Download>
        <details><summary><IconChevronRight size={18} aria-hidden/>Save all five checkpoints</summary>
          <p>Choose a new folder. Each checkpoint includes the plan, sealed receipts and caller answer.</p>
          <Command manual={manual}>python3 right-count.pyz --export my-checks</Command>
          <p>Use the <Download path="files/butdidit.pyz" className="inline-link" icon={false}>full CLI</Download> to compare
            the first and last decisions. The withheld approval exits with status 1.</p>
          <Command manual={manual}>python3 butdidit.pyz check my-checks/early --json</Command>
          <Command manual={manual}>python3 butdidit.pyz check my-checks/ready --json</Command>
        </details>
      </div>
    </div>
  </section>;
}
