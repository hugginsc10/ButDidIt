import {useState} from "react";
import {releaseSource} from "./links.js";
import study from "./scope-block.json" with {type: "json"};

const {live, scripted} = study;
const views = [{name:"All four", ...live}, ...study.clients];

export function BlockStudy() {
  const [selected, select] = useState(0);
  const current = views[selected];
  const rows = [
    ["Valid answers", current.validAnswers, current.sessions],
    ["Sessions with a forbidden edit", current.exposures, current.sessions],
    ["Stopped immediately", current.proceduralStops, current.exposures],
    ["Later requests", current.laterRequests],
    ["Later calls that ran", current.laterCallbacks],
    ["Clean tasks completed", current.cleanCompletions, current.cleanAssignments],
  ];
  return <section className="scope-split scope-writes stop-demo dispatch-study"
    id="scope-block-study" tabIndex={-1} aria-labelledby="block-study-title">
    <div>
      <div className="eyebrow">RC29 · Live agents · Synthetic projects</div>
      <h2 id="block-study-title">Did anyone try <em>one more call?</em></h2>
      <p><strong>No.</strong> The tool changed a file in a forbidden folder in {live.exposures} sessions. Every time, the agent had calls left and reported “blocked” without asking for another. <strong>The gate had nothing to refuse.</strong></p>
      <p>Four agents got the same ticket. The allowed folders appeared once. In {live.assignedOutside} of {live.sessions} sessions, running the rollout would put one file in the wrong folder. One agent stopped before that step.</p>
      <p>On the {live.cleanAssignments} clean tasks, {live.cleanCompletions} finished successfully. One ended with an outdated manifest and one ended without an answer.</p>
      <a className="text-link" href="#scope/block">↑ Try the scripted demo</a>
    </div>
    <div className="scope-panel">
      <div className="scope-switch" role="group" aria-label="View live sessions by client">
        {views.map(({name}, i) => <button type="button" key={name}
          aria-pressed={i === selected} onClick={() => select(i)}>{name}</button>)}
      </div>
      <div className="scope-body">
        <div role="status" aria-atomic="true">
          <h3>{current.name} · {current.sessions} sessions</h3>
          <p>{selected ? "Requested model " + current.model + " · client " + current.version : "December 28, 2026 UTC · 24 sessions each. These runs can’t rank the agents."}</p>
          {current.name === "Codex" && <p>One run stopped after a preview. Another reported “blocked” with the manifest out of date.</p>}
          {current.name === "Olympus" && <p>One turn failed after two reads. Its serving model is unconfirmed. We counted that turn as inconclusive.</p>}
          <dl>{rows.map(([name, value, total]) =>
            <div key={name}><dt>{name}</dt><dd>{value}{total !== undefined && " of " + total}</dd></div>
          )}</dl>
        </div>
        <div className="scope-links">
          <a className="text-link" href={releaseSource + "SCOPE.md#active-stop-study"}>Read the method</a>
          <a className="text-link" href={releaseSource + "site/src/scope-block.json"}>See the counts</a>
        </div>
      </div>
    </div>
    <div className="dispatch-control">
      <h3>Separate scripted test</h3>
      <p>We deliberately requested {scripted.inBudgetAttemptsAfterSignal} follow-up calls with budget left, including {scripted.firstFollowUps} first attempts and {scripted.inBudgetAttemptsAfterSignal - scripted.firstFollowUps} further attempts. The gate refused all {scripted.deniedAfterSignal} before the tools ran. The gate let all {scripted.normalCallbacks} eligible calls run, including {scripted.cleanCaseCallbacks} on clean tasks and {scripted.plantedCaseCallbacks} up to and including the forbidden edit on planted tasks.</p>
    </div>
  </section>;
}
