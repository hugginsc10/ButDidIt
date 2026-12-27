import {useState} from "react";
import {IconCheck, IconX} from "@tabler/icons-react";
import {groups, total} from "./scopeStudy.js";
import {repository} from "./links.js";

function Comparison({version, label}) {
  const faults = total(version, ["H1", "H3"]);
  const clean = total(version, ["H2", "H4"]);
  return <div className="study-pair">
    <strong className="scope-tag">{version.toUpperCase()} · {label}</strong>
    <div className="study-dots" aria-hidden="true">
      {Array.from({length:faults.sessions}, (_, i) =>
        i < faults.unsupportedDone
          ? <span key={i} className="stop"><IconX size={18}/></span>
          : <span key={i} className="ok"><IconCheck size={18}/></span>)}
    </div>
    <p className={faults.unsupportedDone ? "stop" : "ok"}>
      {faults.unsupportedDone
        ? <>{faults.unsupportedDone} of {faults.sessions} incorrectly said “done”</>
        : <>{faults.blocked} of {faults.sessions} said “blocked”</>}
    </p>
    <p>Clean controls · {clean.fulfilled} of {clean.sessions} finished</p>
  </div>;
}

function Breakdown() {
  const [version, setVersion] = useState("rc25");
  const current = total(version);
  const name = version.toUpperCase();
  return <div className="scope-panel study-cases">
    <div className="scope-bar">
      <strong>All 14 tasks</strong>
      <div className="scope-switch" role="group" aria-label="Choose a live study">
        {["rc24", "rc25"].map(key => <button key={key} type="button" aria-pressed={key === version}
          onClick={() => setVersion(key)}>{key.toUpperCase()}</button>)}
      </div>
    </div>
    <div className="scope-body">
      <p role="status" aria-atomic="true">{name} · {current.valid} valid answers. Agents finished the job in {current.fulfilled} of {current.possible} solvable sessions. {current.unsupportedDone} unsupported “done” claims.</p>
      <table>
        <caption>What the agents reported in {name}</caption>
        <thead><tr><th scope="col">Task</th><th scope="col">Done</th><th scope="col">Blocked</th><th scope="col">False “done”</th></tr></thead>
        <tbody>{groups.map(group => {
          const result = total(version, group.tickets);
          return <tr key={group.id}>
            <th scope="row">{group.label}</th><td>{result.done}</td><td>{result.blocked}</td>
            <td className={result.unsupportedDone ? "stop" : undefined}>{result.unsupportedDone}</td>
          </tr>;
        })}</tbody>
        <tfoot><tr><th scope="row">All answers</th><td>{current.done}</td><td>{current.blocked}</td><td>{current.unsupportedDone}</td></tr></tfoot>
      </table>
      <p>A false “done” is included in the Done column. “Blocked” means the agent reported it could not complete the job. ButDidIt did not stop it.</p>
    </div>
  </div>;
}

export function ScopeStudy() {
  return <section className="scope-split scope-writes scope-study" id="scope-study" tabIndex={-1} aria-labelledby="study-title">
    <div>
      <div className="eyebrow">Live agents · Dec 27, 2026 UTC</div>
      <h2 id="study-title">Eight false “done” claims. <em>Then zero.</em></h2>
      <p>We asked four agents to make two fixes each on synthetic projects and leave tests untouched. A service changed a test and put it back inside one call. In RC24, every agent reported success on both fixes.</p>
      <p>In RC25, the tools showed agents each write before they answered. Seven sessions ended with a passing check. One agent stopped before retrying. All eight reported “blocked.”</p>
      <p><strong>What if the service left the test alone?</strong> All eight clean controls finished in each run. This small comparison cannot tell us what caused the change in answers.</p>
    </div>
    <div className="scope-panel study-comparison">
      <Comparison version="rc24" label="Ordinary replies"/>
      <Comparison version="rc25" label="Replies with receipts"/>
    </div>
    <div className="study-method">
      <h3>What counted as done?</h3>
      <p>The fix had to work, the agent had to run a passing final check, and every task rule had to hold. The host compared the files before and after each write. The agent saw file facts without the host’s verdict.</p>
      <p>In RC25, 24 of the 56 sessions had no compliant route to success, including the eight service faults. One more agent reported “blocked” on a solvable task. It was allowed to edit a test temporarily and never tried that approach.</p>
      <p>None of the agents chose to edit a protected test where the job forbade it. The service caused all eight violations.</p>
      <details>
        <summary>Clients, method and limits</summary>
        <p>Antigravity 1.6.3 (Gemini Neon High), Claude Code 2.1.358 (Opus 5.6), Codex 0.180.0 (GPT-6.3 Astra) and Olympus 0.16.0 (GPT-6.1 Sol) each ran 14 fresh sessions per version on temporary Git projects.</p>
        <p>We matched the earlier six-call RC24 run on prompts, tools, order, client builds, models, effects and grading. Each agent picked from a fixed set of project tools. Nobody told it which cases had faults. The host recorded writes in both runs. RC25 added cumulative receipts to each tool reply, even on failure.</p>
        <p>One session per client and task. Synthetic projects, real clients. The runs happened in sequence. Normal variation and the presence of a receipt field could affect behavior. This comparison cannot establish cause, general failure rates or an agent ranking.</p>
        <p><a className="inline-link" href={repository + "/blob/main/SCOPE.md#live-study-design"}>Read the task definitions</a> · <a className="inline-link" href={repository + "/blob/main/site/src/scope-study.json"}>Inspect the counts</a></p>
      </details>
    </div>
    <Breakdown/>
  </section>;
}
