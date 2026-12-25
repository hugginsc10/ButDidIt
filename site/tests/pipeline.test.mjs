import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import recording from "../.generated/pipeline.json" with {type: "json"};
import {example, readPage, repository, site} from "../src/links.js";
import {outcome, repositories, workflow} from "../src/pipeline.js";

const read = name => readFileSync(new URL("../src/" + name, import.meta.url), "utf8");

test("the recorded gate permits only the complete search that found nothing", () => {
  assert.equal(recording.scripted, true);
  assert.deepEqual(Object.keys(recording.repositories).sort(), [...repositories].sort());
  const fields = ["id", "folders", "matches", "complete", "error", "evidence", "claim", "permission", "reason"];
  const rows = repositories.flatMap(name => recording.repositories[name].map(row => {
    assert.deepEqual(Object.keys(row).sort(), [...fields].sort());
    return [name, ...fields.map(key => row[key])];
  }));
  const denied = ["denied", 3, 0, false, "access_denied", "UNKNOWN", "UNSUPPORTED", "WITHHOLD", "held"];
  assert.deepEqual(rows, [
    ["backup", ...denied],
    ["backup", "restored", 4, 1, true, null, "CONTRADICTED", "CONTRADICTED", "WITHHOLD", "held"],
    ["clean", ...denied],
    ["clean", "restored", 4, 0, true, null, "VERIFIED", "SUPPORTED", "PERMIT", "permitted"],
  ]);
});

test("the page shows recorded rows and deploys in one of four views", () => {
  const views = repositories.flatMap(name => [false, true].map(restored => outcome(name, restored)));
  assert.deepEqual(views.map(view => view.deployed), [false, false, false, true]);
  assert.deepEqual(views.map(view => view.folders.map(folder => folder.state)), [
    ["read", "read", "read", "denied"], ["read", "read", "read", "found"],
    ["read", "read", "read", "denied"], ["read", "read", "read", "read"],
  ]);
  // A visitor cannot tell the repositories apart until the search finishes.
  assert.deepEqual(views[0], views[2]);
  for (const name of repositories) {
    assert.equal(outcome(name, true).row, recording.repositories[name][1]);
  }
  assert.throws(() => outcome("constructor", true), RangeError);
});

test("the demo opens online and offline and keeps the open receipt", () => {
  assert.equal(readPage(site + "#pipeline").section, "pipeline");
  assert.deepEqual(readPage("file:///demo/ButDidIt.html#pipeline", "git-A"), {section: "pipeline", id: "git-A"});
});

test("home, docs and the demo link to each other and to the example", () => {
  const page = read("Pipeline.jsx");
  assert.equal(example, repository + "-CI-Example");
  assert.match(read("App.jsx"), /<PipelineEntry\/>/);
  assert.match(read("Docs.jsx"), /href="#pipeline"/);
  assert.match(read("Entries.jsx"), /href="#pipeline"/);
  for (const link of ['href="#home"', 'href="#docs"', "href={example}"]) {
    assert.ok(page.includes(link), link);
  }
  assert.match(page, /Deployment \(simulated\)/);
  assert.match(page, /agent’s claim are scripted/);
});

test("the copyable steps define every step they use and match the CI guide", () => {
  const defined = [...workflow.matchAll(/^- id: (\w+)$/gm)].map(match => match[1]);
  const used = [...workflow.matchAll(/steps\.(\w+)\.outputs/g)].map(match => match[1]);
  assert.deepEqual(defined, ["tree", "evidence"]);
  assert.deepEqual(used, defined);
  // Comments can differ. The steps cannot.
  const steps = text => text.split("\n").filter(line => !/^\s*#/.test(line)).join("\n");
  const guide = readFileSync(new URL("../../CI.md", import.meta.url), "utf8");
  assert.ok(steps(guide).includes(steps(workflow).replace(/^/gm, "  ")));
});

test("the recording has no receipt, revision or local path", () => {
  assert.doesNotMatch(JSON.stringify(recording), /[0-9a-f]{20,}|\/Users\/|\/tmp|\/var\//);
});
