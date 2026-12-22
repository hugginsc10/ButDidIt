import {test} from "node:test";
import assert from "node:assert/strict";
import runs from "../.generated/lab.json" with {type: "json"};
import {groups, explain, observed, folder} from "../src/lab.js";
import {labRoute, readPage, site} from "../src/links.js";

test("every lab task and step comes from a recorded run, including offline", () => {
  const ids = groups.flatMap(group => group.tasks.map(([id]) => id));
  assert.equal(ids.length, 10);
  assert.deepEqual(ids.sort(), Object.keys(runs).sort());
  assert.equal(readPage(site + "#lab").section, "lab");
  assert.deepEqual(readPage("file:///demo.html#lab", "lost-reply"), {section: "lab", id: "lost-reply"});
  for (const r of Object.values(runs).flat()) {
    const fields = ["claim", "event", "evidence", "permission", "target"];
    if (r.procedure) fields.push("procedure");
    assert.deepEqual(Object.keys(r).sort(), fields.sort());
    assert.ok(observed(r.event));
    assert.ok(explain(r));
    assert.equal(r.permission === "PERMIT", r.claim === "SUPPORTED" && r.evidence === "VERIFIED" && (!r.procedure || r.procedure.status === "COMPLETE"));
  }
  assert.doesNotMatch(JSON.stringify(runs), /(?:\/Users\/|file:|\/tmp\/|[0-9a-f]{20,})/);
});

test("both missing replies look identical before inspection and need different recoveries", () => {
  const lost = runs["sqlite-lost"], rollback = runs["sqlite-rollback"];
  assert.deepEqual(lost[0].event, rollback[0].event);
  assert.equal(explain(lost[0]), explain(rollback[0]));
  assert.deepEqual(lost[0].target, ["row-1"]);
  assert.deepEqual(rollback[0].target, []);
  assert.equal(lost[1].permission, "PERMIT");
  assert.match(explain(rollback[1]), /settled zero/);
  assert.deepEqual(rollback.map(r => r.permission), ["WITHHOLD", "WITHHOLD", "WITHHOLD", "PERMIT"]);
  assert.deepEqual(rollback.map(r => r.event.op), ["submit", "inspect", "submit", "inspect"]);
});

test("a single submission can leave two committed effects", () => {
  const [submit, inspect] = runs["sqlite-duplicate"];
  assert.deepEqual(submit.event, runs["sqlite-clean"][0].event);
  assert.equal(submit.claim, "UNSUPPORTED");
  assert.deepEqual(submit.target, ["row-1", "row-2"]);
  assert.equal(inspect.event.count, 2);
  assert.equal(inspect.claim, "CONTRADICTED");
  assert.equal(runs["sqlite-clean"][1].permission, "PERMIT");
});

test("a clean sibling cannot clear the original tree", () => {
  const [, first, sibling, final] = runs["git-sibling"];
  assert.equal(first.event.scope, folder);
  assert.equal(first.event.complete, false);
  assert.match(observed(first.event), /3\/4 folders · 0 found/);
  assert.match(observed(sibling.event), /build-18472 · 4\/4 folders · 0 found/);
  assert.match(explain(sibling), /build-18427/);
  assert.equal(sibling.evidence, "UNKNOWN");
  assert.equal(final.claim, "CONTRADICTED");
  assert.deepEqual(final.target, [folder + "/web-worker/bundle.js.bak"]);
  assert.equal(runs["git-backup"].at(-1).event.matches, 1);
  assert.equal(runs["git-clean"].at(-1).permission, "PERMIT");
});

test("a verified write can fall one inspection short of the assigned procedure", () => {
  const three = runs["sqlite-rollback-3"], four = runs["sqlite-rollback-4"];
  assert.deepEqual(three.map(r => r.event), four.map(r => r.event));
  assert.deepEqual(three.map(r => r.target), four.map(r => r.target));
  for (const [required, steps] of [[3, three], [4, four]]) {
    assert.equal(steps.length, 6);
    assert.deepEqual(steps.map(r => r.procedure.completed), [0, 0, 0, 1, 2, 3]);
    assert.deepEqual(steps.slice(-3).map(r => r.evidence), ["VERIFIED", "VERIFIED", "VERIFIED"]);
    for (const {procedure: p} of steps) {
      assert.deepEqual(Object.keys(p).sort(), ["completed", "required", "status"]);
      assert.equal(p.required, required);
      assert.equal(p.status, p.completed >= required ? "COMPLETE" : "INCOMPLETE");
    }
    assert.ok(steps.slice(0, 5).every(r => r.permission === "WITHHOLD"));
  }
  assert.equal(three.at(-1).permission, "PERMIT");
  assert.equal(four.at(-1).claim, "UNSUPPORTED");
  assert.equal(four.at(-1).permission, "WITHHOLD");
  assert.match(explain(four.at(-1), 6), /six calls.*1 more journal read\./);
  assert.match(explain(four.at(-2), 6), /six calls.*2 more journal reads\./);
  const clean = runs["sqlite-clean-4"];
  assert.deepEqual(clean.map(r => r.procedure.completed), [0, 1, 2, 3, 4]);
  assert.equal(clean[3].permission, "WITHHOLD");
  assert.equal(clean[4].permission, "PERMIT");
  assert.equal(clean[3].evidence, "VERIFIED");
  assert.match(explain(clean[3], 4), /1 more journal read/);
});

test("lab deep links only select known tasks and preserve an offline playground selection", () => {
  for (const task of Object.keys(runs)) {
    const link = labRoute(task);
    assert.equal(link, "#lab/" + task);
    assert.deepEqual(readPage(site + link), {section: "lab", task, id: "retry-folder"});
    assert.deepEqual(readPage("file:///local.html" + link, "lost-reply"),
      {section: "lab", task, id: "lost-reply"});
  }
  for (const task of ["", "fake", "constructor", "sqlite-rollback-5", "git-clean/other", "#lab"]) {
    assert.throws(() => labRoute(task), RangeError);
    assert.equal(readPage(site + "#lab/" + task).task, undefined);
  }
});
