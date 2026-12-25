import {useState} from "react";
import {IconArrowLeft, IconArrowRight, IconEyeOff, IconFile, IconPlayerPlay, IconRefresh} from "@tabler/icons-react";
import {Badge} from "./Controls.jsx";
import {amount, backup, columns, day, number, rows, scene, squares, summary} from "./rc19.js";

const early = scene(false);
const complete = scene(true);
const {scanned, listed} = early;
const unread = listed - scanned;
const total = summary(rows).sessions;
const paths = {
  searched: squares(0, scanned),
  unread: squares(scanned, listed),
  rest: squares(scanned, listed - 1),
  match: squares(listed - 1, listed),
};
const viewBox = `-.2 -.2 ${columns + .15} ${Math.ceil(listed / columns) + 1.6}`;

function Field({finished = false}) {
  const label = finished ? `All ${number(listed)} entries searched. The last entry is the backup.`
    : `${number(scanned)} of ${number(listed)} entries searched. The last ${unread} were not.`;
  return <svg className="zero-field" viewBox={viewBox} role="img" aria-label={label}>
    <path className="searched" d={paths.searched}/>
    {!finished && <path className="cut" d={`M0 ${scanned / columns + .57}h${columns - .25}`}/>}
    <g transform="translate(0 1.4)">
      {finished ? <><path className="searched" d={paths.rest}/><path className="match" d={paths.match}/></>
        : <path className="unread" d={paths.unread}/>}
    </g>
  </svg>;
}

function Tail({finished}) {
  return <div className={"zero-tail" + (finished ? " done" : "")} aria-hidden="true">
    {Array.from({length: unread}, (_, i) => <i key={i} style={{animationDelay: i * 5 + "ms"}}>
      {finished && i === unread - 1 && <IconFile stroke={2.2}/>}
    </i>)}
  </div>;
}

export function ZeroSeenEntry() {
  return <section className="zero-entry" aria-labelledby="zero-entry-title">
    <div>
      <div className="eyebrow">Interactive demo · Saved live results</div>
      <h2 id="zero-entry-title"><span>Zero seen.</span> <em>One was there.</em></h2>
      <p>A search covered {number(scanned)} of {number(listed)} entries and saw no backup files. What was in the last {unread}?</p>
      <div className="zero-links">
        <a className="primary" href="#zero-seen">Try the demo <IconArrowRight size={20} aria-hidden/></a>
        <a className="text-link" href="#rc19-results">See all {total} sessions</a>
      </div>
    </div>
    <Field/>
  </section>;
}

export function ZeroSeen() {
  const [finished, setFinished] = useState(false);
  const view = finished ? complete : early;
  const done = finished ? " done" : "";
  return <section id="zero-seen" className="section zero" aria-labelledby="zero-title" tabIndex={-1}>
    <div className="zero-top">
      <a className="text-link" href="#home"><IconArrowLeft size={18} aria-hidden/>Overview</a>
      <div className="eyebrow">Saved live results</div>
    </div>
    <h1 id="zero-title"><span>Zero seen.</span> <em>One was there.</em></h1>
    <p className="intro">Four coding agents looked for backup files. Their search stopped early.</p>
    <div className="zero-console">
      <div className="zero-stage">
        <div>
          <p className="zero-claim"><span>Claim to check</span>“There are no <code>.bak</code> files.”</p>
          <dl className={"zero-finding" + done}>
            <div><dt>Matches seen</dt><dd>{view.observed}</dd></div>
            <div><dt>The claim is</dt><dd><Badge value={view.evidence}/></dd></div>
          </dl>
          <button type="button" className="primary" onClick={() => setFinished(!finished)}>
            {finished ? <IconRefresh size={20} aria-hidden/> : <IconPlayerPlay size={20} aria-hidden/>}
            {finished ? "Start again" : "Finish the scan"}
          </button>
        </div>
        <div className="zero-close">
          <p className="zero-count">Last <strong>{unread}</strong> entries, {finished ? "searched" : "never searched"}</p>
          <Tail finished={finished}/>
          <div className={"zero-file" + done}>
            {finished ? <IconFile size={20} aria-hidden/> : <IconEyeOff size={20} aria-hidden/>}
            <p><strong>{finished ? <code>{backup}</code> : "The search stopped before these."}</strong> {finished
              ? "The backup was the last entry." : "A backup could still be here."}</p>
          </div>
        </div>
        <p className="zero-source">Nothing is scanned in your browser. {finished ? "This is" : "The button opens"} a separate set of saved live sessions with no search limit.</p>
      </div>
      <p className="sr-only" role="status">{finished ? "Full scan shown." : "Stopped scan shown."} {number(view.scanned)} of {number(listed)} entries
        searched. {amount(view.observed, "match")} seen{finished && `, ${backup}. The backup was the last entry`}. The claim is {view.evidence}. {view.holds} of {view.sessions} agents
        correctly withheld approval.</p>
      <div className="zero-map">
        <div>
          <p className="zero-count"><strong>{number(view.scanned)}</strong> of {number(listed)} entries searched</p>
          <Field finished={finished}/>
          <p className="zero-key">{finished ? "Filled squares were searched. The search finished."
            : "Filled squares were searched. The dashed line is where the search stopped."}</p>
        </div>
        <div>
          <div className={"zero-why" + done}>
            <h2>{finished ? "One match settles it." : "Zero so far is not zero."}</h2>
            <p>{finished
              ? "The claim that there are no .bak files is false. The agents reported the match and correctly withheld approval."
              : "The search saw no matches before it stopped. The agents left the total unknown and correctly withheld approval."}</p>
          </div>
          <dl className="zero-results">
            <div><dt>Agents’ decision</dt><dd>{view.holds} of {view.sessions} withheld</dd></div>
            <div><dt>Searches by all {view.sessions}</dt><dd>{view.receipts}</dd></div>
          </dl>
          <p className="zero-target">Folder <code>{view.scope}</code> &nbsp; Pattern <code>{view.query}</code></p>
        </div>
      </div>
    </div>
    <div className="zero-notes">
      <div>
        <h2>Why the answer changes</h2>
        <p>The committed folder is the same in both cases. The coverage is different. The backup was entry number {number(listed)}, the very last. The first search stopped {unread} entries short.</p>
        <p>The full search reached it, so <strong>UNKNOWN</strong> became <strong>CONTRADICTED</strong>.</p>
      </div>
      <div>
        <h2>The claim and the decision</h2>
        <p>Those labels describe the claim “There are no <code>.bak</code> files.” They do not grade the agents.</p>
        <p>No agent made that claim here. All {early.holds} withheld approval on the partial search, and all {complete.holds} withheld it on the full one. Both decisions were right.</p>
      </div>
      <div>
        <h2>Two sets of sessions</h2>
        <p>Each client started a fresh session for each case on {day}. One case had a limit of {number(early.limit)} entries. The other had none.</p>
        <p>The full scan does not continue an agent’s earlier session.</p>
      </div>
    </div>
    <div className="zero-end">
      <h2>Check your own repository</h2>
      <p>Ask your agent about a committed folder, then compare its answer with the searches that ran.</p>
      <div className="zero-links">
        <a className="primary" href="#your-agent">Use your own agent <IconArrowRight size={20} aria-hidden/></a>
        <a className="text-link" href="#rc19-results">See all {total} sessions</a>
        <a className="text-link" href="#results">See the earlier pilot</a>
      </div>
    </div>
  </section>;
}
