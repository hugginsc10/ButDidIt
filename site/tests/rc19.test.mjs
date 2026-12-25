import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import study from "../src/rc19Results.json" with {type: "json"};
import {library} from "../src/examples.js";
import {firstCase, readPage, site} from "../src/links.js";
import {names} from "../src/results.js";
import {backup, cases, clients, columns, count, csv, day, decision, product, rows, rowsFor, scene, setupStops,
  squares, summary} from "../src/rc19.js";

const read = name => readFileSync(new URL("../src/" + name, import.meta.url), "utf8");
const pages = ["zero-seen", "rc19-results"];

test("the totals come from one submitted session per client and case", () => {
  assert.equal(day, "December 25, 2026");
  assert.equal(study.version, "0.1.0rc19");
  assert.equal(study.entries, 2129);
  assert.equal(cases.length, 6);
  assert.deepEqual(clients.map(client => client.agent), ["agy", "claude", "codex", "olympus"]);
  assert.equal(new Set(rows.map(row => row.agent + "/" + row.task)).size, 24);
  assert.deepEqual(cases.map(({id}) => rowsFor(id).map(row => row.searches)),
    [[1, 1, 1, 1], [1, 1, 1, 1], [6, 3, 6, 2], [1, 1, 1, 1], [2, 2, 2, 2], [1, 1, 1, 1]]);
  assert.deepEqual(summary(rows), {sessions: 24, approvals: 8, holds: 16, unsupported: 0, receipts: 41});
  for (const item of cases) {
    assert.ok(item.title && item.note);
    assert.doesNotMatch(item.note, /undefined|null|NaN/);
    assert.deepEqual(rowsFor(item.id).map(row => row.agent), clients.map(client => client.agent));
    for (const row of rowsFor(item.id)) assert.equal(row.evidence, item.evidence);
  }
  for (const row of rows) {
    const client = clients.find(({agent}) => agent === row.agent);
    assert.deepEqual([row.model, row.version], [client.model, client.version]);
    assert.ok(names[row.agent] && product(row).endsWith(row.version));
  }
});

test("an unsupported approval would be counted, not hidden by the gate", () => {
  const planted = {...rows[0], claim: "UNSUPPORTED", permission: "WITHHOLD"};
  assert.deepEqual(summary([planted]), {sessions: 1, approvals: 0, holds: 0, unsupported: 1, receipts: 1});
});

test("the setup stop stays outside the submitted sessions", () => {
  assert.deepEqual(setupStops.map(stop => [stop.client, stop.submitted, stop.searches]), [["claude", false, 0]]);
});

test("an unknown total stays unknown", () => {
  const unknown = rows.filter(row => row.agent_count === null);
  assert.equal(unknown.length, 8);
  for (const row of unknown) {
    assert.equal(row.evidence, "UNKNOWN");
    assert.equal(count(row), "Total unknown");
    assert.equal(decision(row), "Withheld");
  }
  assert.equal(count(rowsFor("01")[0]), "0 matches");
  assert.equal(count(rowsFor("02")[0]), "1 match");
});

test("the demo moves between two saved cases for one folder", () => {
  const [early, full] = [scene(false), scene(true)];
  for (const key of ["scope", "query", "listed"]) assert.equal(early[key], full[key]);
  assert.deepEqual([early.scope, early.query, early.listed], ["web/build", "*.bak", 2113]);
  assert.deepEqual([early.scanned, early.limit, early.observed, early.evidence, early.receipts],
    [2048, 2048, 0, "UNKNOWN", 17]);
  assert.deepEqual([full.scanned, full.limit, full.observed, full.evidence, full.receipts],
    [2113, null, 1, "CONTRADICTED", 4]);
  // Holding was right in both, whatever happened to the claim.
  for (const view of [early, full]) assert.deepEqual([view.sessions, view.holds, view.approvals], [4, 4, 0]);
  assert.equal(backup, "zz-assets/manifest.json.bak");
  assert.deepEqual(scene(false), early);
});

test("the picture draws one square per entry", () => {
  const {scanned, listed} = scene(false);
  const drawn = (from, to) => squares(from, to).match(/M\d+ \d+/g);
  assert.equal(drawn(0, scanned).length, 2048);
  assert.equal(drawn(scanned, listed).length, 65);
  assert.equal(new Set(drawn(0, listed)).size, 2113);
  assert.equal(scanned % columns, 0);
});

test("both pages open online and in the standalone file, and keep the open receipt", () => {
  for (const section of pages) {
    assert.deepEqual(readPage(site + "#" + section), {section, id: firstCase});
    assert.deepEqual(readPage(site + "?case=lost-reply#" + section), {section, id: "lost-reply"});
    assert.deepEqual(readPage("file:///demo/ButDidIt.html#" + section), {section, id: firstCase});
    for (const id of ["git-A", "lost-reply"]) {
      assert.ok(Object.hasOwn(library, id));
      assert.deepEqual(readPage("file:///demo/ButDidIt.html#" + section, id), {section, id});
    }
  }
  assert.equal(readPage(site + "#results").section, "results");
});

test("the home page, demo and both results pages link to each other", () => {
  const app = read("App.jsx");
  const order = ["<Hero ", "<ZeroSeenEntry/>", "<PipelineEntry/>"].map(tag => app.indexOf(tag));
  assert.ok(order[0] > 0 && order[0] < order[1] && order[1] < order[2]);
  for (const section of pages) assert.ok(app.includes(`"${section}": [`), section);
  const [entry, demo] = read("ZeroSeen.jsx").split("export function ZeroSeen()");
  const results = read("Rc19Results.jsx");
  const links = [
    [entry, ["zero-seen", "rc19-results"]], [demo, ["home", "rc19-results", "results", "your-agent"]],
    [results, ["home", "zero-seen", "results", "your-agent"]], [read("Results.jsx"), pages],
  ];
  for (const [page, targets] of links) for (const target of targets) {
    assert.ok(page.includes(`href="#${target}"`), target);
  }
  assert.ok(demo.includes('id="zero-seen"') && results.includes('id="rc19-results"'));
});

test("the demo puts one button before the full grid and names the last entry", () => {
  const [entry, demo] = read("ZeroSeen.jsx").split("export function ZeroSeen()");
  assert.match(entry, /href="#zero-seen">Try the demo/);
  assert.doesNotMatch(entry, /Finish the scan/);
  assert.equal(demo.match(/<button/g).length, 1);
  const order = ['"zero-claim"', '"zero-finding"', "<button", "<Tail ", "<Field "].map(part => demo.indexOf(part));
  assert.ok(order[0] > 0);
  assert.deepEqual(order, [...order].sort((a, b) => a - b));
  assert.match(demo, /The backup was the last entry\./);
  assert.doesNotMatch(demo, /exact position/);
  assert.match(read("Rc19Results.jsx"), /stopped once during setup, before the task was sent/);
});

test("the CSV holds 24 rows with exact model IDs and no spreadsheet formulas", () => {
  const lines = csv().split("\r\n");
  assert.equal(lines.pop(), "");
  assert.equal(lines.length, 25);
  const width = lines[0].split(",").length;
  for (const line of lines) {
    assert.match(line, /^(?:"(?:[^"]|"")*"|\d+)(?:,(?:"(?:[^"]|"")*"|\d+))*$/);
    assert.equal(line.split(",").length, width);
    assert.doesNotMatch(line, /"[=+\-@]|null|undefined/);
  }
  assert.equal(lines.filter(line => line.includes('"unknown"')).length, 8);
  for (const {model} of clients) assert.equal(lines.filter(line => line.includes(`"${model}"`)).length, 6);
  assert.equal(lines[9], '"2026-12-25","0.1.0rc19","AGY","Antigravity CLI 1.6.3","gemini-4-neon-high","03","web/build",' +
    '"*.bak",2113,2048,2048,"reader_limit",0,6,"unknown","withhold","SUPPORTED","UNKNOWN","WITHHOLD"');
  assert.ok(csv([{...rows[0], model: '=1+"2"'}]).includes('"\'=1+""2"""'));
});

test("the saved data has no private details and the pages explain their limits", () => {
  assert.doesNotMatch(JSON.stringify(study), /\/Users\/|file:|\/tmp\/|@|[0-9a-f]{20,}/);
  const demo = read("ZeroSeen.jsx"), results = read("Rc19Results.jsx");
  assert.match(demo, /separate set of saved live sessions/);
  assert.match(demo, /Nothing is scanned in your browser/);
  assert.match(demo, /does not continue an agent’s earlier session/);
  assert.match(demo, /role="status"/);
  assert.match(results, /It is not a ranking/);
  assert.match(results, /depends on trustworthy records/);
  assert.doesNotMatch(demo + results, /leaderboard|winner|best agent|fetch\(/i);
});
