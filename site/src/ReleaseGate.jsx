import { IconArrowRight, IconCheck, IconChevronRight, IconDatabase, IconKey, IconLock, IconX } from "@tabler/icons-react";
import { Command, CopyButton, Download } from "./Controls.jsx";
import { Invite } from "./Invite.jsx";
import { gateTimings, repository, site } from "./links.js";
import { cases, exportCommand, kit, pair, policies, receiptChecks } from "./retries.js";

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

function KeepRetry({timing, label, manual}) {
  const {path, file} = kit(timing);
  return <section className="gate-run gate-keep" aria-labelledby="gate-keep-title">
    <div>
      <h2 id="gate-keep-title">Keep this exact test</h2>
      <p><b>{label}</b>, against both databases. The test makes the writes again and fails if the reads, receipt check, release or final rows change.</p>
      <p>It tests the packaged ButDidIt gate. It does not test your own service or database.</p>
    </div>
    <div className="gate-tools">
      <Download path={path} className="primary">Download “{label}” test (.zip)</Download>
      <p>Extract the ZIP and run this in its folder. It needs Python 3.10+ with SQLite and works offline.</p>
      <Command manual={manual}>{"python3 " + file}</Command>
      <p>Exit 0 means all four tests passed. Any other exit means one failed, or the kit changed or is incomplete. To keep it, commit the test file and <code>release-gate.pyz</code> together.</p>
    </div>
  </section>;
}

// check grades saved reads. The release and the final count are separate facts, so say so for each.
function CheckReceipts({timing, label, manual}) {
  return <details><summary><IconChevronRight aria-hidden size={18}/>Check the “{label}” receipts</summary>
    <p>Export once. This creates <code>release-checks</code> with the pairs for all six retries, so reuse it when you switch timing. Download the <Download path="files/butdidit.pyz" className="inline-link" icon={false}>full CLI</Download> too. Then run either check below on its own.</p>
    <Command manual={manual}>{exportCommand}</Command>
    {receiptChecks(timing).map(check => <div className="gate-check" key={check.policy}>
      <h3>{check.name}</h3>
      <Command manual={manual}>{check.command}</Command>
      <p>Receipt check: expect <b>{check.permission}</b> and exit {check.exit}.{check.exit === 1 && <> <code>{timing + "-" + check.policy}</code> exits 1 on purpose, because its receipts show a second row.</>}</p>
      <p>Separately: {check.gate} {check.final}</p>
    </div>)}
    <p><code>PERMIT</code> means the three saved reads support the caller’s approval. It does not approve a release, and <code>check</code> cannot see the gate’s recheck or the final count. Run <code>python3 release-gate.pyz</code> to see those.</p>
    <Download path="files/GATE.md">Save the guide</Download>
  </details>;
}

export function ReleaseGate({timing, choose, manual}) {
  const runs = pair(timing);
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
            <th scope="col"><span>{policies.legacy}</span></th>
            <th scope="col"><span><IconKey size={20} aria-hidden/>{policies.unique}</span></th>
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
    <KeepRetry timing={timing} label={label} manual={manual}/>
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
        <CheckReceipts timing={timing} label={label} manual={manual}/>
      </div>
    </div>
    <Invite/>
    <a className="text-link" href="#right-count">Explore the three-read rule <IconArrowRight size={18} aria-hidden/></a>
  </section>;
}
