import { IconArrowRight, IconCheck, IconChevronRight, IconDatabase, IconKey, IconLock, IconX } from "@tabler/icons-react";
import recording from "../.generated/release-gate.json" with {type: "json"};
import { Command, CopyButton, Download } from "./Controls.jsx";
import { gateTimings, repository, site } from "./links.js";

const cases = {
  clean: ["No retry", "One request creates one row. Both databases pass the fresh check and record one local authorization."],
  seen: ["After read 1", "Where repeats are allowed, the caller spots two rows and holds. The checker accepts the count and flags the change. The unique key keeps the second write from landing."],
  before: ["After read 3", "The same receipts pass in both cases. A fresh read catches the second row where repeats are allowed. A replay returns the original row under the unique key."],
  during: ["During gate", "The gate locks out the second writer. Both releases commit with one row. The service retries after commit. Only the unique key keeps the total at one."],
  after: ["After commit", "The authorization was correct when it committed. A retry arrives later. The gate has finished, so only the database can stop this extra row."],
  conflict: ["Key conflict", "A different payload arrives under the same key after read three. One database accepts both versions. The other rejects the change and keeps the original."],
};

function Reads({counts}) {
  return <span className="gate-reads">
    <span className="sr-only">{counts.join(", ")} rows</span>
    {counts.map((n, i) => <span key={i} aria-hidden="true" className={n > 1 ? "extra" : undefined}>{n}</span>)}
  </span>;
}

function Decision({yes, children}) {
  const Icon = yes ? IconCheck : IconX;
  return <span className={"gate-choice " + (yes ? "yes" : "hold")}>
    <Icon size={18} stroke={2.4} aria-hidden/>{children}
  </span>;
}

function RetryResult({run}) {
  const outcome = {INSERTED: "Inserted", REPLAYED: "Replayed", CONFLICT: "Rejected"};
  if (run.service === null) return "No retry";
  return <>{run.contention.length > 0 && <span className="gate-busy">Busy, then </span>}{outcome[run.service]}</>;
}

function Row({label, runs, draw}) {
  return <tr><th scope="row">{label}</th>{runs.map(run => <td key={run.policy}>{draw(run)}</td>)}</tr>;
}

export function ReleaseGate({timing, choose, manual}) {
  const runs = recording.runs.filter(run => run.timing === timing);
  const [label, reason] = cases[timing];
  return <section id="release-gate" className="section gate" aria-labelledby="gate-title" tabIndex={-1}>
    <header>
      <div className="eyebrow">Release gate · Scripted SQLite replay</div>
      <h1 id="gate-title">One write. <em>Two rows?</em></h1>
      <p className="intro">A service retries a write under the same key. Move the retry to see when the gate catches it and when the database has to.</p>
    </header>
    <div className="gate-console">
      <div role="group" aria-label="Choose a service retry" className="gate-picker">
        {gateTimings.map(id => <button key={id} type="button" aria-pressed={timing === id}
          onClick={() => choose(id)}>{cases[id][0]}</button>)}
      </div>
      <div className="gate-result" aria-live="polite" aria-atomic="true">
        <table>
          <caption className="sr-only">SQLite results for {label}. Counts include all rows under the release key.</caption>
          <thead><tr>
            <th scope="col"><span><IconDatabase aria-hidden size={20}/>Destination</span></th>
            <th scope="col"><span>Allow repeats</span></th>
            <th scope="col"><span><IconKey size={20} aria-hidden/>Unique key</span></th>
          </tr></thead>
          <tbody>
            <Row label="Three reads" runs={runs} draw={run => <Reads counts={run.reads}/>}/>
            <Row label="Receipt check" runs={runs} draw={run => run.permission === "PERMIT" ? "Permit" : "Withhold"}/>
            <Row label="Gate recheck" runs={runs} draw={run => run.fresh === null ? "Skipped" : run.fresh === 1 ? "1 row" : run.fresh + " rows"}/>
            <Row label="Release" runs={runs} draw={run =>
              <Decision yes={run.authorized}>{run.authorized ? "Approved" : "Held"}</Decision>}/>
            <Row label="Retry result" runs={runs} draw={run => <RetryResult run={run}/>}/>
            <Row label="Final count" runs={runs} draw={run =>
              <strong className={run.final === 1 ? "yes" : "danger"}>{run.final} {run.final === 1 ? "row" : "rows"}</strong>}/>
          </tbody>
        </table>
        <div className="gate-why"><IconLock aria-hidden size={22}/><p>{reason}</p></div>
      </div>
      <div className="gate-actions">
        <details>
          <summary><IconChevronRight aria-hidden size={18}/>Inspect evidence</summary>
          <div className="gate-raw">
            <p>Each record comes from a temporary database. The receipt check grades the caller’s report.
              The gate only checks the current rows for an eligible approval. A replay returns the original row.
              A rejected retry leaves that row intact. The final count comes from reopening the database.</p>
            <pre tabIndex={0} aria-label="Recorded SQLite results">{JSON.stringify(runs, null, 2)}</pre>
          </div>
        </details>
        <CopyButton label="Copy link to this retry" caption="Copy link" text={site + "#release-gate/" + timing} manual={manual}/>
      </div>
    </div>
    <div className="gate-run">
      <div>
        <h2>Make the writes yourself.</h2>
        <p>This page replays six scripted scenarios. The Python demo runs all six against both
          databases. It needs Python 3.10+ with SQLite and uses no network or model.</p>
        <p>Here, a release means one local authorization. It cannot guarantee that another service
          delivers an effect exactly once.</p>
        <a className="text-link" href={repository + "/blob/main/GATE.md"}>Read the Python integration guide <IconArrowRight size={18} aria-hidden/></a>
      </div>
      <div className="gate-tools">
        <Download path="files/release-gate.pyz">Get release-gate.pyz</Download>
        <Command manual={manual}>python3 release-gate.pyz</Command>
        <details><summary><IconChevronRight aria-hidden size={18}/>Check the receipts separately</summary>
          <p>Save every packet to a new folder. Download the <Download path="files/butdidit.pyz" className="inline-link" icon={false}>full CLI</Download> too.
            The second command checks a fixed example, <code>before-legacy</code>. The receipts show one row. The gate found a second row that arrived after the last read.</p>
          <Command manual={manual}>python3 release-gate.pyz --export release-checks</Command>
          <Command manual={manual}>python3 butdidit.pyz check release-checks/before-legacy --json</Command>
          <Download path="files/GATE.md">Save the guide</Download>
        </details>
      </div>
    </div>
    <a className="text-link" href="#right-count">Explore the three-read rule <IconArrowRight size={18} aria-hidden/></a>
  </section>;
}
