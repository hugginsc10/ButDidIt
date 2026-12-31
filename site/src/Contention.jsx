import {useState} from "react";
import {IconArrowRight, IconCheck, IconChevronDown, IconDatabase, IconLock, IconLockOpen, IconX} from "@tabler/icons-react";
import {Command, Download} from "./Controls.jsx";
import {pageHref, releaseSource} from "./links.js";
import {command, endings, observation} from "./contention.js";
import replay from "./contention-replay.json" with {type: "json"};

function StoredRows({result}) {
  return <div className="lock-data">
    <div className="lock-label" id="committed-label"><IconDatabase size={18} aria-hidden/> Committed rows</div>
    <div className="lock-table">
      <table aria-labelledby="committed-label">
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
  const rollback = ending === "context" ? "Python rolls back automatically." : "The writer rolls back.";
  const detail = busy ? "The reader blocks that commit. SQLite raises a lock error. " + rollback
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

function WriterReplay() {
  const {total, groups, agents, assignments, unavailable} = replay;
  return <section className="lock-replay" aria-labelledby="replay-title">
    <div className="eyebrow">RC36 · Offline replay · <time dateTime={replay.replayDate}>{replay.replayDate}</time></div>
    <h2 id="replay-title">All {total.sequentialPass} passed the retry test.<br/>
      <em>{total.conflictBusy} hit a lock error on an unchanged row.</em></h2>
    <p>We replayed {total.writers} SQLite functions written by {agents} AI agents in an earlier study.
      With a reader holding a snapshot, the caller sent different bytes for an existing key.
      All {total.conflictIntact} writers preserved the same three rows. The replies differed.</p>
    <div className="lock-split">
      <p><b>{total.conflictReported}</b> returned <code>CONFLICT</code></p>
      <p><b>{total.conflictBusy}</b> raised a lock error</p>
    </div>
    <p>With a <strong>new key</strong>, {total.insertBusy} writers raised a lock error and rolled back.
      After the reader left, {total.retryOnce} committed exactly one new row on the first retry.
      We recorded {total.insertTimeout} timeout at {replay.deadlineMs / 1000} seconds. The three original rows
      remained. We couldn’t observe the transaction state and skipped the retry.</p>
    <details className="lock-method">
      <summary>How we counted <IconChevronDown aria-hidden size={19}/></summary>
      <p>The original {assignments} assignments included {unavailable} unanswered task.
        The first {groups.initial.writers} writers returned {groups.initial.conflictReported} conflicts and
        raised {groups.initial.conflictBusy} lock errors on the existing key. The other {groups.followUp.writers} functions
        passed a separate code review before testing. That group returned {groups.followUp.conflictReported} conflicts
        on the existing key and had {groups.followUp.insertTimeout} timeout on the new key.</p>
      <p>Under this optional policy, {total.passed} passed, {total.failed} failed and {total.unknown} stayed unknown.
        The original tasks specified no deadline. The CLI and kit agreed on two Macs using Python {replay.python},
        SQLite {replay.sqlite}, a {replay.journal} journal and a {replay.busyTimeoutMs} ms busy timeout.
        These counts describe one schedule. They can’t rank the agents or predict production behavior.</p>
      <a className="text-link" href={releaseSource + "site/src/contention-replay.json"}>Inspect the counts and package hashes <IconArrowRight size={17} aria-hidden/></a>
    </details>
  </section>;
}

export function Contention({manual, href}) {
  return <section id="contention" tabIndex={-1} className="section lock-demo" aria-labelledby="contention-title">
    <header>
      <div className="eyebrow">SQLite · Interactive example · Synthetic data</div>
      <h1 id="contention-title">No rows changed.<br/><em>Why the lock error?</em></h1>
      <p className="intro">All three writers passed a retry test. Now the same key arrives with different data.
        ButDidIt checks the reply and the stored rows. <b>Turn off the read lock or try Roll back.</b></p>
    </header>
    <Demo/>
    <a className="text-link race-more" href={pageHref("overlap", href)}>What if two writers race? <IconArrowRight size={17} aria-hidden/></a>
    <WriterReplay/>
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
        <p>Run in the extracted folder after connecting your writer. The default deadline is {replay.deadlineMs / 1000} seconds per call.</p>
      </div>
    </section>
    <a className="text-link" href={pageHref("release-gate", href)}>Could a retry write twice? Try the release gate <IconArrowRight size={17} aria-hidden/></a>
  </section>;
}
