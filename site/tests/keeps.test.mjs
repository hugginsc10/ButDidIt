import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {rounds} from "../src/challenge.js";
import kits from "../.generated/keeps.json" with {type: "json"};

test("every challenge case belongs to exactly one test with an opposite decision", () => {
  const seen = new Set();
  assert.equal(kits.length, 5);
  for (const kit of kits) {
    assert.match(kit.path, /^files\/keep-[a-z-]+\.zip$/);
    assert.equal(kit.filename, "test_butdidit_" + kit.key + ".py");
    assert.ok(readFileSync(new URL("../public/" + kit.path, import.meta.url)).length > 0);
    const cases = [kit.permit, kit.withhold].map(([id, note], i) => {
      assert.ok(!seen.has(id), "A case appears twice");
      seen.add(id);
      const item = rounds.find(x => x.id === id);
      assert.equal(item.score.permission, i === 0 ? "PERMIT" : "WITHHOLD");
      assert.ok(note && kit.test.includes(note));
      return item;
    });
    assert.equal(cases[0].plan.task, cases[1].plan.task);
    assert.match(kit.test, /def your_gate\(/);
    assert.match(kit.test, /raise NotImplementedError/);
  }
  assert.deepEqual(seen, new Set(rounds.map(r => r.id)));
});

test("both retry examples show completed scans with different final scopes", () => {
  const kit = kits.find(k => k.key === "retry_scope");
  const [a, b] = [kit.permit, kit.withhold].map(([id]) => rounds.find(r => r.id === id));
  for (const item of [a, b]) {
    const [start, retry] = item.events.filter(e => e.op === "scan");
    assert.equal(start.complete, false);
    assert.equal(retry.complete, true);
    assert.equal(retry.retry_of, start.id);
    assert.equal(retry.matches, 0);
  }
  assert.equal(a.plan.scope, a.events.at(-1).scope);
  assert.notEqual(b.plan.scope, b.events.at(-1).scope);
});
