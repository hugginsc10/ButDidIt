import {useState} from "react";
import {IconArrowRight, IconChevronDown, IconDatabase, IconPlayerTrackNext, IconRotateClockwise} from "@tabler/icons-react";
import {Command, Download} from "./Controls.jsx";
import {commands, locks, methods, receipt, story} from "./conflict.js";
import {pageHref, releaseSource} from "./links.js";
import {WriterReplay} from "./WriterReplay.jsx";

function Replay() {
  const [lock, setLock] = useState("reader");
  const [method, setMethod] = useState("context");
  const [position, setPosition] = useState(null);
  const step = receipt(method, lock);
  const frames = story(step);
  const index = position ?? frames.length - 1;
  const frame = frames[index];
  const end = index === frames.length - 1;
  const blocked = step.reply === "BUSY";
  const failure = frames.find(item => item.failed);
  const Move = end ? IconRotateClockwise : IconPlayerTrackNext;

  return <section className="reply-board" aria-label="Replay the SQLite calls">
    <div className="reply-head">
      <h2>Who else has the file?</h2>
      <div role="group" aria-label="Other connection" className="reply-locks">
        {Object.entries(locks).map(([id, title]) =>
          <button type="button" key={id} aria-pressed={lock === id} onClick={() => {setLock(id); setPosition(null);}}>
            {title}
          </button>)}
      </div>
    </div>
    <div className="reply-body">
      <div className="reply-methods" role="group" aria-label="Choose a writer">
        {Object.entries(methods).map(([id, [title, code]]) => {
          const result = receipt(id, lock);
          return <button type="button" key={id} aria-pressed={method === id} onClick={() => {setMethod(id); setPosition(null);}}>
            <span className="reply-dot" aria-hidden="true"/>
            <span><b>{title}</b><code>{code}</code></span>
            <span className={"reply-flag " + result.status}>{result.reply}</span>
          </button>;
        })}
      </div>
      <div className="reply-side">
        <div className="reply-outcome">
          <div><span>Expected</span><strong>{step.expected}</strong></div>
          <IconArrowRight size={24} aria-hidden/>
          <div><span>Caller got</span><strong className={step.status}>{step.reply}</strong></div>
        </div>
        <div className="reply-store"><IconDatabase size={18} aria-hidden/>
          <span>{step.observed_rows} unchanged rows</span><span>Transaction closed</span>
        </div>
        <div className="reply-line" role="group" aria-label="Recorded steps">
          {frames.map((item, i) => <button key={item.event} type="button"
            className={item.failed ? "failed" : undefined}
            aria-label={item.failed ? item.label + " blocked" : undefined}
            aria-current={index === i ? "step" : undefined}
            onClick={() => setPosition(i)}>{item.label}{item.failed && <span aria-hidden="true"> ×</span>}</button>)}
        </div>
        <div className="reply-detail" aria-live="polite" aria-atomic="true">
          {end && <span className="reply-sr">{locks[lock]}. {methods[method][0]}. Expected {step.expected}. Caller got {step.reply}. </span>}
          <b>{index + 1} / {frames.length} · {frame.label}</b>
          <p>{frame.note}</p>
        </div>
        <div className="reply-foot">
          <button type="button" onClick={() => setPosition(end ? 0 : index + 1)}>
            <Move size={17} aria-hidden/>{end ? "Step through" : "Next step"}
          </button>
          <span className={step.status}>{blocked ? "Blocked at " + failure.label : "Expected reply received"}</span>
        </div>
      </div>
    </div>
    <details className="lock-method reply-about">
      <summary>How did ButDidIt check the reply? <IconChevronDown aria-hidden size={18}/></summary>
      <p>ButDidIt ran three hand-written Python functions under three lock conditions. Your browser replays
        those nine recorded calls. Each starts with the same three rows in a fresh SQLite file using DELETE journaling.
        The worker starts with a 50 ms busy timeout.</p>
      <p>A marker inside the first example records Python evaluating the return expression.
        SQL events show attempts. The worker records the reply or exception and whether the transaction was
        open before it closed the connection. A separate connection checks the saved rows and change log.</p>
      <p><code>CONFLICT</code> is the application’s answer for a reused key with different bytes.{" "}
        <code>BUSY</code> means SQLite raised a lock error. The function never delivered a normal reply.</p>
    </details>
  </section>;
}

export function Conflict({manual, href}) {
  return <section id="conflict" tabIndex={-1} className="section lock-demo reply-demo" aria-labelledby="conflict-title">
    <header>
      <div className="eyebrow">SQLite · Interactive replay · Synthetic data</div>
      <h1 id="conflict-title">CONFLICT <span>vs</span> <em>BUSY</em></h1>
      <p className="intro">Same delivery key, different bytes. Python reaches <code>return "CONFLICT"</code>.
        The caller gets a lock error. Choose <b>No blocker</b> to see what changes.</p>
    </header>
    <Replay/>
    <section className="reply-lesson" aria-labelledby="reply-lesson-title">
      <h2 id="reply-lesson-title">Two places a reply can disappear.</h2>
      <div>
        <article><h3>On the way out</h3>
          <p>Leaving <code>with db:</code> can trigger a commit after Python evaluates the return.
            A reader can block that commit. Rolling back the unchanged transaction first avoids it.</p></article>
        <article><h3>Before the lookup</h3>
          <p>If another writer holds the reservation, even <code>BEGIN IMMEDIATE</code> can fail.
            For immutable deliveries, read first. On a miss, reserve the writer and <b>check again before inserting</b>.
            Another caller could have won the race.</p></article>
      </div>
    </section>
    <WriterReplay/>
    <section className="lock-run" aria-labelledby="reply-run-title">
      <div>
        <div className="eyebrow">Local only · Python 3.10+</div>
        <h2 id="reply-run-title">Try your writer.</h2>
        <p>Run the demo first. For your own check, use a trusted Python file defining <code>write(db, key, payload)</code>.
          Your code runs with your permissions. Disconnect production services and use only the supplied database.</p>
        <p><code>--all</code> runs the three standard checks. Add the separate <code>--writer-lock</code> check
          if your service needs existing keys to work during another write reservation. A service that retries on BUSY may have a different contract.</p>
        <a className="text-link" href={releaseSource + "GATE.md#check-existing-keys-under-a-writer-lock"}>Read the policy <IconArrowRight size={17} aria-hidden/></a>
      </div>
      <div className="lock-terminal">
        <Download path="files/butdidit.pyz">Download the CLI</Download>
        {commands.map(cmd => <Command key={cmd} manual={manual}>{cmd}</Command>)}
        <Download path="files/writer.zip">Get the editable writer kit (.zip)</Download>
        <p>Extract all seven files and replace the placeholder in try_writer.py. Keep the two checks separate.
          A lookup alone could pass the optional check without ever inserting a delivery.</p>
        <Command manual={manual}>python3 try_writer.py --all</Command>
        <Command manual={manual}>python3 try_writer.py --writer-lock</Command>
      </div>
    </section>
    <div className="reply-more">
      <a className="text-link" href={pageHref("overlap", href)}>Race two writers <IconArrowRight size={17} aria-hidden/></a>
      <a className="text-link" href={pageHref("contention", href)}>Try the reader check <IconArrowRight size={17} aria-hidden/></a>
    </div>
  </section>;
}
