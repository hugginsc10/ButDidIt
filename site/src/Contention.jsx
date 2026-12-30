import {useState} from "react";
import {IconArrowRight, IconCheck, IconChevronDown, IconDatabase, IconLock, IconLockOpen, IconX} from "@tabler/icons-react";
import {Command, Download} from "./Controls.jsx";
import {pageHref, releaseSource} from "./links.js";
import {command, endings, observation} from "./contention.js";

function StoredRows({result}) {
  return <div className="lock-data">
    <div className="lock-label"><IconDatabase size={18} aria-hidden/> Committed rows</div>
    <div className="lock-table">
      <table>
        <thead><tr><th>ID</th><th>Key</th><th>Bytes</th></tr></thead>
        <tbody>{result.row_ids.map((id, i) =>
          <tr key={id}><td>{id}</td><td>inv-10{id}</td><td>b'{["a", "b", "c"][i]}'</td></tr>
        )}</tbody>
      </table>
    </div>
    <div className="lock-incoming"><span>Incoming</span><code>inv-103</code><code>b'd'</code></div>
  </div>;
}

function Recovery({insert, retry}) {
  return <details className="lock-recovery">
    <summary>What if the key is new? <IconChevronDown aria-hidden size={19}/></summary>
    <p>In a fresh copy, the writer tries to add <code>inv-104</code>. The reader blocks the commit.
      This policy expects a lock error and a clean rollback. Only then does the caller retry.</p>
    <ol>
      {[insert, retry].map(step => <li key={step.case}>
        <span>{step.reader_held ? "Reader holds the lock" : "Reader releases it"}</span>
        <b>{step.reply === "BUSY" ? "Insert blocked" : "One retry committed"}</b>
        <code>{step.observed_rows} rows · IDs {step.row_ids.join(", ")}</code>
      </li>)}
    </ol>
  </details>;
}

function Demo() {
  const [ending, setEnding] = useState("context");
  const [reader, setReader] = useState(true);
  const {result, insert, retry, sequential, timeout} = observation(ending, reader);
  const busy = result.reply === "BUSY";
  const Lock = reader ? IconLock : IconLockOpen;
  const Symbol = busy ? IconX : IconCheck;
  const detail = busy ? "The reader blocks that commit. SQLite raises a lock error. The writer rolls back."
    : ending === "rollback" ? "No commit is needed. The caller gets the conflict it expected."
    : "With no reader holding a lock, the commit succeeds and the caller gets the conflict.";
  return <div className="lock-console">
    <div className="lock-controls">
      <div className="lock-choice">
        <span className="lock-label" id="ending-label">End the transaction</span>
        <div role="group" aria-labelledby="ending-label">
          {Object.entries(endings).map(([name, [label]]) =>
            <button type="button" key={name} aria-pressed={ending === name} onClick={() => setEnding(name)}>{label}</button>
          )}
        </div>
      </div>
      <button type="button" className="lock-switch" role="switch" aria-label="Hold a read lock"
        aria-checked={reader} onClick={() => setReader(v => !v)}>
        <Lock aria-hidden size={19}/>Read lock <span>{reader ? "On" : "Off"}</span><i aria-hidden/>
      </button>
    </div>
    <div className="lock-flow">
      <StoredRows result={result}/>
      <div className="lock-response" aria-live="polite" aria-atomic="true">
        <span className="sr-only">{endings[ending][0]}. Reader {reader ? "on" : "off"}.</span>
        <span className="lock-label">Caller expected {result.expected}</span>
        <div className={"lock-verdict" + (busy ? " error" : "")}><Symbol aria-hidden stroke={2.5}/>{result.reply}</div>
        <p>{endings[ending][1]} {detail}</p>
        <div className="lock-totals">
          <span>{result.total_changes} rows changed</span><span>Transaction {result.open_transaction ? "open" : "closed"}</span>
        </div>
      </div>
    </div>
    <div className="lock-instruments">
      <div className="lock-stats" aria-label="SQL statement counts">
        {Object.entries(result.statements).map(([op, n]) =>
          <span key={op} className={n ? "observed" : ""}>{op} <b>{n}</b></span>
        )}
      </div>
      <span>Sequential check <b>{sequential}</b></span>
    </div>
    <p className="lock-note">Recorded SQLite calls · DELETE journal · {timeout} ms busy timeout. Counts include attempted commits.</p>
    <Recovery insert={insert} retry={retry}/>
  </div>;
}

export function Contention({manual, href}) {
  return <section id="contention" tabIndex={-1} className="section lock-demo" aria-labelledby="contention-title">
    <header>
      <div className="eyebrow">SQLite · Interactive example · Synthetic data</div>
      <h1 id="contention-title">No rows changed.<br/><em>Why the lock error?</em></h1>
      <p className="intro">Three writers passed the same retry test. Now send different bytes for a key that already exists.
        The writer should report a conflict. <b>Turn off the read lock or try Roll back.</b></p>
    </header>
    <Demo/>
    <section className="lock-run" aria-labelledby="lock-run-title">
      <div>
        <div className="eyebrow">Python 3.10+ · SQLite</div>
        <h2 id="lock-run-title">Try your writer.</h2>
        <p>Run the examples offline. Then replace <code>write()</code> in the kit with trusted code.
          Use the supplied temporary database and keep production services disconnected.</p>
        <a href={releaseSource + "GATE.md#test-a-writer-under-a-read-lock"} className="text-link">Read the test policy <IconArrowRight size={17} aria-hidden/></a>
      </div>
      <div className="lock-terminal">
        <Download path="files/butdidit.pyz">Get the CLI for the demo</Download>
        <Command manual={manual}>{command}</Command>
        <Download path="files/writer.zip">Get the editable writer kit (.zip)</Download>
        <Command manual={manual}>python3 try_writer.py --contention</Command>
        <p>Run in the extracted folder after connecting your writer. The default deadline is three seconds per call.</p>
      </div>
    </section>
    <a className="text-link" href={pageHref("release-gate", href)}>Could a retry write twice? Try the release gate <IconArrowRight size={17} aria-hidden/></a>
  </section>;
}
