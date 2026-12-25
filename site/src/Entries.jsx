// Home page links to two demos. The demos themselves load on demand.
import {IconArrowRight} from "@tabler/icons-react";
import {columns, number, rows, scene, squares, summary} from "./rc19.js";

export const {scanned, listed} = scene(false);
export const unread = listed - scanned;
export const total = summary(rows).sessions;
const paths = {
  searched: squares(0, scanned),
  unread: squares(scanned, listed),
  rest: squares(scanned, listed - 1),
  match: squares(listed - 1, listed),
};
const viewBox = `-.2 -.2 ${columns + .15} ${Math.ceil(listed / columns) + 1.6}`;

export function Field({finished = false}) {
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

export function PipelineEntry() {
  return <a className="pipeline-entry" href="#pipeline">
    <span><b>Would you let this agent deploy to production?</b>
      <span>It says “No backups found.” It searched three of four folders.</span></span>
    <span className="pipeline-go">Try the CI gate <IconArrowRight size={20} aria-hidden/></span>
  </a>;
}
