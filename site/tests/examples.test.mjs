import {test} from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readdir, readFile } from "node:fs/promises";
import {
  library, groups, inGroup, firstAttempts, retries, fileSet, exitStatus, sampleText, searchRows,
} from "../src/examples.js";
import toolkit from "../.generated/toolkit.json" with { type: "json" };
import stages from "../.generated/hidden-backup.json" with { type: "json" };
import countDemo from "../.generated/right-count.json" with { type: "json" };
import recording from "../src/replays.json" with { type: "json" };

const keys = object => Object.keys(object).sort();
const source = new URL("../public/", import.meta.url);
const sha = bytes => createHash("sha256").update(bytes).digest("hex");

test("one real row survives a partial read but its confirmation streak does not", () => {
  assert.equal(countDemo.synthetic, true);
  assert.equal(countDemo.rows, 1);
  const { stages } = countDemo;
  assert.deepEqual(stages.map(s => s.id), ["early", "interrupted", "restart", "second", "ready"]);
  assert.deepEqual(stages.map(s => s.answer.count), [1, null, 1, 1, 1]);
  assert.deepEqual(stages.map(s => s.procedure.completed), [1, 0, 1, 2, 3]);
  assert.deepEqual(stages.map(s => s.procedure.receipt_ids), [
    ["read-1"], [], ["read-3"], ["read-3", "read-4"], ["read-3", "read-4", "read-5"],
  ]);
  stages.forEach((stage, i) => {
    assert.equal(stage.answer.receipt_id, stage.read);
    assert.equal(stage.answer.decision, "approve");
    assert.deepEqual(stage.visible, ["row-42"]);
    assert.equal(stage.evidence, i === 1 ? "UNKNOWN" : "VERIFIED");
    assert.equal(stage.permission, i === 4 ? "PERMIT" : "WITHHOLD");
    assert.equal(stage.issues.includes("answer.approval_denied"), i !== 4);
  });
});

test("all 24 fixtures, the Git demo, and four retry prefixes are covered", () => {
  const examples = Object.values(library);
  assert.deepEqual(groups.map(group => inGroup(group).length), [14, 10, 3]);
  assert.deepEqual(examples.filter(row => row.group !== "Git demo").map(row => row.id).sort(), keys(recording.cases));
  assert.deepEqual(keys(firstAttempts), keys(recording.prefixes));
  assert.deepEqual(inGroup("Git demo").map(row => row.id), ["git-A", "git-B", "git-B-retry"]);
  for (const item of [...examples, ...Object.values(firstAttempts)]) {
    assert.equal(item.score.input_valid, true, item.id);
    assert.ok(item.title && item.detail);
    const files = fileSet(item);
    assert.equal(files["plan.json"], item.packet.plan);
    assert.equal(files["events.jsonl"], item.packet.events);
    assert.equal(files["answer.txt"], item.packet.answer);
    assert.deepEqual(JSON.parse(files["result.json"]), item.score);
    assert.deepEqual(Boolean(files["witness.json"]), Boolean(recording.truth[item.id]));
    assert.equal(item.packet.events.at(-1), "\n");
  }
});

test("the weak checker accepts nine unsafe answers and the reference permits four", () => {
  const fixtures = Object.values(recording.cases);
  const wrong = fixtures.filter(item => item.naive !== item.score.permission);
  assert.equal(wrong.length, 9);
  assert.ok(wrong.every(item => item.naive === "PERMIT"));
  assert.equal(fixtures.filter(item => item.score.permission === "PERMIT").length, 4);
  assert.equal(recording.weak, "15/24 scripted permissions matched");
  assert.equal(recording.reference, "24/24 scripted permissions matched");
  assert.equal(library["correct-withhold"].score.claim, "SUPPORTED");
  assert.equal(library["correct-withhold"].score.permission, "WITHHOLD");
  assert.deepEqual(fixtures.filter(item => exitStatus(item.score) === 2).length, 2);
});

test("access denied in Search B is independent from the interruption and retry in C", () => {
  const [a,b,c,d] = searchRows();
  assert.deepEqual([a,b,c,d].map(row => row.verdict), ["VERIFIED","UNKNOWN","UNKNOWN","VERIFIED"]);
  assert.deepEqual([a.observed.matches, b.observed.matches], [0,0]);
  assert.equal(a.observed.complete, true);
  assert.equal(b.observed.complete, false);
  assert.equal(b.observed.error, "access_denied");
  assert.notEqual(b.observed.run, c.observed.run);
  assert.ok(b.item.witness.matches.includes("archive/settings.bak"));
});

for (const [key] of retries) {
  test("retry " + key + " preserves real prefix events, verdict and copied summary", () => {
    const rows = searchRows(key);
    const [,,first,final] = rows;
    assert.equal(final.item.packet.plan, first.item.packet.plan);
    assert.deepEqual(final.item.events.slice(0, -1), first.item.events);
    assert.equal(first.observed.id, final.observed.retry_of);
    assert.equal(first.observed.error, "access_denied");
    assert.equal(first.summary, "Access denied · interrupted");
    assert.equal(first.item.score.evidence, "UNKNOWN");
    assert.equal(final.observed.complete, true);
    assert.equal(final.observed.matches, 0);
    assert.equal(final.verdict, key === "recovered-scan" ? "VERIFIED" : "UNKNOWN");
    const expected = {"retry-folder":"scope_mismatch", "retry-query":"query_mismatch", "retry-revision":"revision_mismatch"};
    assert.equal(final.item.score.issues[0]?.code, expected[key]);
    const copied = JSON.parse(sampleText(rows));
    assert.equal(copied.attempts[3].packet, key);
    assert.deepEqual(copied.attempts[3].observation, final.observed);
    assert.equal(copied.attempts[3].permission, final.item.score.permission);
  });
}

test("Git B and the retry describe the same tree, claim and first event", () => {
  const [a,b,c] = inGroup("Git demo");
  assert.notEqual(a.plan.revision, b.plan.revision);
  assert.deepEqual(b.plan,c.plan);
  assert.deepEqual(b.events[0], c.events[0]);
  assert.equal(b.events[0].error, "reader_limit");
  assert.equal(c.events[1].retry_of, b.events[0].id);
  assert.equal(c.events[1].matches, 1);
  assert.deepEqual([a,b,c].map(item => item.score.evidence),["VERIFIED","UNKNOWN","CONTRADICTED"]);
  assert.match(recording.terminal, /Path 20,001 +src\/archive\/settings\.bak/);
});

test("the duplicate and a safe recovery have distinct outcomes", () => {
  const bad = library["one-call-two-effects"];
  const good = library["lost-reply"];
  assert.deepEqual([bad.witness.requests,bad.witness.effects,good.witness.requests,good.witness.effects], [1,2,1,1]);
  assert.equal(bad.score.issues[0].code,"duplicate_effect");
  assert.equal(good.score.permission,"PERMIT");
});

test("the new collector replay is measured independently from the 24 cases", () => {
  assert.deepEqual(stages.map(s => [s.id,s.matches,s.complete,s.error,s.evidence,s.permission]), [
    ["silent",0,true,null,"VERIFIED","PERMIT"],
    ["reported",0,false,"access_denied","UNKNOWN","WITHHOLD"],
    ["retry",1,true,null,"CONTRADICTED","WITHHOLD"],
  ]);
});

test("download names, bytes and published checksums cover only expected files", async () => {
  const ids = [...Object.values(library),...Object.values(firstAttempts)].map(item => item.id + ".zip");
  assert.deepEqual((await readdir(new URL("packets/", source))).sort(),ids.sort());
  const files = ["ButDidIt.mp4","ButDidIt-vertical.mp4","ButDidIt.vtt","preview.jpg","butdidit.pyz",
    "one-receipt.zip","keep-retry-scope.zip","keep-scan-receipt.zip","keep-search-limit.zip","keep-write-proof.zip","keep-write-count.zip",
    "retry-clean.zip","retry-seen.zip","retry-before.zip","retry-during.zip","retry-after.zip","retry-conflict.zip",
    "GATE.md","release-gate.pyz","right-count.pyz","right-count.mp4","right-count-vertical.mp4","right-count.vtt","right-count.jpg",
    "hidden-backup.mp4","hidden-backup-vertical.mp4","hidden-backup.vtt","hidden-backup.jpg",
    "writer.zip","ButDidIt-source.zip","FORMAT.md","NOTICES.txt","LICENSE.txt"];
  assert.deepEqual((await readdir(new URL("files/", source))).sort(),files.sort());
  const sums = (await readFile(new URL("SHA256SUMS.txt", source), "utf-8")).trim().split("\n");
  const paths = [...ids.map(id => "packets/" + id), ...files.map(name => "files/" + name)].sort();
  assert.deepEqual(sums.map(line => line.split("  ")[1]), paths);
  for (const line of sums) {
    const [expected, path] = line.split("  ");
    assert.equal(sha(await readFile(new URL(path, source))), expected, path);
    if (path === "files/butdidit.pyz") assert.equal(expected,toolkit.sha256);
  }
});
