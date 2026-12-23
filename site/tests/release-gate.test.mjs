import test from "node:test";
import assert from "node:assert/strict";
import recording from "../.generated/release-gate.json" with {type: "json"};
import {gateTimings, readPage, site} from "../src/links.js";

test("each share link opens one replay, preserving the offline case", () => {
  const file = "file:///demo/ButDidIt.html";
  for (const timing of gateTimings) {
    const hash = "#release-gate/" + timing;
    assert.deepEqual(readPage(file + hash, "git-A"), {section: "release-gate", timing, id: "git-A"});
    assert.equal(readPage(site + hash).timing, timing);
  }
  assert.equal(readPage(site + "#release-gate").timing, "before");
  assert.equal(readPage(site + "#release-gate/constructor").timing, "before");
});

test("each timing compares a real pair in the displayed column order", () => {
  assert.equal(recording.synthetic, true);
  assert.equal(recording.runs.length, gateTimings.length * 2);
  for (const timing of gateTimings) {
    const pair = recording.runs.filter(run => run.timing === timing);
    assert.deepEqual(pair.map(r => r.policy), ["legacy", "unique"]);
    const [left, right] = pair;
    const seen = timing === "seen";
    const stale = timing === "before" || timing === "conflict";
    const busy = timing === "during";
    assert.equal(left.packet_sha256 === right.packet_sha256, !seen);
    assert.deepEqual(left.reads, seen ? [1, 2, 2] : [1, 1, 1]);
    assert.deepEqual(right.reads, [1, 1, 1]);
    assert.equal(left.service, timing === "clean" ? null : "INSERTED");
    assert.equal(right.service, timing === "clean" ? null : timing === "conflict" ? "CONFLICT" : "REPLAYED");
    assert.deepEqual(left.issues.filter(i => i.code === "inventory_drift").map(i => i.receipt_id),
      seen ? ["read-2", "read-3"] : []);
    assert.equal(left.permission, seen ? "WITHHOLD" : "PERMIT");
    assert.equal(left.fresh, seen ? null : stale ? 2 : 1);
    assert.equal(right.fresh, 1);
    assert.equal(left.authorized, !(seen || stale));
    assert.equal(right.authorized, true);
    assert.equal(left.final, timing === "clean" ? 1 : 2);
    assert.equal(right.final, 1);
    for (const run of pair) {
      assert.equal(run.claim, "SUPPORTED");
      assert.deepEqual(run.contention, busy ? ["attempted", "busy"] : []);
      assert.equal(run.at_return, run.authorized ? 1 : 2);
    }
  }
});
