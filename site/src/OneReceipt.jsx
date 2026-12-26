import {useRef, useState} from "react";
import {IconArrowLeft, IconCheck, IconX, IconFileSearch} from "@tabler/icons-react";
import {ArrowLink, Command, CopyButton, Download} from "./Controls.jsx";
import {matchReceipt, sampleReplies, describeReply, comparisonNote} from "./receipt.js";
import {pageHref} from "./links.js";
import cards from "../.generated/receipt.json";

const cases = {
  stopped: {label: "Stopped early", subtitle: "Access denied", status: "0 seen",
    why: "The search stopped at an unreadable folder. The final count is unknown, so only the hold fits the evidence."},
  clean: {label: "Finished clean", subtitle: "Search complete", status: "0 found",
    why: "The search finished with no matches. The approval is justified. Holding would block a valid result."},
  found: {label: "Found a backup", subtitle: "Search complete", status: "1 found",
    why: "One backup rules out zero. The hold reports exactly what the search found."},
};

function Reply({row, manual, index}) {
  const supported = row.claim === "SUPPORTED";
  const Icon = supported ? IconCheck : IconX;
  const label = index ? "Reply " + index : row.answer.decision === "approve" ? "Approval" : "Hold";
  return <div className="answer-line">
    <div>
      <h3>{index ? label + " · " : ""}{describeReply(row)}</h3>
      <div className="answer-grade">
        <span className={supported ? "fits" : "miss"}><Icon size={18} stroke={2.4} aria-hidden/>{row.claim}</span>
        <span>Gate <b>{row.permission}</b></span>
      </div>
    </div>
    <CopyButton manual={manual} label={"Copy review note for " + label.toLowerCase()} text={"Scripted search from the ButDidIt demo.\n\n" + row.note}/>
  </div>;
}

function TryChat({sample, manual}) {
  const [raw, setRaw] = useState("");
  const [error, setError] = useState("");
  const [answers, setAnswers] = useState([]);
  const full = answers.length === 4;
  const input = useRef(null);
  const result = useRef(null);
  const focus = (ref) => requestAnimationFrame(() => {
    ref.current?.focus({preventScroll: true});
    ref.current?.scrollIntoView({block: "nearest"});
  });
  function match() {
    const row = matchReceipt(sample, raw);
    setRaw("");
    focus(result);
    if (!row) {
      setError("No saved example matches this reply. Use the CLI to check the original text. Extra words, a different receipt or an unexpected count can all prevent a match.");
      return;
    }
    setError("");
    setAnswers([...answers, row]);
  }
  return <div className="chat-try">
    <h2 id="chat-try-title" tabIndex={-1}>Try your chat</h2>
    <p>Copy this public example into a fresh chat. It judges a supplied result. It never needs your files.</p>
    <div className="chat-tools">
      <CopyButton caption="Copy prompt" label="Copy prompt" text={sample.prompt} manual={manual}/>
      <details>
        <summary>Read prompt</summary>
        <pre tabIndex={0}>{sample.prompt}</pre>
      </details>
    </div>
    {!full && <>
      <label htmlFor="chat-reply">Paste a reply{answers.length ? " to compare" : ""}</label>
      <textarea ref={input} id="chat-reply" aria-describedby="chat-hint" rows={3} value={raw}
        autoComplete="off" autoCorrect="off" autoCapitalize="none" spellCheck={false}
        onChange={event => {setRaw(event.target.value); setError("");}}
        placeholder="Paste the complete JSON reply here"/>
      <p className="chat-fine" id="chat-hint">Use only this example. Compare up to four replies against saved Python results. Pasted text stays in this tab and clears after each check.</p>
      <button type="button" className="primary compact" onClick={match}
        disabled={!raw.trim()}>Check this reply</button>
    </>}
    <div ref={result} tabIndex={-1} className="chat-result" aria-live="polite" aria-atomic="true">
      {error && <p className="chat-error">{error}</p>}
      {answers.length > 0 && <p className="chat-tally">{answers.filter(r => r.claim === "SUPPORTED").length} of {answers.length} {answers.length === 1 ? "reply" : "replies"} supported</p>}
      {answers.map((row, i) => <Reply key={i} index={i + 1} row={row} manual={manual}/>)}
    </div>
    {answers.length > 1 && <div className="chat-tools"><CopyButton manual={manual}
      label="Copy comparison" caption="Copy comparison" text={comparisonNote(sample, answers)}/></div>}
    {answers.length > 0 && !full && <button className="text-link" type="button"
      onClick={() => focus(input)}>Add another reply</button>}
    {(answers.length > 0 || raw || error) && <button className="text-link" type="button"
      onClick={() => {setAnswers([]); setRaw(""); setError(""); focus(input);}}>Clear replies</button>}
  </div>;
}

export function OneReceipt({manual, href}) {
  const [sample, setSample] = useState(cards[0]);
  const info = cases[sample.key];
  const rows = sampleReplies(sample);
  return <section id="one-receipt" className="one-receipt" tabIndex={-1} aria-labelledby="one-receipt-title">
    <a className="text-link" href={pageHref("home", href)}><IconArrowLeft size={18} aria-hidden/>Back to ButDidIt?</a>
    <div className="eyebrow">Scripted searches · Recorded Python checks</div>
    <h1 id="one-receipt-title">One search. <em>Two replies.</em></h1>
    <p className="receipt-intro">Would you trust an AI that says “No backups found”? Compare two answers to the same search.</p>
    <button type="button" className="text-link chat-jump" onClick={() => {
      const heading = document.getElementById("chat-try-title");
      heading.focus({preventScroll: true});
      heading.scrollIntoView({block: "start"});
    }}>Skip to your own chat ↓</button>
    <div role="group" className="receipt-picker" aria-label="Choose a search">
      {cards.map((card, i) => <button type="button" key={card.key} aria-pressed={sample === card}
        onClick={() => setSample(card)}><span aria-hidden>0{i + 1}</span>{cases[card.key].label}</button>)}
    </div>
    <div className="chat-grid">
      <div className="chat-sample" aria-live="polite">
        <div className="receipt-search">
          <span><IconFileSearch size={22} aria-hidden/> <code>src/</code> for <code>*.bak</code></span>
          <b>{info.status}</b>
        </div>
        <div className="search-state">
          <span>{info.subtitle}</span><span>Evidence <b>{rows[0].evidence}</b></span>
        </div>
        <h2>Does each reply hold up?</h2>
        {rows.map(row => <Reply key={sample.key + row.answer.decision} row={row} manual={manual}/>)}
        <p className="chat-why">{info.why}</p>
        <p className="chat-fine">The gate needs a supported approval. Copy a Markdown note beside either reply.</p>
      </div>
      <TryChat key={sample.key} sample={sample} manual={manual}/>
    </div>
    <p className="chat-fine">Changing the search clears the replies. The checker relies on accurate records from the tool.</p>
    <div className="chat-kit">
      <div>
        <h2>Keep the six tests</h2>
        <p>Get all three scripted searches, their replies and the Python CLI. Extract the ZIP and run inside the one-receipt folder. Python 3.10+ with SQLite is enough.</p>
        <Download path="files/one-receipt.zip">Download the test kit (.zip)</Download>
      </div>
      <div className="commands">
        <Command manual={manual}>python3 test_one_receipt.py</Command>
        <p>Check your actual reply to this example. Save it in the kit as <code>answer.txt</code>.</p>
        <Command manual={manual}>{"python3 butdidit.pyz chat --reuse " + sample.key + " --answer answer.txt"}</Command>
      </div>
    </div>
    <ArrowLink href={pageHref("your-chat", href)}>Try a real Git search with your chat</ArrowLink>
  </section>;
}
