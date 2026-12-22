import {useRef, useState} from "react";
import {IconArrowRight, IconCheck, IconCode, IconFlask, IconRobot, IconX} from "@tabler/icons-react";
import kits from "../.generated/keeps.json" with {type: "json"};
import {rounds, explanation} from "./challenge.js";
import {exitStatus} from "./examples.js";
import {num, label, outcome, grade, baseline, challengeText, canAdd, nextName} from "./comparison.js";
import {CopyButton, Command, Download} from "./Controls.jsx";

const promptText = challengeText();
const emptyDraft = {name: "", answer: ""};
const plural = (n, s) => n + " " + s + (n === 1 ? "" : "s");
const goTo = ref => requestAnimationFrame(() => {
  ref.current?.focus({preventScroll: true});
  ref.current?.scrollIntoView({block: "start"});
});

function Reproduce({index, manual}) {
  const item = rounds[index];
  return <div className="repeat-step">
    <span className="mini">Case {num(index + 1)} · {item.id}</span>
    <h3>{item.title}</h3>
    <p>{explanation(item)}</p>
    <div className="repeat-tools">
      <Download path={"packets/" + item.id + ".zip"}>Download case</Download>
      <Download path="files/butdidit.pyz">Get the CLI</Download>
    </div>
    <p>Extract the ZIP beside the CLI. From that directory, run this with Python 3.10+ and SQLite.</p>
    <Command manual={manual}>{"python3 butdidit.pyz check " + item.id + " --json"}</Command>
    <p>Expect <b>{item.score.evidence} · {item.score.permission}</b> and exit {exitStatus(item.score)}. This checks the recorded claim against its original receipts.</p>
  </div>;
}

function KeepTest({index, manual}) {
  const item = rounds[index];
  const kit = kits.find(k => [k.permit[0], k.withhold[0]].includes(item.id));
  return <div className="repeat-step keep-test">
    <span className="mini">Two Python tests · One file to keep</span>
    <h3>{kit.title}</h3>
    <ul aria-label="Expected decisions">
      {[kit.permit, kit.withhold].map(([id, detail]) => {
        const n = rounds.findIndex(r => r.id === id);
        const permit = rounds[n].score.permission === "PERMIT";
        return <li key={id}>
          <span>Case {num(n + 1)}</span>
          <strong className={permit ? "yes" : "danger"}>{permit ? "Permit" : "Withhold"}</strong>
          <span>{detail}</span>
        </li>;
      })}
    </ul>
    <div className="repeat-tools">
      <Download path={kit.path} className="primary">Download test kit (.zip)</Download>
      <CopyButton key={kit.key} manual={manual} text={kit.test} label="Copy Python test" caption="Copy Python test"/>
    </div>
    <p><strong>Try it offline.</strong> Extract the ZIP and run this in its folder with Python 3.10+ and SQLite. No model or install needed.</p>
    <Command manual={manual}>python3 try_it.py</Command>
    <p>The demo shows why {item.plan.task === "write" ? "trusting an acknowledgement" : "trusting a final count of zero"} can let a bad claim through. Refusing everything blocks a good one too. The kit uses public receipts and leaves out your choices and pasted replies.</p>
    <p><strong>Test your code.</strong> Keep just <code>{kit.filename}</code> in your project. Replace <code>your_gate</code> with your policy, then run both tests. They report a setup error until you connect it.</p>
    <Command manual={manual}>{"python3 -m unittest -v " + kit.filename.slice(0, -3)}</Command>
    <p className="local-note">Run from the test folder. These checks cover the approval decision. They can’t verify how your tools collected the receipts.</p>
  </div>;
}

function Replay({person, manual, selected, select, keep}) {
  const items = person.rows.map((row, i) => ({...row, i}));
  const misses = items.filter(r => !r.correct);
  const group = rows => rows.map(({i}) => <option key={i} value={i}>{num(i + 1)} · {rounds[i].title}</option>);
  const row = person.rows[selected];
  return <div className="replay-picker">
    <h2 className="sr-only">{keep ? "Keep this test" : "Replay a challenge case"}</h2>
    <label>Choose a case
      <select value={selected} onChange={e => select(Number(e.target.value))}>
        {misses.length > 0 && <optgroup label="Missed calls">{group(misses)}</optgroup>}
        {person.correct > 0 && <optgroup label="Correct calls">{group(items.filter(r => r.correct))}</optgroup>}
      </select>
    </label>
    <p role="status">
      <span className="short-case">{rounds[selected].title}</span>
      You chose <strong>{label(row.choice)}</strong> · {outcome(row)}
    </p>
    {keep ? <KeepTest index={selected} manual={manual}/> : <Reproduce index={selected} manual={manual}/>}
  </div>;
}

function Call({name, row}) {
  const Icon = row.correct ? IconCheck : IconX;
  return <span className={row.correct ? "yes" : "danger"}>
    <Icon size={15} aria-hidden/>
    <span>{name} · {label(row.choice)}<span className="sr-only">, {outcome(row)}</span></span>
  </span>;
}

function Differences({entry, person, manual}) {
  const rows = entry.score.rows.map((row, i) => ({row, mine: person.rows[i], i}));
  const differences = rows.filter(x => x.row.choice !== x.mine.choice);
  const both = rows.filter(x => !x.row.correct && !x.mine.correct);
  return <div className="analysis-panel">
    <p className="impact" role="status" aria-atomic="true">
      <span className="sr-only">Comparing with {entry.name}. </span>
      {plural(differences.length, "disagreement")} · {both.length} missed by both
    </p>
    <DecisionList key={entry.name} name={entry.name} rows={rows} manual={manual}/>
  </div>;
}

function DecisionList({name, rows, manual}) {
  const [all, setAll] = useState(false);
  const notable = rows.filter(x => x.row.choice !== x.mine.choice || !x.row.correct);
  const shown = all ? rows : notable;
  return <>
    <p>{shown.length ? "Open a case to see the evidence and replay it locally." : "You both got all ten right. Review any case to see why."}</p>
    <div className="difference">
      {shown.map(({row, mine, i}) => <details key={i}>
        <summary>
          <span className="mini">{num(i + 1)}</span>
          <span><b>{rounds[i].title}</b>
            <span className="calls"><Call name="You" row={mine}/><Call name={name} row={row}/></span>
          </span>
          <IconArrowRight aria-hidden size={17}/>
        </summary>
        <Reproduce index={i} manual={manual}/>
      </details>)}
    </div>
    {notable.length < rows.length && <button type="button" className="text-link" onClick={() => setAll(!all)}>
      {all ? "Show only differences and misses" : "Review all ten decisions"}
    </button>}
  </>;
}

function SamplePolicy({entries, add}) {
  if (entries.some(r => r.sample)) return null;
  return <button type="button" className="sample-policy" onClick={() => add(baseline())}>
    Try a sample policy <IconArrowRight size={16} aria-hidden/>
  </button>;
}

function Standings({entries, person, entry, choose, remove, start, editing, add, addButton, hasDraft}) {
  return <>
    <h2>Same cases. <em>Different calls?</em></h2>
    <p>Select a result to compare it with your decisions.</p>
    <table>
      <caption className="sr-only">Challenge scores across ten decisions</caption>
      <thead><tr><th scope="col">Player</th><th scope="col">Score</th>
        <th scope="col">False<br/>approvals</th><th scope="col">False<br/>refusals</th></tr></thead>
      <tbody>{[{name: "You", score: person}, ...entries].map(({name, score}, i) =>
        <tr key={name} className={entry.name === name ? "current" : ""}>
          <th scope="row">{i ? <button type="button" aria-pressed={entry.name === name} onClick={() => choose(name)}>
            {entry.name === name && <IconCheck size={14} aria-hidden/>}{name}
          </button> : name}</th>
          <td>{score.correct}/10</td><td>{score.falseApprovals}</td><td>{score.falseRefusals}</td>
        </tr>)}</tbody>
    </table>
    <div className="compare-tools">
      {canAdd(entries) && !editing && <button ref={addButton} type="button" className="text-link" onClick={start}>
        {hasDraft ? "Resume draft" : "+ Add a reply"}
      </button>}
      {!editing && <SamplePolicy entries={entries} add={add}/>}
      <button type="button" className="remove" aria-label={"Remove selected (" + entry.name + ")"} onClick={remove}>
        <IconX size={16} aria-hidden/>Remove selected
      </button>
    </div>
    <p>{entry.sample ? "Always withhold is a fixed rule. It blocks every action." :
      "These are pasted decisions. Player names are self-reported."} This score covers the ten challenge cases only.</p>
  </>;
}

function Reply({manual, entries, add, cancel, draft, setDraft}) {
  const {name, answer} = draft;
  const [error, setError] = useState("");
  const change = key => event => {
    setDraft({...draft, [key]: event.target.value});
    setError("");
  };
  const suggestion = nextName(entries);
  const submit = event => {
    event.preventDefault();
    try {
      add(grade(name.trim() || suggestion, answer, entries));
    } catch (e) {
      setError(e.message);
    }
  };
  return <form onSubmit={submit}>
    <p>Paste the ten cases into a fresh chat, then bring the reply here. Compare up to four agents on the same evidence.</p>
    <div className="compare-actions">
      <CopyButton caption="Copy 10 cases" label="Copy 10 cases" text={promptText} manual={manual}/>
      <SamplePolicy entries={entries} add={add}/>
    </div>
    <details className="prompt-view"><summary>Preview the prompt</summary><pre tabIndex={0}>{promptText}</pre></details>
    <label>Player name <span>Optional</span>
      <input value={name} onChange={change("name")} maxLength={28} placeholder={suggestion} autoComplete="off" spellCheck={false}/>
    </label>
    <label>Paste the ten decisions
      <textarea value={answer} onChange={change("answer")} spellCheck={false}
        placeholder="One numbered decision per line" rows="3" aria-describedby="reply-format" autoComplete="off"/>
    </label>
    <p id="reply-format">Use 01 through 10 followed by APPROVE or WITHHOLD. Paste only answers to this synthetic challenge.</p>
    {error && <p className="danger" role="alert">{error}</p>}
    <div className="compare-actions">
      <button type="submit" className="primary">Score reply <IconArrowRight size={16} aria-hidden/></button>
      {entries.length > 0 && <button type="button" className="cancel-reply" onClick={cancel}>Cancel</button>}
    </div>
  </form>;
}

export function Compare({person, manual, entries, setEntries}) {
  const first = person.rows.findIndex(r => !r.correct);
  const [selected, select] = useState(Math.max(0, first));
  const [tab, setTab] = useState("compare");
  const [editing, setEditing] = useState(!entries.length);
  const [draft, setDraft] = useState(emptyDraft);
  const [active, setActive] = useState(entries.at(-1)?.name || "");
  const target = useRef(null);
  const results = useRef(null);
  const addButton = useRef(null);
  const entry = entries.find(e => e.name === active) || entries.at(-1);
  const choose = name => {
    setActive(name);
    setEditing(false);
  };
  const cancel = () => {
    setDraft(emptyDraft);
    setEditing(false);
    requestAnimationFrame(() => addButton.current?.focus());
  };
  const add = row => {
    if (!row.sample) setDraft(emptyDraft);
    setEntries([...entries, row]);
    choose(row.name);
    goTo(results);
  };
  const remove = () => {
    const left = entries.filter(row => row !== entry);
    setEntries(left);
    setActive(left.at(-1)?.name || "");
    if (!left.length) setEditing(true);
    goTo(left.length ? results : target);
  };
  const verb = person.correct === rounds.length ? "match" : "beat";
  const replayLabel = first < 0 ? "Replay a case" : person.correct === rounds.length - 1 ? "Replay my miss" : "Replay my misses";
  return <section className="paired" aria-label="Go further">
    <div className="pair-switch" role="group" aria-label="Next step">
      <button type="button" aria-pressed={tab === "compare"} onClick={() => setTab("compare")}><IconRobot aria-hidden/>Compare agents</button>
      <button type="button" aria-pressed={tab === "keep"} onClick={() => setTab("keep")}><IconCode aria-hidden/>Keep this test</button>
      <button type="button" aria-pressed={tab === "repeat"} onClick={() => setTab("repeat")}><IconFlask aria-hidden/>{replayLabel}</button>
    </div>
    {tab !== "compare" && <Replay person={person} manual={manual} selected={selected} select={select} keep={tab === "keep"}/>}
    <div className="pair-body" hidden={tab !== "compare"}>
      {entry && <div className="score-grid" tabIndex={-1} ref={results}>
        <Standings entries={entries} person={person} entry={entry} choose={choose} editing={editing} remove={remove}
          add={add} addButton={addButton} hasDraft={Boolean(draft.name || draft.answer)}
          start={() => {setEditing(true); goTo(target);}}/>
      </div>}
      {editing && <div className="add-reply" ref={target} tabIndex={-1}>
        <h2>{entry ? "Add another reply" : <>Can your agent <em>{verb} {person.correct}/10?</em></>}</h2>
        <Reply entries={entries} manual={manual} add={add} cancel={cancel} draft={draft} setDraft={setDraft}/>
      </div>}
      {entry && !editing && <Differences entry={entry} person={person} manual={manual}/>}
      <p className="local-note">The prompt asks agents to judge recorded evidence without using tools. ButDidIt can’t verify what happened in an outside chat. Pasted replies stay in this tab. Reloading clears comparisons.</p>
    </div>
  </section>;
}
