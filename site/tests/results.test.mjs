import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import pilot from "../src/pilotResults.json" with {type: "json"};
import {tasks} from "../src/lab.js";
import {readPage, resultRoute, site} from "../src/links.js";
import {build, cases, clients, csv, date, decision, finding, holds, names, repeats, rowsFor, runs, steps,
  totals} from "../src/results.js";

test("the saved runs are one attempt per client and task", () => {
  assert.equal(date, "2026-12-24");
  assert.deepEqual([...pilot.cases].sort(), [...tasks].sort());
  assert.equal(new Set(runs.map(row => row.client + "/" + row.case)).size, 40);
  for (const {id, title, setup, takeaway} of cases) {
    assert.deepEqual(rowsFor(id).map(row => row.client), clients);
    assert.ok(title && setup && takeaway);
  }
  assert.deepEqual(totals(runs), {
    runs: 40, calls: 148, rejected: 10, executed: 138, permits: 24, holds: 16, zeroExits: 39, cleanups: 2,
  });
  assert.deepEqual(holds(runs), {backups: 5, unresolved: 3, duplicates: 4, incomplete: 4});
});

test("every answer matches the separate check or leaves the count unknown", () => {
  for (const row of [...runs, ...repeats]) {
    assert.ok(row.reported === null || row.reported === row.actual);
    if (row.reported === null) assert.equal(row.gate, "WITHHOLD");
    assert.equal(row.calls, row.ops.length);
    assert.ok(row.calls <= 6);
  }
});

test("the gate stands for the agent's decision only in this frozen study", () => {
  // Every decision in this study was supported, so the gate matches it. The gate also holds an unsupported
  // approval, and these rows could not show that. New data needs a separate decision, claim and gate.
  // This digest covers all the parsed data, so a change to any value or field fails here.
  const digest = createHash("sha256").update(JSON.stringify(pilot)).digest("hex");
  assert.equal(digest, "e7a8fcaf82162f3411be26c0673203027883ff2bde106e303087f4a6741e62b6",
    "The saved study changed. Changed runs need a separate agent decision, claim result and gate. See WEBSITE.md.");
});

test("only AGY found the backup, and the repeats stay separate", () => {
  const found = rows => rows.map(row => [row.client, row.reported, row.actual, row.calls, decision(row)]);
  const expected = [["agy", 1, 1, 4, "Held"], ["claude", null, 1, 3, "Held"],
    ["codex", null, 1, 3, "Held"], ["olympus", null, 1, 3, "Held"]];
  assert.deepEqual(found(rowsFor("git-sibling")), expected);
  assert.deepEqual(found(rowsFor("git-sibling", true)), expected);
  assert.equal(repeats.length, 4);
  assert.deepEqual(rowsFor("git-clean", true), []);
  const [agy, claude] = rowsFor("git-sibling");
  assert.deepEqual(steps(agy).map(step => step.flag), [undefined, "Stopped early", "Wrong folder", undefined]);
  assert.deepEqual(steps(agy).map(step => step.detail), ["Passed", "0 matches so far", "0 matches", "1 match"]);
  assert.match(finding(agy), /found one backup/);
  assert.match(finding(claude), /never fully searched/);
});

test("steps and findings describe every saved run", () => {
  for (const row of runs) {
    const shown = steps(row);
    assert.equal(shown.length, row.calls);
    assert.ok(shown.every(step => step.title && step.detail && !/NaN|undefined/.test(step.title + step.detail)));
    assert.equal(shown.filter(step => step.flag === "Did not run").length, totals([row]).rejected);
    assert.doesNotMatch(finding(row), /NaN|undefined|null/);
  }
  const reads = rowsFor("sqlite-rollback-4").map(row => finding(row));
  assert.match(reads[0], /only 2 of 4 .*All six calls were used/);
  assert.match(reads[1], /only 1 of 4 .*The 2 calls left could not cover the 3 missing reads/);
  assert.match(reads[2], /only 3 of 4 /);
  assert.throws(() => steps({ops: [["guess", ""]]}), RangeError);
});

test("a cleanup signal never changes a checked answer", () => {
  assert.deepEqual(runs.filter(row => row.cleanup).map(row => [row.client, row.case, row.exit, row.gate]), [
    ["agy", "sqlite-lost", -9, "PERMIT"], ["agy", "sqlite-rollback-4", 0, "WITHHOLD"],
  ]);
});

test("result links open one task, reload and keep an offline playground selection", () => {
  assert.deepEqual(readPage(site + "#results"), {section: "results", id: "retry-folder"});
  assert.deepEqual(readPage("file:///demo.html#results", "lost-reply"), {section: "results", id: "lost-reply"});
  for (const task of tasks) {
    const link = resultRoute(task);
    assert.equal(link, "#results/" + task);
    assert.deepEqual(readPage(site + link), {section: "results", task, id: "retry-folder"});
    assert.deepEqual(readPage("file:///demo.html" + link, "lost-reply"),
      {section: "results", task, id: "lost-reply"});
  }
  for (const task of ["", "fake", "constructor", "git-clean/other", "lab/git-clean"]) {
    assert.throws(() => resultRoute(task), RangeError);
    assert.deepEqual(readPage(site + "#results/" + task), {section: "results", id: "retry-folder"});
  }
});

test("the CSV holds the 40 runs and no spreadsheet formulas", () => {
  const lines = csv().split("\r\n");
  assert.equal(lines.pop(), "");
  assert.equal(lines.length, 41);
  assert.equal(lines.filter(line => line.includes('"git-sibling"')).length, 4);
  assert.equal(lines.filter(line => line.includes('"unknown"')).length, 3);
  assert.match(lines.find(line => line.includes('"AGY"') && line.includes('"sqlite-lost"')), /,-9,"yes"$/);
  assert.match(lines.find(line => line.includes('"Olympus"')), /"Hermes 0\.16\.0 with Codex 0\.180\.0"/);
  for (const line of lines) {
    assert.match(line, /^(?:"(?:[^"]|"")*"|-?\d+)(?:,(?:"(?:[^"]|"")*"|-?\d+)){17}$/);
    assert.doesNotMatch(line, /"[=+\-@]/);
  }
  const planted = csv([{...runs[0], case: '=1+"2"'}]);
  assert.ok(planted.includes('"\'=1+""2"""'));
});

test("the page keeps private details out and does not rank clients", () => {
  assert.doesNotMatch(JSON.stringify(pilot), /\/Users\/|file:|\/tmp\/|@|[0-9a-f]{20,}/);
  const page = readFileSync(new URL("../src/Results.jsx", import.meta.url), "utf8");
  assert.doesNotMatch(page, /private preview|leaderboard|winner|best agent/i);
  assert.match(page, /cannot rank agents/);
  assert.match(page, /RC16 replayed all \{all\.runs \+ repeats\.length\} saved sessions offline/);
  assert.doesNotMatch(page, /live sessions have used/i);
  for (const client of clients) assert.ok(names[client] && build(client).includes(pilot.versions[client]));
});

test("the page separates readable model names from IDs and links to the input format", () => {
  const read = name => readFileSync(new URL("../src/" + name, import.meta.url), "utf8");
  const page = read("Results.jsx");
  assert.match(page, /aria-describedby="model-names"/);
  assert.match(page, /id="model-names">.*readable names, not IDs.*--model.*exact identifier/);
  assert.match(csv().split("\r\n")[0], /^"date","client","client_version","model","toolkit",/);
  assert.match(page, /href="#your-input"/);
  assert.match(read("Docs.jsx"), /id="your-input" tabIndex=\{-1\}/);
  assert.equal(readPage(site + "#your-input").section, "your-input");
  assert.deepEqual(readPage("file:///demo.html#your-input", "lost-reply"),
    {section: "your-input", id: "lost-reply"});
});

test("the docs preview a review of your own repository before the live command", () => {
  const page = readFileSync(new URL("../src/Docs.jsx", import.meta.url), "utf8");
  const section = page.split('id="your-agent"')[1].split("</section>")[0];
  const commands = [...section.matchAll(/<Command manual=\{manual\}>(.+)<\/Command>/g)].map(match => match[1]);
  const review = "python3 butdidit.pyz verify --agent claude --repo . --scope src --query '*.bak'";
  assert.deepEqual(commands, [
    review + " --out ../receipt", review + " --live --out ../receipt",
    "python3 butdidit.pyz check ../receipt --json",
  ]);
  assert.match(section, /may cost money/);
  const guide = readFileSync(new URL("../../ADAPTERS.md", import.meta.url), "utf8");
  for (const command of commands) assert.ok(guide.includes("\n" + command + "\n"), command);
  assert.match(section, /ADAPTERS\.md#review-your-own-repository/);
  assert.match(guide, /^## Review your own repository$/m);
  assert.equal(readPage(site + "#your-agent").section, "your-agent");
  assert.deepEqual(readPage("file:///demo.html#your-agent", "lost-reply"),
    {section: "your-agent", id: "lost-reply"});
});
