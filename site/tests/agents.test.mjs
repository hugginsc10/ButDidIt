import {test} from "node:test";
import assert from "node:assert/strict";
import runs from "../.generated/lab.json" with {type: "json"};
import toolkit from "../.generated/toolkit.json" with {type: "json"};
import {recipe, runners} from "../src/agents.js";

test("agent recipes compare different clients on the same task in fresh directories", () => {
  const ids = runners.map(([id]) => id);
  assert.deepEqual(ids.slice().sort(), ["agy", "claude", "codex", "olympus"]);
  assert.deepEqual(Object.keys(toolkit.clients).sort(), ids.slice().sort());
  for (const version of Object.values(toolkit.clients)) assert.match(version, /^\d+\.\d+\.\d+$/);
  const root = "python3 butdidit.pyz ";
  const folders = new Set();
  for (const task of Object.keys(runs)) for (const a of ids) for (const b of ids) {
    if (a === b) {
      assert.throws(() => recipe(a, task, b), RangeError);
      continue;
    }
    const left = a + "-" + task, right = b + "-" + task;
    folders.add(left);
    assert.deepEqual(recipe(a, task, b), {
      doctor: root + "agent doctor " + a,
      run: root + "agent run " + a + " " + task + " " + left,
      verify: root + "lab verify " + left + " --case " + task,
      secondDoctor: root + "agent doctor " + b,
      secondRun: root + "agent run " + b + " " + task + " " + right,
      secondVerify: root + "lab verify " + right + " --case " + task,
      compare: root + "lab compare " + left + " " + right + " --case " + task,
    });
  }
  assert.equal(folders.size, 40);
});

test("the command builder rejects values outside the published menus", () => {
  for (const value of ["", "other", "toString", "--help", "git-clean\n", "codex ", ["agy"]]) {
    assert.throws(() => recipe(value, "git-clean", "agy"), RangeError);
    assert.throws(() => recipe("codex", value, "agy"), RangeError);
    assert.throws(() => recipe("codex", "git-clean", value), RangeError);
  }
});
