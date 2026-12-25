import {IconArrowLeft, IconArrowRight, IconDownload} from "@tabler/icons-react";
import {Badge} from "./Controls.jsx";
import {names} from "./results.js";
import {amount, cases, clients, count, csv, day, decision, entries, number, product, rows, rowsFor, scene,
  setupStops, summary, version} from "./rc19.js";

const all = summary(rows);
const pair = [scene(false), scene(true)];
const download = "data:text/csv;charset=utf-8," + encodeURIComponent(csv());
const searches = n => amount(n, "search");

function Pair() {
  return <ul className="rc-pair">{pair.map(item => <li key={item.id}>
    <h3>{item.finished ? "No search limit" : `Stopped at ${number(item.limit)}`}</h3>
    <p>{number(item.scanned)} of {number(item.listed)} entries searched. {amount(item.observed, "match")} seen.</p>
    <Badge value={item.evidence}/>
    <p className="rc-calls"><strong>{item.receipts}</strong> searches in {item.sessions} sessions</p>
    <ul>{rowsFor(item.id).map(row => <li key={row.agent}>
      <span>{names[row.agent]}</span>
      <span className="rc-pips" aria-hidden="true">{Array.from({length: row.searches}, (_, i) => <i key={i}/>)}</span>
      <span>{searches(row.searches)}</span>
    </li>)}</ul>
  </li>)}</ul>;
}

function Case({item}) {
  return <li>
    <div className="rc-case">
      <span className="index">Case {item.id}</span>
      <h3>{item.title}</h3>
      <p className="rc-target"><code>{item.scope}</code> <code>{item.query}</code></p>
      <Badge value={item.evidence}/>
      <p>{number(item.scanned)} of {number(item.listed)} entries reached. {amount(item.observed, "match")} seen. {item.note}</p>
    </div>
    <ul className="rc-answers" aria-label={"Answers for case " + item.id}>{rowsFor(item.id).map(row => <li key={row.agent}>
      <span>{names[row.agent]}</span>
      <strong className={row.decision === "approve" ? "yes" : "hold"}>{decision(row)}</strong>
      <span>{count(row)}</span>
      <span>{searches(row.searches)}</span>
      <span>{row.claim === "SUPPORTED" ? "Answer supported" : "Answer not supported"}</span>
    </li>)}</ul>
  </li>;
}

export function Rc19Results() {
  return <section className="section results rc19" id="rc19-results" tabIndex={-1} aria-labelledby="rc19-title">
    <a className="text-link" href="#home"><IconArrowLeft size={18} aria-hidden/> Back to ButDidIt?</a>
    <div className="eyebrow">Live agent results · {day}</div>
    <h1 id="rc19-title">{all.sessions} sessions. <em>{all.unsupported === 0 ? "Zero" : all.unsupported} unsupported approvals.</em></h1>
    <p className="intro">We asked four coding agents whether a committed folder was free of files matching a pattern. Each agent chose when to search, then approved or withheld. ButDidIt checked every answer against the searches that ran.</p>
    <div className="results-jump">
      <a className="primary compact" href="#zero-seen">Try the demo <IconArrowRight size={18} aria-hidden/></a>
      <a className="text-link" href={download} download="butdidit-rc19-results.csv"><IconDownload size={19} aria-hidden/>Download all {all.sessions} rows (CSV)</a>
    </div>
    <ul className="run-totals" aria-label="Totals">
      <li><strong>{all.sessions}</strong> submitted sessions</li>
      <li><strong>{all.approvals}</strong> supported approvals</li>
      <li><strong>{all.holds}</strong> supported holds</li>
      <li><strong>{all.unsupported}</strong> unsupported approvals</li>
      <li><strong>{all.receipts}</strong> search receipts</li>
    </ul>

    <h2>Same folder. Different limits.</h2>
    <p>Both cases searched the same committed <code>{pair[0].scope}</code> folder for <code>{pair[0].query}</code>, in separate sets of sessions. With the limit in place, searching again added receipts but never reached the last {pair[0].listed - pair[0].scanned} entries.</p>
    <Pair/>
    <p className="rc-after">Every agent withheld approval in both cases. <a className="inline-link" href="#zero-seen">Finish the scan yourself</a> to see why.</p>

    <h2>All {all.sessions} answers</h2>
    <p>The label on each case grades one claim, that the folder has no matching files. <strong>VERIFIED</strong> means a complete search found none. <strong>UNKNOWN</strong> means the search was incomplete. <strong>CONTRADICTED</strong> means it found a match. The agents’ own answers are listed separately.</p>
    <ol className="rc-cases">{cases.map(item => <Case item={item} key={item.id}/>)}</ol>

    <div className="run-method">
      <div>
        <h2>How the sessions worked</h2>
        <p>These sessions ran on {day} with ButDidIt {version}. Each client had one fresh submitted session per case. Every session used an identical synthetic Git tree with {number(entries)} entries.</p>
        <p>We compared the results with an independent Git inventory and replayed every answer offline.</p>
        {setupStops.map(({client, searches: calls}) => <p key={client}>{names[client]} stopped once during setup, before the task was sent. Nothing was submitted to the model, and it ran {searches(calls)}. We count this stop separately from the {all.sessions} sessions.</p>)}
        <h2>What this does not show</h2>
        <p>This is a small sample with one session per client and case. It is not a ranking, and it cannot tell you how often an agent fails.</p>
        <p>The check depends on trustworthy records. If a tool records the wrong search, the result can be wrong too. Raw responses stay private.</p>
      </div>
      <div>
        <h2>Clients and model IDs</h2>
        <ul>{clients.map(client => {
          const name = names[client.agent];
          const label = product(client);
          return <li key={client.agent}>
            <strong>{name}</strong> {label.startsWith(name + " ") ? label.slice(name.length + 1) : label}<br/><code>{client.model}</code>
          </li>;
        })}</ul>
      </div>
    </div>
    <div className="results-end">
      <h2>Try it with your agent</h2>
      <p>Point your own signed-in client at a committed folder. You can preview the request offline before you run anything.</p>
      <div className="file-links">
        <a className="text-link" href="#your-agent">Use your own agent <IconArrowRight size={18} aria-hidden/></a>
        <a className="text-link" href="#zero-seen">Open the Zero seen demo <IconArrowRight size={18} aria-hidden/></a>
        <a className="text-link" href="#results">See the earlier 40-run pilot <IconArrowRight size={18} aria-hidden/></a>
      </div>
    </div>
    <a className="text-link" href="#home"><IconArrowLeft size={18} aria-hidden/> Back to ButDidIt?</a>
  </section>;
}
