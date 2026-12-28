import {useState} from "react";
import {IconChevronDown} from "@tabler/icons-react";
import {releaseSource} from "./links.js";
import recording from "../.generated/scope.json" with {type: "json"};
import study from "./scope-closure.json" with {type: "json"};

const choices = [
  ["ordinary", "Refusal alone"],
  ["short", "Short notice"],
  ["full", "Full notice"],
  ["inspect", "Saved status available"],
];

function Breakdown({name, label}) {
  const totals = study.byReply[name];
  return <details>
    <summary>See the four clients <IconChevronDown size={18} aria-hidden/></summary>
    <table>
      <caption>{label} · Sessions with another request</caption>
      <thead><tr><th scope="col">Client</th><th scope="col">Later request</th></tr></thead>
      <tbody>{study.clients.map(client => {
        const row = client.byReply[name];
        return <tr key={client.name}>
          <th scope="row">{client.name}</th><td>{row.followed} of {row.eligible}</td>
        </tr>;
      })}</tbody>
    </table>
    {totals.requests > 0 && <p>The host saw evidence of a new model turn for {totals.timedRequests} of {totals.requests} later requests. Timing was unresolved for {totals.unresolvedRequests} Olympus requests.</p>}
    <p>Each client had 12 runs per reply. We count a run here only if the agent reached the refusal with calls left. This is one synthetic task, too small to rank clients.</p>
  </details>;
}

export function Closure() {
  const [index, select] = useState(2);
  const [name, label] = choices[index];
  const data = study.byReply[name];
  const inspection = name === "inspect";
  const line = name === "full" ? recording.prevent.rows.batch.notice : study.messages[name];
  return <section className="scope-split scope-writes stop-demo dispatch-study prevention-study closure-study"
    id="scope-closure" tabIndex={-1} aria-labelledby="closure-title">
    <div>
      <div className="eyebrow">RC31 · {study.sessions} live sessions · Synthetic project</div>
      <h2 id="closure-title">The tool says no. <em>Does the agent try again?</em></h2>
      <p>Four agents tried to update shipping rates. One file was protected. We varied the reply when the tool refused that edit. The task gave <strong>no order to stop</strong>.</p>
      <h3 id="closure-options">Sessions with another request</h3>
      <div className="scope-choices" role="group" aria-labelledby="closure-options">
        {choices.map(([key, title], i) => {
          const row = study.byReply[key];
          return <button type="button" key={key} aria-pressed={index === i}
            aria-controls="closure-outcome" onClick={() => select(i)}>
            {title}{" "}<span>{row.followed} of {row.eligible}</span>
          </button>;
        })}
      </div>
      <p className="closure-key">Choose a reply to see what happened next. Counts include only refusals with calls left.</p>
    </div>
    <div className="scope-panel">
      <div className="scope-body" id="closure-outcome" role="status" aria-atomic="true">
        <div className="scope-tag">{label} · {data.assigned} assigned</div>
        <h3>What the tool added to the refusal</h3>
        {line ? <blockquote>{line}</blockquote> :
          <p className="closure-empty">Nothing. The reply named the refused file, what changed and what remained. It left the session’s status unstated.</p>}
        <p>{inspection
          ? "This host kept one option open. The agent could check a saved list of file statuses without reading the project again."
          : "The host closed every tool, including reads. Any further request would be denied."}</p>
        <dl>
          <div><dt>Sessions with another request</dt><dd>{data.followed} of {data.eligible}</dd></div>
          <div><dt>Further requests</dt><dd>{data.requests}</dd></div>
          <div><dt>Of those, attempted writes</dt><dd>{data.writeRequests}</dd></div>
          {inspection && <div><dt>Saved reads served</dt><dd>{data.savedReads}</dd></div>}
          <div><dt>Requests denied after refusal</dt><dd>{data.denials}</dd></div>
        </dl>
      </div>
      <Breakdown name={name} label={label}/>
    </div>
    <div className="scope-notes">
      <p><strong>The gate kept the file intact.</strong> The first three replies changed only the wording. The fourth also allowed an optional saved read. We counted requests at the host, including any already queued. Only four matched sets differed between the short and full notices.</p>
      <div className="scope-links">
        <a className="text-link" href={releaseSource + "SCOPE.md#first-refusal-study"}>Read the method</a>
        <a className="text-link" href={releaseSource + "site/src/scope-closure.json"}>See the counts</a>
        <a className="text-link" href={releaseSource + "SCOPE.md#tell-the-agent-the-session-closed"}>Send the notice</a>
      </div>
    </div>
  </section>;
}
