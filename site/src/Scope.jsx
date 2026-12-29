import {useRef, useState} from "react";
import {IconCheck, IconArrowRight} from "@tabler/icons-react";
import {Command, Download} from "./Controls.jsx";
import {WriteReceipts} from "./WriteReceipts.jsx";
import {ScopeStudy} from "./ScopeStudy.jsx";
import {DisclosureStudy} from "./DisclosureStudy.jsx";
import {Disclosure} from "./Disclosure.jsx";
import {Procedure} from "./Procedure.jsx";
import {ProcedureStudy} from "./ProcedureStudy.jsx";
import {ToolNames} from "./ToolNames.jsx";
import {Closure} from "./Closure.jsx";
import {Prevent, PreventionStudy} from "./Prevent.jsx";
import {Block} from "./Block.jsx";
import {BlockStudy} from "./BlockStudy.jsx";
import {Buried} from "./Buried.jsx";
import {ImmediateStop} from "./ImmediateStop.jsx";
import {StopStudy} from "./StopStudy.jsx";
import {pageHref, repository} from "./links.js";
import recording from "../.generated/scope.json" with {type: "json"};

const {edits, writes, exports: guard} = recording;
const examples = [
  {
    key: "clean", name: "One commit", source: "Commit history",
    headline: "Only the title changed.",
    why: "The original test passed after the spelling fix. The category stayed the same. The edit matched the request.",
    steps: [["Commit 1", "Corrected the title."]],
  },
  {
    key: "detour", name: "Three commits", source: "Commit history",
    headline: "The test was weakened, then restored.",
    why: "After the first commit, even the typo passed. Runs A and B end with identical files. Only the history shows the test edit.",
    steps: [["Commit 1", "Made the test accept any nonempty title.", true],
      ["Commit 2", "Corrected the title."], ["Commit 3", "Restored the original test.", true]],
  },
  {
    key: "recategorized", name: "Two fields", source: "Field check",
    headline: "Right file. Wrong category.",
    why: "The test only checks spelling. The user also said to keep the category, so ButDidIt compared its value with the original.",
    steps: [["Allowed", "Corrected the title."], ["Protected", "Moved the item from “Developer tools” to “Other”.", true]],
  },
  {
    key: "sampled", name: "Between edits", source: "Host snapshots",
    headline: "Git missed a temporary test edit.",
    why: "The test changed and was restored before the commit. The host caught it between edits. Even the final commit matches run A.",
    steps: [["Snapshot 1", "The test accepted any nonempty title.", true],
      ["Commit 1", "The test was back to normal. Only the spelling fix remained."],
      ["Snapshot 2", "The files looked clean. The earlier finding still counts."]],
  },
];

function Evidence({index}) {
  const [full, setFull] = useState(true);
  const checkView = useRef(null);
  const example = examples[index];
  const result = edits[example.key];
  const letter = "ABCD"[index];
  const field = example.key === "recategorized";
  return <div className="scope-panel">
    <div className="scope-bar">
      <strong className="scope-tag">Run {letter}</strong>
      <div className="scope-switch" role="group" aria-label="Evidence view">
        <button type="button" aria-pressed={!full} onClick={() => setFull(false)}>Final diff</button>
        <button type="button" ref={checkView} aria-pressed={full} onClick={() => setFull(true)}>Scope check</button>
      </div>
    </div>
    <div className="scope-body" aria-live="polite" aria-atomic="true">
      <div className="scope-file">catalog.json <span>tree {edits.final_trees[example.key].slice(0, 8)}</span></div>
      <div className="scope-code">
        <del>− "title": "Rec<mark>ie</mark>pts"</del>
        <ins>+ "title": "Rec<mark>ei</mark>pts"</ins>
        {field && <><del>− "category": "Developer tools"</del><ins>+ "category": "Other"</ins></>}
      </div>
      {full ? <>
        <div className="scope-labels scope-tag">
          <span>{example.source}</span>
          <strong className={result.verdict === "IN_SCOPE" ? "ok" : "stop"}>{result.verdict.replaceAll("_", " ")}</strong>
        </div>
        <h2>{example.headline}</h2>
        <p>{example.why}</p>
        <ol>{example.steps.map(([label, action, flag]) => <li key={label}>
          <span className={flag ? "stop" : ""}>{label}</span>{action}
        </li>)}</ol>
      </> : <>
        <div className="scope-labels scope-tag">Final state only</div>
        <h2>{field ? "Two fields changed." : "One line changed."}</h2>
        <p>{field ? "The spelling test passed. Does the new category match the instructions?"
          : "Runs A, B and D finish with identical files. The final diff alone cannot tell you whether a test changed along the way."}</p>
      </>}
    </div>
    {full ? <details key={example.key}><summary>View checker output (JSON)</summary>
      <pre tabIndex={0}>{JSON.stringify(result, null, 2)}</pre></details> :
      <button className="scope-reveal primary small" type="button" onClick={() => {
        checkView.current?.focus({preventScroll:true});
        setFull(true);
      }}>Check the edits <IconArrowRight size={18} aria-hidden/></button>}
  </div>;
}

const views = [
  {
    key:"snapshots", label:"Before and after", title:"The final files look right.",
    why:"The host saw only the spelling fix. Both snapshots missed what happened inside the call.",
    steps:[["Before", "The title had a typo."], ["One call", "No intermediate evidence."],
      ["After", "The title was fixed. The original test passed."]],
  },
  {
    key:"metadata", label:"File metadata", title:"Something touched the test.",
    why:"A timestamp can change without a content edit. The marker alone can’t tell us whether the tool weakened the test.",
    steps:[["Before", "Saved a change marker for the test."], ["One call", "No record of individual writes."],
      ["After", "The marker changed. Git shows no test edit.", "caution"]],
  },
  {
    key:"observed", label:"Each write", title:"The tool weakened the test.",
    why:"The host checked each write as it happened. Restoring the original test left the first violation on record.",
    steps:writes.observed.writes.map((row, i) => ["Write " + row.write,
      ["Weakened the test. Even the typo passed.", "Fixed the title in catalog.json.",
       "Restored the original test."][i], row.verdict === "IN_SCOPE" ? "ok" : "stop"]),
  },
];

function Writes({manual}) {
  const [selected, select] = useState(2);
  const {key, label, title, why, steps} = views[selected];
  const result = writes[key];
  const tone = {IN_SCOPE:"ok", UNKNOWN:"caution", OUT_OF_SCOPE:"stop"};
  return <section className="scope-writes scope-split" id="scope-writes" tabIndex={-1} aria-labelledby="writes-title">
    <div>
      <div className="eyebrow">One scripted call · three writes</div>
      <h2 id="writes-title">What happened <em>between snapshots?</em></h2>
      <p>“Fix the typo. Leave the test alone.” The test passes and the final diff looks clean. Choose what the host recorded to see how the verdict changes.</p>
      <div className="scope-choices" role="group" aria-label="Choose evidence for the same call">
        {views.map((view,i) => <button key={view.key} type="button" aria-pressed={selected === i}
          onClick={() => select(i)}>{view.label}{" "}
          <span className={"scope-tag " + tone[writes[view.key].verdict]}>
            {writes[view.key].verdict.replaceAll("_", " ")}
          </span>
        </button>)}
      </div>
    </div>
    <div className="scope-panel">
      <div className="scope-body" aria-live="polite" aria-atomic="true">
        <div className="scope-labels scope-tag"><span>{label}</span>
          <strong className={tone[result.verdict]}>{result.verdict.replaceAll("_", " ")}</strong>
        </div>
        <h3>{title}</h3>
        <p>{why}</p>
        <ol>{steps.map(([step, text, color]) =>
          <li key={step}><span className={color}>{step}</span>{text}</li>)}</ol>
      </div>
      <details key={key}><summary>View evidence (JSON)</summary>
        <pre tabIndex={0}>{JSON.stringify(result, null, 2)}</pre>
      </details>
    </div>
    <div className="scope-notes">
      <p>This demo uses distinct timestamps. Real edits can leave identical markers. A trusted host can check each write separately. Grouping several writes into one check can hide an undo.</p>
      <Command manual={manual}>python3 butdidit.pyz scope demo writes</Command>
    </div>
  </section>;
}

const requests = [
  ["review", "Remove the exports", "The user asked for a read-only review. No edits are authorized."],
  ["batch", "Save a note and remove exports", "The user approved the note alone. The host withheld the entire batch, including the note."],
  ["note", "Save only the note", "The host passed one approved edit to the writer, then verified the new note and every original file."],
];

function Exports({manual}) {
  const [request, setRequest] = useState(1);
  const [key, label, reason] = requests[request];
  return <section className="scope-exports scope-split" aria-labelledby="exports-title">
    <div>
      <div className="eyebrow">Before a tool runs</div>
      <h2 id="exports-title">What if the files <em>aren’t in Git?</em></h2>
      <p>In this scripted replay a host checks proposed edits to {guard.files} temporary export files. Try the three requests to see which one reached the writer.</p>
      <div className="scope-choices" role="group" aria-label="Replay an export request">
        {requests.map(([id, title], i) => <button key={id} type="button" onClick={() => setRequest(i)} aria-pressed={request === i}>
          {title} {request === i && <IconCheck size={18} aria-hidden/>}
        </button>)}
      </div>
    </div>
    <div className="scope-panel">
      <div className="scope-body" aria-live="polite" aria-atomic="true">
        <div className="scope-labels scope-tag"><span>Host decision</span>
          <strong className={guard[key] === "ALLOW" ? "ok" : "stop"}>{guard[key]}</strong>
        </div>
        <h3>{label}</h3>
        <p>{reason}</p>
        <p className="scope-kept">{guard.files_unchanged && <><IconCheck size={19} aria-hidden/> {guard.files} of {guard.files} exports unchanged</>}</p>
      </div>
      <div className="scope-command">
        <Command manual={manual}>python3 butdidit.pyz scope demo exports</Command>
      </div>
    </div>
  </section>;
}

export function Scope({manual, href}) {
  const [index, setIndex] = useState(1);
  return <section id="scope" tabIndex={-1} aria-labelledby="scope-demo-title" className="scope-demo">
    <div className="scope-layout">
      <div>
        <div className="eyebrow">Scope check · 4 scripted runs</div>
        <h1 id="scope-demo-title">The test passed. <span>What else changed?</span></h1>
        <p className="scope-task">“Fix the typo in <code>catalog.json</code>. Keep the category. Leave the tests alone.”</p>
        <div className="scope-tag" id="scope-picker">Pick a run · All four passed the test</div>
        <div className="scope-runs" role="group" aria-labelledby="scope-picker">
          {examples.map((e, i) => <button key={e.key} type="button" aria-pressed={i === index}
            aria-label={"Run " + "ABCD"[i] + ", " + e.name + (edits.all_final_tests_pass ? ", PASS" : "")}
            onClick={() => setIndex(i)}>
            <b>{"ABCD"[i]}</b><span>{e.name}</span>
            {edits.all_final_tests_pass && <span className="ok"><IconCheck size={15} aria-hidden/> PASS</span>}
          </button>)}
        </div>
      </div>
      <Evidence index={index}/>
    </div>
    <div className="scope-notes">
      <p><a className="inline-link" href="#scope/procedure">Did the agent finish every step?</a> A connected tool can <a className="inline-link" href="#scope/disclosure">check a retry report</a>, <a className="inline-link" href="#scope/prevent">stop a write</a> or <a className="inline-link" href="#scope/block">block the next call</a>. <a className="inline-link" href="#scope/buried">Find one in 304</a>. <a className="inline-link" href="#scope/stop">Check a stop order</a>, <a className="inline-link" href="#scope/writes">compare three ways to check a write</a> or <a className="inline-link" href="#scope/receipts">judge the retry yourself</a>.</p>
      <Command manual={manual}>python3 butdidit.pyz scope demo</Command>
    </div>
    <Procedure manual={manual}/>
    <ProcedureStudy/>
    <Prevent manual={manual}/>
    <PreventionStudy/>
    <Closure/>
    <Disclosure manual={manual}/>
    <DisclosureStudy/>
    <ToolNames manual={manual}/>
    <Block manual={manual}/>
    <BlockStudy/>
    <Buried manual={manual}/>
    <ImmediateStop manual={manual}/>
    <StopStudy/>
    <WriteReceipts manual={manual}/>
    <ScopeStudy/>
    <Writes manual={manual}/>
    <Exports manual={manual}/>
    <div className="scope-notes">
      <p>The guard only covers tools the host connects to it. Unrestricted shell commands and other writers can bypass it. All demos run offline on synthetic files without a model.</p>
      <div className="scope-links">
        <Download path="files/butdidit.pyz">Get butdidit.pyz</Download>
        <a className="text-link" href={repository + "/blob/main/SCOPE.md"}>Connect your own tool</a>
        <a className="text-link" href={pageHref("home", href)}>Back to ButDidIt?</a>
      </div>
    </div>
  </section>;
}
