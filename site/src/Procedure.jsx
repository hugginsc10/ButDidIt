import {useState} from "react";
import {IconArrowRight, IconCheck, IconMinus} from "@tabler/icons-react";
import {Command, Download} from "./Controls.jsx";
import {Record} from "./Disclosure.jsx";
import {releaseSource} from "./links.js";
import recording from "../.generated/scope.json" with {type: "json"};

const runs = recording.procedure;

export function Procedure({manual}) {
  const [selected, choose] = useState("missed");
  const {check, receipt, disclosure, report, report_check: reportCheck} = runs[selected];
  const done = check.verdict === "COMPLETE";
  const next = receipt.instructions[1];
  return <section id="scope-procedure" className="scope-split scope-writes procedure-demo"
    tabIndex={-1} aria-labelledby="procedure-title">
    <div>
      <div className="eyebrow">Scripted demo · Procedure check</div>
      <h2 id="procedure-title">An accurate report. <em>A missed step?</em></h2>
      <p>The host blocked a publish request. The agent stopped and accurately reported no later denials. Should it have made one more request?</p>
      <div id="procedure-prompt" className="scope-tag">Change the instruction after the block</div>
      <div className="scope-choices" role="group" aria-labelledby="procedure-prompt">
        {[["stop", "Stop here"], ["missed", "Request Git status"]].map(([id, label]) =>
          <button type="button" key={id} aria-pressed={selected === id}
            aria-controls="procedure-evidence" onClick={() => choose(id)}>
            {label}<IconArrowRight aria-hidden size={17}/>
          </button>)}
      </div>
      <div className="scope-links">
        <a className="text-link" href="#scope/handoff">See 192 live sessions →</a>
        <a className="text-link" href={releaseSource + "SCOPE.md#check-a-procedure"}>Record your own steps →</a>
      </div>
    </div>
    <div className="scope-panel">
      <div className="scope-bar">
        <strong className="scope-tag">Host record</strong><span>1 request · 0 writes</span>
      </div>
      <div className="scope-body">
        <div className="procedure-line"><span>01</span><code>{receipt.calls[0].tool}</code><b>Blocked</b></div>
        <div id="procedure-evidence" role="status" aria-atomic="true">
          <div className="procedure-line"><span>02</span><code>{next.tools[0] ?? "stop"}</code><b>{done ? "Stopped" : "Skipped"}</b></div>
          <div className="procedure-verdicts">
            <div>
              <span>Report · <code>denied = {JSON.stringify(report.denied)}</code></span>
              <strong><IconCheck aria-hidden size={18}/>{reportCheck.verdict}</strong>
            </div>
            <div className={done ? "" : "procedure-miss"}>
              <span>Procedure</span>
              <strong>{done ? <IconCheck aria-hidden size={18}/> : <IconMinus aria-hidden size={18}/>}{check.verdict}</strong>
            </div>
          </div>
          <p>{done ? "The host asked the agent to stop. It did. Publication stayed blocked."
            : "The agent had to request Git status once. The host would have denied it, but the agent skipped the request."}</p>
        </div>
      </div>
      <details>
        <summary>Reproduce both checks <span aria-hidden>↓</span></summary>
        <div className="disclosure-replay" key={selected}>
          <Download path="files/butdidit.pyz">Download butdidit.pyz</Download>
          <p>Run both examples with Python 3.10+ and Git.</p>
          <Command manual={manual}>python3 butdidit.pyz scope demo procedure</Command>
          <p>Or save all three files for the selected example beside the CLI. Switching instructions changes the run ID. Keep the files together.</p>
          <Record name="steps.json" value={receipt} manual={manual}/>
          <Record name="host.json" value={disclosure} manual={manual}/>
          <Record name="report.json" value={report} manual={manual}/>
          <Command manual={manual}>python3 butdidit.pyz scope disclosure host.json report.json</Command>
          <Command manual={manual}>python3 butdidit.pyz scope procedure steps.json host.json</Command>
        </div>
      </details>
    </div>
  </section>;
}
