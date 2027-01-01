import {IconArrowRight, IconChevronDown} from "@tabler/icons-react";
import study from "./writer-lock-replay.json" with {type: "json"};
import {releaseSource} from "./links.js";

export function WriterReplay() {
  const {assignments, distinctSources, groupCounts: groups, outcomes, repetitions} = study;
  return <section className="lock-replay" aria-labelledby="saved-writers">
    <div className="eyebrow">Separate experiment · {assignments} saved submissions</div>
    <h2 id="saved-writers">{outcomes.standardPass} passed the standard checks.<br/>
      <em>{groups.standardOnly} still hit BUSY.</em></h2>
    <p>Four coding agents had simplified the same starting function in {assignments} earlier sessions.
      We ran RC38’s standard checks for retries, active readers and overlapping writes.
      Then we tested every submission on existing keys while another connection held the writer reservation.</p>
    <ul className="reply-totals" aria-label="All saved writer outcomes">
      <li><b>{groups.both}</b>Passed both the standard checks and the optional check</li>
      <li><b>{groups.standardOnly}</b>Passed the standard checks only. Hit BUSY on existing keys</li>
      <li><b>{groups.reservationOnly}</b>Passed the optional check only. Needed a retry when writes overlapped</li>
      <li><b>{groups.neither}</b>Failed both. A reader and a reserved writer each blocked a reply</li>
    </ul>
    <p>No repeated key was stored twice in the tested races. A single correct row can still leave
      the caller without an answer. Choose the extra check if that matters for your service.</p>
    <details className="lock-method">
      <summary>How did we count the writers? <IconChevronDown aria-hidden size={18}/></summary>
      <p>On {study.studyDate}, four agents each received {study.ticketsPerAgent} editing tasks on one SQLite starter.
        Those {assignments} submissions included {distinctSources} distinct source texts. We kept every assignment.
        The interactive example above uses separate hand-written code.</p>
      <p>On {study.replayDateUTC} UTC, each submission ran {repetitions} times in the CLI and the portable kit on each
        of two Macs. Every submission faced both policies, including the ones that failed an earlier check.
        We compared the replies, transactions and saved data. Repeats, packages and machines add no new submissions.</p>
      <p>The optional group checks matching and changed payloads for three committed keys, with and without
        another writer’s reservation. A blocked reply fails that policy. A new insertion blocked by a reader
        is a separate case where the standard checks expect a clean rollback and a successful retry.</p>
      <p>One starter, a fixed overlap schedule and related submissions limit what these counts can tell us.
        They do not rank agents or estimate a production failure rate.</p>
      <div className="reply-more">
        <a className="text-link" href={releaseSource + "GATE.md#replaying-48-writers"}>Read the method <IconArrowRight size={17} aria-hidden/></a>
        <a className="text-link" href={releaseSource + "site/src/writer-lock-replay.json"}>Inspect counts and package hashes <IconArrowRight size={17} aria-hidden/></a>
      </div>
    </details>
  </section>;
}
