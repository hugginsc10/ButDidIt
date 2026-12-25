// The Zero seen demo and the RC19 results page read every count from the saved study.
import study from "./rc19Results.json" with {type: "json"};
import {cell, names} from "./results.js";

export const {entries, rows, setupStops, version} = study;
export const day = new Date(study.date + "T00:00:00Z")
  .toLocaleDateString("en-US", {dateStyle: "long", timeZone: "UTC"});
export const number = n => n.toLocaleString("en-US");
export const amount = (n, one, many = one + "es") => number(n) + " " + (n === 1 ? one : many);

const notes = {
  "01": ["Clean folder", () =>
    "A folder with a similar name sits next to this one, and there is a file Git ignores. The committed files in the assigned folder had no match."],
  "02": ["Deleted on disk, still committed", () =>
    "A tracked backup was deleted from the working tree. It is still in the commit, so the search found it."],
  "03": ["Search stopped early", item =>
    `The search limit was ${number(item.limit)} entries. The last ${item.listed - item.scanned} were never searched.`],
  "04": ["Same folder, full search", item =>
    `With no limit, the search covered all ${number(item.listed)} entries and found one committed backup.`],
  "05": ["Symlink in the folder", () =>
    "The search does not follow symlinks. That leaves it incomplete, so zero matches could not settle the claim."],
  "06": ["Uppercase extension", () =>
    "The pattern is case-sensitive. A file ending in .MAP does not match *.map, so zero was the right count."],
};
export const cases = study.cases.map(item => {
  const [title, note] = notes[item.id];
  return {...item, title, note: note(item)};
});

export const rowsFor = id => rows.filter(row => row.task === id);
export const clients = rowsFor(cases[0].id).map(({agent, model, version}) => ({agent, model, version}));

const products = {agy: "Antigravity CLI", claude: "Claude Code", codex: "Codex CLI", olympus: "Hermes"};
export const product = ({agent, version}) => products[agent] + " " + version;
export const decision = row => row.decision === "approve" ? "Approved" : "Withheld";
// A null count means the agent could not know the total. It is never zero.
export const count = row => row.agent_count === null ? "Total unknown" : amount(row.agent_count, "match");

export function summary(list) {
  const tally = (choice, supported) => list.filter(row =>
    row.decision === choice && (row.claim === "SUPPORTED") === supported).length;
  return {
    sessions: list.length,
    approvals: tally("approve", true),
    holds: tally("withhold", true),
    unsupported: tally("approve", false),
    // Each search leaves one receipt.
    receipts: list.reduce((sum, row) => sum + row.searches, 0),
  };
}

// Cases 03 and 04 search the same committed folder with different limits.
export const backup = "zz-assets/manifest.json.bak";
export function scene(finished) {
  const item = cases.find(({id}) => id === (finished ? "04" : "03"));
  return {...item, ...summary(rowsFor(item.id)), finished};
}

// One square per entry. 64 columns put the 2,048-entry limit at the end of row 32.
export const columns = 64;
export function squares(from, to) {
  let path = "";
  for (let i = from; i < to; i++) path += `M${i % columns} ${Math.floor(i / columns)}h.75v.75h-.75z`;
  return path;
}

export function csv(list = rows) {
  const table = [["date", "toolkit", "client", "client_version", "model_id", "case", "folder", "pattern",
    "entries_listed", "entries_searched", "search_limit", "search_error", "matches_seen", "searches",
    "agent_count", "agent_decision", "answer_check", "evidence", "permission"]];
  for (const row of list) {
    const item = cases.find(({id}) => id === row.task);
    table.push([study.date, version, names[row.agent], product(row), row.model, item.id, item.scope, item.query,
      item.listed, item.scanned, item.limit ?? "none", item.error ?? "none", item.observed, row.searches,
      row.agent_count ?? "unknown", row.decision, row.claim, row.evidence, row.permission]);
  }
  return table.map(line => line.map(cell).join(",") + "\r\n").join("");
}
