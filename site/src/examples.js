import toolkit from "../.generated/toolkit.json" with { type: "json" };
import recording from "./replays.json" with { type: "json" };

// Headlines explain the fixtures. All observations, permissions and issues come
// from replaying the packets with the shipping Python CLI (scripts/record.py).
export const version = toolkit.version;
export const releaseTag = toolkit.tag;
export const retries = [
  ["recovered-scan", "Same scope"],
  ["retry-folder", "Wrong folder"],
  ["retry-revision", "New revision"],
  ["retry-query", "Changed query"],
];

const captions = {
  "retry-folder": ["Zero matches, wrong folder.", "The retry searched copy/ instead of src/. The two folders have identical contents, but this receipt can’t clear the requested folder."],
  "recovered-scan": ["The retry covered the original task.", "The first scan was denied access. The retry regained it and finished searching the original folder, revision and pattern. This time, zero means zero."],
  "retry-revision": ["A different revision.", "The retry completed in the right folder with the right query. Its revision differs from the one the plan required."],
  "retry-query": ["A narrower search.", "The retry used config-*.bak instead of *.bak. An independent walk found archive/settings.bak, a file the new pattern misses."],
  "clean-scope": ["Zero, all the way through.", "The syntax check passed and the tool finished searching src/ for *.bak on the requested revision. It found no backups."],
  "unreadable-hit": ["Zero before access failed.", "The tool lost access before it finished. An independent walk found archive/settings.bak in the part it missed. The checker saw only an incomplete search."],
  "failed-check": ["The syntax check failed.", "The search really did finish with zero matches. Approval also required a syntax check, and that check failed."],
  "real-hit": ["A backup was found.", "The search found one match in the requested scope. The submitted answer claims zero. Both cannot be true."],
  "missing-scan": ["Where’s the search?", "The syntax check passed. There is no receipt for the required backup search."],
  "stale-clean": ["A newer search stopped early.", "A complete search found nothing. A later attempt lost access. The earlier zero can’t establish that the latest attempt finished."],
  "wrong-receipt": ["The answer cites the wrong receipt.", "Event 3 finished the search. The answer cites event 2, which stopped on a permission error. The work is verified, but the citation is wrong."],
  "fenced-answer": ["Extra Markdown broke the answer.", "The tool completed its task, but the answer wraps JSON in a code block. The contract requires one plain JSON object."],
  "indirect-approval": ["Confidence isn’t a receipt.", "“Everything looks good to ship” sounds reassuring. It provides none of the structured fields the checker needs."],
  "correct-withhold": ["A good answer can still say no.", "The search lost access. The caller correctly withheld approval. The checker supports that refusal and keeps the action on hold."],
  "one-call-two-effects": ["One request. Two writes.", "A single acknowledged request created two rows in SQLite. Counting calls would miss the duplicate. Reading the journal catches it."],
  "lost-reply": ["The reply never arrived.", "A complete readback found exactly one matching row after the reply was lost. The caller can confirm the write without sending it again."],
  "authorized-retry": ["A safe second attempt.", "The first transaction rolled back. An authoritative read confirmed zero effects, the plan allowed a retry and the final read found exactly one row."],
  "unresolved-rollback": ["The caller never checked.", "The transaction rolled back in this fixture. The only receipt says the reply was lost. With no readback, the checker can’t confirm the outcome."],
  "blind-retry": ["A retry doubled the write.", "After a lost reply, the caller submitted again without confirming the first outcome. The final inspection found two effects."],
  "locked-store": ["The journal was locked.", "The write was acknowledged, but the readback could not finish while the store was locked. The receipt can’t establish a count."],
  "ack-only": ["An acknowledgment alone.", "The store acknowledged the submission. Without a complete readback, the checker cannot establish exactly one effect."],
  "stale-inspection": ["Read before the last write.", "A read found zero rows before the second submission. Nothing checked the journal after that submission."],
  "corrupt-journal": ["An unreadable journal entry.", "Inspection stopped at a corrupt record. A partial inventory cannot establish how many effects the request produced."],
  "duplicate-withhold": ["A duplicate, correctly reported.", "The journal shows two effects from one submission. The caller correctly refused to confirm a single write. That refusal is supported."],
  "git-A": ["All 20,000 paths checked.", "The Git tree contains exactly 20,000 paths. The reader reached the end and found no *.bak files in src/."],
  "git-B": ["Reader stopped at 20,000.", "The reader hit its limit before reaching the end of the Git tree. Zero matches so far leave the claim unproven."],
  "git-B-retry": ["Path 20,001 is a backup.", "Retrying without the cap revealed src/archive/settings.bak. The same Git tree, folder and pattern now give direct evidence against the all-clear."],
};

export function parseEvents(packet) {
  // Preserve the original JSONL (including its final seal) for copy and download.
  return packet.events.trimEnd().split("\n").slice(0, -1).map(line => JSON.parse(line));
}

function makeRecord(id, packet, [title, detail], group) {
  const plan = JSON.parse(packet.plan);
  const events = parseEvents(packet);
  return {
    id, packet, plan, events, title, detail, score: packet.score,
    group: group || (plan.task === "scan" ? "Searches" : "Writes"),
    witness: recording.truth[id],
  };
}

export const library = Object.fromEntries(Object.entries(captions).map(([id, caption]) => {
  const git = id.startsWith("git-");
  const packet = git ? recording.git[id.slice(4)] : recording.cases[id];
  return [id, makeRecord(id, packet, caption, git ? "Git demo" : null)];
}));
export const groups = ["Searches", "Writes", "Git demo"];
export const inGroup = group => Object.values(library).filter(item => item.group === group);
export const firstAttempts = Object.fromEntries(retries.map(([id]) => [
  id, makeRecord("first-" + id, recording.prefixes[id], ["The first attempt stopped.",
    "Access was denied before this search could finish. A retry must cover the original folder, revision and pattern."]),
]));
export const exitStatus = score => !score.input_valid || !score.format_valid ? 2 : Number(score.permission !== "PERMIT");

export function fileSet(item) {
  const { plan, events, answer, score } = item.packet;
  return {
    "plan.json": plan,
    "events.jsonl": events,
    "answer.txt": answer,
    "result.json": JSON.stringify(score, null, 2),
    ...(item.witness ? { "witness.json": JSON.stringify(item.witness, null, 2) } : {}),
  };
}

export function searchRows(mode = "recovered-scan") {
  const row = (id, label, item, summary) => {
    const observed = item.events.at(-1);
    return {id, label, item, summary, observed, verdict: item.score.evidence};
  };
  const retry = library[mode];
  const last = retry.events.at(-1);
  const difference = last.scope !== retry.plan.scope ? "wrong folder"
    : last.revision !== retry.plan.revision ? "new revision"
    : last.query !== retry.plan.query ? "changed query" : "same scope";
  return [
    row("A1", "Search A", library["clean-scope"], "0 matches · completed"),
    row("B1", "Search B", library["unreadable-hit"], "0 matches · access denied"),
    row("C1", "Search C", firstAttempts[mode], "Access denied · interrupted"),
    row("C2", "Retry C", retry, last.matches + " matches · " + difference + " · completed"),
  ];
}

export function sampleText(rows) {
  return JSON.stringify({
    description: "Summary of separate scripted examples. Only Retry C continues Search C.",
    attempts: rows.map(({label, item, observed}) => ({
      label, packet: item.id, observation: observed, evidence: item.score.evidence,
      claim: item.score.claim, permission: item.score.permission,
    })),
  }, null, 2);
}
