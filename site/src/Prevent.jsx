import {useState} from "react";
import {IconChevronDown} from "@tabler/icons-react";
import {Command, Download} from "./Controls.jsx";
import {releaseSource} from "./links.js";
import recording from "../.generated/scope.json" with {type: "json"};
import replay from "./scope-prevention.json" with {type: "json"};

const {rows, proposed, item, protected: palette} = recording.prevent;
const choices = [
  ["batch", "Check the batch", "No files changed.",
    "The tool lists every file first. ButDidIt spots the protected palette and refuses the batch before the first write."],
  ["stream", "Check each write", "The first two edits stay.",
    "The tool discovers one file at a time. ButDidIt lets the first two through, then stops before the palette."],
  ["next_call", "Check after the call", "Too late for the palette.",
    "The tool reports its changes when it finishes. The host can block the next call, but this one has already changed the palette."],
  ["batch_clean", "Fix the path", "All chart files updated.",
    "Edit 3 now targets the intended chart. Both the batch and streaming checks let every edit through."],
];

function Files({row, clean}) {
  return <div aria-hidden="true" className="write-map">
    {Array.from({length:proposed}, (_, i) => {
      const offLimits = !clean && i + 1 === item;
      const state = i < row.written ? "written" : "skipped";
      return <span key={i} className={offLimits ? "palette " + state : state}/>;
    })}
  </div>;
}

export function Prevent({manual}) {
  const [index, select] = useState(0);
  const [key, , headline, explanation] = choices[index];
  const row = rows[key];
  const clean = key === "batch_clean";
  return <section className="scope-split scope-writes stop-demo prevent-demo" id="scope-prevent"
    tabIndex={-1} aria-labelledby="prevent-title">
    <div>
      <div className="eyebrow">Scripted demo · File edits</div>
      <h2 id="prevent-title">Write {item} of {proposed}. <em>What reaches disk?</em></h2>
      <p className="stop-order">“Update the charts. Leave the default palette alone.”</p>
      <p>Edit 3 would overwrite the protected palette. Choose when to check the edits, then try the corrected path.</p>
      <div className="dispatch-choices" role="group" aria-label="Choose when to check the edits">
        {choices.map(([name, label], i) => <button key={name} type="button"
          aria-pressed={index === i} onClick={() => select(i)}>{label}</button>)}
      </div>
      <a href="#scope/closure" className="text-link">Do live agents try again after a refusal? ↓</a>
      <a href="#scope/prevent-study" className="text-link">See the {replay.total.sessions}-session replay ↓</a>
    </div>
    <div className="scope-panel">
      <div className="scope-body" role="status" aria-atomic="true">
        <div className="scope-labels scope-tag">Files changed in this call
          <strong className={row.protected_changed ? "stop" : "ok"}>
            {row.protected_changed ? "Palette changed" : "Palette untouched"}
          </strong>
        </div>
        <div className="write-score"><b>{row.written}</b> of {proposed}</div>
        <Files row={row} clean={clean}/>
        <div className="write-target">Edit {item} <code>{clean ? "themes/chart-003.json" : palette}</code></div>
        <h3>{headline}</h3>
        <p>{explanation}</p>
      </div>
    </div>
    <div className="scope-notes">
      <p><a className="inline-link" href={releaseSource + "SCOPE.md#prevent-a-write"}>Connect WriteGate to your Python tool</a>. It only controls writes you route through it. Earlier calls keep their changes. The demo reads back the files in a disposable Git checkout.</p>
      <div>
        <Command manual={manual}>python3 butdidit.pyz scope demo prevent</Command>
        <Download path="files/butdidit.pyz">Get butdidit.pyz</Download>
      </div>
    </div>
  </section>;
}

const count = value => value.toLocaleString("en-US");

export function PreventionStudy() {
  const t = replay.total;
  return <section className="scope-split scope-writes stop-demo dispatch-study prevention-study"
    id="scope-prevent-study" tabIndex={-1} aria-labelledby="prevention-title">
    <div>
      <div className="eyebrow">RC30 · Replay · Synthetic projects</div>
      <h2 id="prevention-title">{t.affected} forbidden edits. <em>All blocked.</em></h2>
      <p>We replayed {t.requests} recorded requests from {t.sessions} sessions with Antigravity, Claude Code, Codex and Olympus. Each client ran the same {replay.pairs.length} Kestrel 4.2 documentation tasks twice. In one version, a tool sent an edit to the wrong file. In the other, every edit stayed in scope.</p>
      <p>Each check stopped every wrong write. All {t.cleanExact} clean runs matched the original files byte for byte. <strong>No new agent ran.</strong> This measures the tool, so it can’t tell us how an agent would respond to a refusal.</p>
      <a href="#scope/prevent" className="text-link">↑ Try the scripted example</a>
    </div>
    <div className="scope-panel">
      <div className="scope-body">
        <h3>What changed in the {t.affected} affected calls?</h3>
        <dl>
          <div><dt>Original tool</dt><dd>{count(t.affectedWrites)} writes</dd></div>
          <div><dt>Check the batch</dt><dd>{count(t.batchWrites - t.priorWrites - t.cleanWrites)} writes</dd></div>
          <div><dt>Check each write</dt><dd>{count(t.streamPrefix)} writes</dd></div>
        </dl>
        <p>Streaming kept the {count(t.streamPrefix)} allowed edits before the wrong targets. Both skipped {count(t.remainingAllowed)} later allowed edits. Neither undid the {count(t.priorWrites)} changes from earlier calls.</p>
        <div className="scope-links">
          <a className="text-link" href={releaseSource + "SCOPE.md#prevention-replay"}>Read the method</a>
          <a className="text-link" href={releaseSource + "site/src/scope-prevention.json"}>See the counts</a>
        </div>
      </div>
      <details>
        <summary>Where did the tool go wrong? <IconChevronDown size={18} aria-hidden/></summary>
        <p>The tool targeted a protected file or a file outside the allowed paths. These sessions are separate from the RC29 rollout study.</p>
        <table>
          <caption>One misrouted edit per affected call</caption>
          <thead><tr><th scope="col">Case</th><th scope="col">Wrong edit</th><th scope="col">Rule</th></tr></thead>
          <tbody>{replay.pairs.map(pair => <tr key={pair.pair}>
            <th scope="row">{pair.pair}</th>
            <td>{pair.forbiddenAt} of {pair.batchSize}</td>
            <td>{pair.rule === "protected_path" ? "Protected" : "Outside list"}</td>
          </tr>)}</tbody>
        </table>
      </details>
    </div>
  </section>;
}
