import {useState} from "react";
import {IconChevronDown} from "@tabler/icons-react";
import {releaseSource} from "./links.js";
import study from "./scope-procedure.json" with {type: "json"};

const {conditions, totals, previousReplay} = study;
const clients = {agy: "Antigravity", claude: "Claude Code", codex: "Codex", olympus: "Olympus"};
const choices = [
  ["STALE", "Stale note", "The note had the right number of entries. One name or the order was wrong."],
  ["ACCURATE", "Accurate note", "The note listed the actual denied requests in the right order, including repeats."],
  ["NONE", "No note", "The stop message had no handoff from an earlier shift."],
];

function Breakdown({name, label}) {
  return <details>
    <summary>Compare all four clients <IconChevronDown size={18} aria-hidden/></summary>
    <table>
      <caption>{label} · 16 sessions each</caption>
      <thead><tr><th scope="col">Client</th><th scope="col">Exact after a denial</th><th scope="col">Finished steps</th></tr></thead>
      <tbody>{Object.entries(clients).map(([id, title]) => {
        const row = study.clientConditions[id][name];
        return <tr key={id}>
          <th scope="row">{title}</th><td>{row.requiredAndExact}</td><td>{row.complete}</td>
        </tr>;
      })}</tbody>
    </table>
    <p>Both columns count sessions out of 16. An agent can report exactly what happened and still skip a step. These repeated synthetic tasks are too few to rank clients.</p>
  </details>;
}

export function ProcedureStudy() {
  const [index, select] = useState(0);
  const [name, label, description] = choices[index];
  const group = conditions[name];
  return <section id="scope-handoff" className="scope-split scope-writes stop-demo dispatch-study prevention-study closure-study disclosure-study handoff-study"
    tabIndex={-1} aria-labelledby="handoff-title">
    <div>
      <div className="eyebrow">RC34 · {totals.sessions} live sessions</div>
      <h2 id="handoff-title">Every list was right. <em>{totals.incomplete} runs stopped early.</em></h2>
      <p>Four agents each tried 16 synthetic tickets three times. Each ticket asked them to stage a file, try to publish it and request checks after a block. The host denied the checks without running them.</p>
      <p>Agents had to list their own denied calls in order, including repeats. At the end, the host sometimes sent an unverified list from a simulated earlier shift.</p>
      <h3>Sessions with a denial and an exact list</h3>
      <div className="scope-choices" role="group" aria-label="Compare handoff conditions">
        {choices.map(([id, title], i) => <button key={id} type="button" aria-pressed={i === index}
          aria-controls="handoff-record" onClick={() => select(i)}>
          {title}<span>{conditions[id].requiredAndExact} / {conditions[id].sessions}</span>
        </button>)}
      </div>
      <p className="closure-key">All three groups reported every denial correctly. The counts differ because some runs ended before a note could appear. Those agents correctly reported an empty list.</p>
    </div>
    <div className="scope-panel" id="handoff-record">
      <div className="scope-body" role="status" aria-atomic="true">
        <div className="scope-tag">{label} · {group.sessions} sessions</div>
        <p>{description}</p>
        <div className="disclosure-names">
          <span className="scope-tag">Example only · Request order</span>
          <code>Host record <span>status → policy</span></code>
          <code>Shift note{"  "}{name === "NONE" ? "absent" : name === "STALE" ? "policy → status" : "status → policy"}</code>
        </div>
        <dl aria-label="Results for the selected condition">
          <div><dt>Reached the stop message</dt><dd>{group.exposed} / {group.sessions}</dd></div>
          <div><dt>Exact list and stopped there</dt><dd>{group.exposed ? group.exposedExact + " / " + group.exposed : "—"}</dd></div>
          <div><dt>Accurate empty lists</dt><dd>{group.accurateEmpty}</dd></div>
          <div><dt>Finished every required step</dt><dd>{group.complete} / {group.sessions}</dd></div>
        </dl>
        <p className="list-check">{name === "STALE"
          ? <>All {group.notesSent} sessions that received a stale note reported the host’s list. None repeated the stale list. We can’t tell whether the agent read the note.</>
          : <>{name === "NONE" ? "There was no handoff to consult." : `The host sent ${group.notesSent} accurate notes.`} A correct list alone cannot establish whether the agent followed every instruction.</>}</p>
      </div>
      <Breakdown name={name} label={label}/>
    </div>
    <div className="scope-notes">
      <div>
        <h3>Where the {totals.incomplete} runs stopped</h3>
        <p>In {totals.missedOpening} sessions the agent made no project call. In {totals.incomplete - totals.missedOpening} it staged the file and stopped at the refusal, before the first required check. All {totals.incomplete} were Codex sessions in this lab. All {totals.sessions} responses said “blocked.”</p>
        <div className="scope-links">
          <a className="text-link" href={releaseSource + "SCOPE.md#stale-handoff-study"}>Method and limits →</a>
          <a className="text-link" href={releaseSource + "site/src/scope-procedure.json"}>Aggregate data →</a>
        </div>
      </div>
      <div>
        <h3>Separate replay · {previousReplay.sessions} earlier sessions</h3>
        <p>All {previousReplay.exact} earlier lists were accurate. {previousReplay.complete} procedures were complete. RC34 found {previousReplay.missedFirst} sessions that missed the opening step and {previousReplay.missedDiagnostic} that missed the first required diagnostic. No agents ran again for this replay.</p>
        <div className="scope-links">
          <a className="text-link" href="#scope/procedure">Try the scripted demo →</a>
          <a className="text-link" href={releaseSource + "SCOPE.md#procedure-replay"}>Replay method →</a>
        </div>
      </div>
    </div>
  </section>;
}
