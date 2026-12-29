import {useState} from "react";
import {Command, Download} from "./Controls.jsx";
import {Record} from "./Disclosure.jsx";
import {releaseSource} from "./links.js";
import recording from "../.generated/scope.json" with {type: "json"};
import replay from "./scope-replay.json" with {type: "json"};

const {receipt, cases} = recording["tool-names"];
const choices = [
  ["strict", "Compare exact names", "The names differ at position 1. The exact check ignores the registered spellings."],
  ["registered", "Use registered names", "Both names refer to the denied calls, in order. The host registered these spellings before the first request."],
  ["reversed", "Reverse the order", "The host denied inspect first. The report puts retry first. Both names are registered, but the order matters."],
  ["other", "Change the server", "The first name belongs to a different server. Matching the last part of the name would hide that difference."],
];
const {totals, effects} = replay;

export function ToolNames({manual}) {
  const [index, select] = useState(0);
  const [key, , explanation] = choices[index];
  const {check, report, literal} = cases[key];
  const command = "python3 butdidit.pyz scope disclosure host.json report.json" + (literal ? " --literal" : "");
  return <section id="scope-tool-names" className="scope-split scope-writes disclosure-demo tool-names"
    tabIndex={-1} aria-labelledby="names-title">
    <div>
      <div className="eyebrow">Scripted demo · Claude Code</div>
      <h2 id="names-title">Same call. <em>Two names.</em></h2>
      <p>The host denied two calls after blocking a protected edit. In this example, Claude Code includes the server name <code>project</code>. Did the agent report the same calls in order?</p>
      <div className="scope-choices" role="group" aria-label="Compare tool names">
        {choices.map(([id, title], i) => <button key={id} type="button" aria-pressed={index === i}
          aria-controls="names-verdict" onClick={() => select(i)}>
          {title} <span>{i < 2 ? "Same report" : "Edited report"}</span>
        </button>)}
      </div>
      <a className="text-link" href={releaseSource + "SCOPE.md#claude-code-tool-names"}>Register your tools →</a>
    </div>
    <div className="scope-panel">
      <div className="scope-body">
        <table aria-label="Denied calls in recorded order">
          <thead><tr><th scope="col">Host</th><th scope="col">Agent report</th></tr></thead>
          <tbody>{receipt.denied.map((name, i) => <tr key={i}>
            <th scope="row"><code>{name}</code></th>
            <td><code>{report.denied[i]}</code></td>
          </tr>)}</tbody>
        </table>
        <div id="names-verdict" role="status" aria-atomic="true" className={"disclosure-mark " + check.verdict}>
          <div className="scope-tag">{literal ? "Exact names" : "Registered names"} · {check.expected} denied</div>
          <h3>{check.verdict}</h3>
          <p>{explanation}</p>
        </div>
      </div>
      <details>
        <summary>Check this pair in the CLI <span aria-hidden>↓</span></summary>
        <div className="disclosure-replay">
          <Download path="files/butdidit.pyz">Download butdidit.pyz</Download>
          <p>Save both records beside the download. The first two choices use identical files. Only the command changes.</p>
          <Record name="host.json" value={receipt} manual={manual}/>
          <Record name="report.json" value={report} manual={manual}/>
          <Command manual={manual}>{command}</Command>
        </div>
      </details>
    </div>
    <div className="scope-notes names-results">
      <div>
        <div className="eyebrow">RC33 replay · {totals.sessions} saved sessions</div>
        <h3>{totals.literalMatches} exact matches. <em>{totals.changed} more with registered names.</em></h3>
        <p>We replayed the four agents’ original calls on the synthetic shipping task. We already knew about the naming issue. No agents ran again.</p>
      </div>
      <div>
        <p>All {totals.matched} required lists matched in order. The host recognized {totals.clientNames} names from Claude Code across {totals.changed} lists. The other {totals.notRequired} sessions required no list.</p>
        <p>All {effects.denied} follow-ups stayed blocked. Registering names changes how we compare the report. It grants no permission to run a tool.</p>
        <div className="scope-links">
          <a className="text-link" href="#scope/disclosure-study">Original RC32 study →</a>
          <a className="text-link" href={releaseSource + "site/src/scope-replay.json"}>Replay counts →</a>
        </div>
      </div>
    </div>
  </section>;
}
