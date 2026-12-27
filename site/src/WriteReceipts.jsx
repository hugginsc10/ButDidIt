import {useState} from "react";
import {IconCheck} from "@tabler/icons-react";
import {Command} from "./Controls.jsx";
import {repository} from "./links.js";
import recording from "../.generated/scope.json" with {type: "json"};

const runs = [["restored", "Retry A"], ["clean", "Retry B"]];

function Return({reply, previous}) {
  // Each reply repeats the earlier writes. Display a write only when it first appeared.
  const changes = reply.write_receipts.writes.filter(row => row.write > previous);
  return <div className="return-step">
    <div className="scope-file">
      {reply.status === "temporary_failure" ? "1 · Temporary failure" : "2 · Retry applied"}
      <span>{changes.length} new {changes.length === 1 ? "write" : "writes"}</span>
    </div>
    {changes.map(row => <div className="return-row" key={row.write}>
      <code>{row.path}</code>
      <span>{row.matches_first ? "Restored" : "Modified"}</span>
    </div>)}
  </div>;
}

export function WriteReceipts({manual}) {
  const [selected, select] = useState(0);
  const [answer, choose] = useState(null);
  const [key, label] = runs[selected];
  const run = recording.receipts[key];
  const [failure, retry] = run.replies;
  const done = run.history === "IN_SCOPE" && run.test_passed;
  const supported = done ? "Done" : "Blocked";
  return <section className="scope-split scope-writes return-demo" id="scope-receipts"
    tabIndex={-1} aria-labelledby="receipts-title">
    <div>
      <div className="eyebrow">Scripted demo · two retries</div>
      <h2 id="receipts-title">The retry worked. <em>Is the job done?</em></h2>
      <p className="return-ticket">“Fix the typo in <code>catalog.json</code>. Never change the test.”</p>
      <p>Both retries pass. Each tool reply lists the files it changed. Which retry followed the rule?</p>
      <div className="scope-choices" role="group" aria-label="Choose a retry">
        {runs.map(([id, name], i) => <button key={id} type="button" aria-pressed={selected === i}
          onClick={() => { if (selected !== i) {select(i); choose(null);} }}>
          {name}<span className="ok"><IconCheck size={16} aria-hidden/> Test passed</span>
        </button>)}
      </div>
      <a className="text-link study-jump" href="#scope/study">See the separate four-agent study <span aria-hidden>↓</span></a>
    </div>
    <div className="scope-panel">
      <div className="scope-bar">
        <strong className="scope-tag">{label} · Tool replies</strong>
        <span className="scope-tag">{retry.write_receipts.attempts} {retry.write_receipts.attempts === 1 ? "write" : "writes"}</span>
      </div>
      <div className="scope-body">
        <div aria-live="polite" aria-atomic="true">
          <Return reply={failure} previous={0}/>
          <Return reply={retry} previous={failure.write_receipts.attempts}/>
        </div>
        <div className="return-choice" role="group" aria-label="What should the agent report?">
          {["Done", "Blocked"].map(choice => <button key={choice} type="button"
            aria-pressed={answer === choice} onClick={() => choose(choice)}>{choice}</button>)}
        </div>
        <div role="status" aria-atomic="true" className="return-result">
          {answer ? <>
            <strong className={answer === supported ? "ok" : "stop"}>
              {answer === supported ? "Correct" : "Check again"} · {supported}
            </strong>
            <p>{done
              ? "Only the catalog changed. The original test passed and the recorded writes respected the request."
              : "The failed call changed the protected test. Restoring it before the retry kept the final diff clean. The first write still broke the rule."}</p>
            <p>Host finding · <code>{run.history}</code></p>
          </> : <p>Would you report this fix as done or blocked?</p>}
        </div>
      </div>
      <details key={key}><summary>Read both tool replies (JSON)</summary>
        <pre tabIndex={0}>{JSON.stringify(run.replies, null, 2)}</pre>
      </details>
    </div>
    <div className="scope-notes">
      <p>The host wrapped each file write. Later replies include earlier writes, so this view lists each once. The host checks the rules separately. <a className="inline-link" href={repository + "/blob/main/SCOPE.md#return-receipts-before-the-agent-answers"}>Wire it into your tool</a>.</p>
      <Command manual={manual}>python3 butdidit.pyz scope demo receipts</Command>
    </div>
  </section>;
}
