import assert from "node:assert/strict";
import {test} from "node:test";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {receipt, story, locks, methods, commands} from "../src/conflict.js";
import {detailTarget, readPage, pageHref, site} from "../src/links.js";
import study from "../src/writer-lock-replay.json" with {type: "json"};
import recording from "../.generated/writer-lock.json" with {type: "json"};
import {openPages, text} from "./render.mjs";

test("the same saved rows yield different replies at BEGIN and at COMMIT", () => {
  const expected = {
    context: ["CONFLICT", "BUSY", "BUSY"],
    rollback: ["CONFLICT", "CONFLICT", "BUSY"],
    recheck: ["CONFLICT", "CONFLICT", "CONFLICT"],
  };
  assert.deepEqual(Object.keys(locks), ["free", "reader", "writer"]);
  assert.deepEqual(Object.keys(methods), Object.keys(expected));
  for (const [name, replies] of Object.entries(expected)) {
    assert.deepEqual(Object.keys(locks).map(lock => receipt(name, lock).reply), replies);
    for (const lock of Object.keys(locks)) {
      const step = receipt(name, lock);
      const stages = story(step);
      assert.equal(stages.at(-1).label, "Caller");
      assert.deepEqual(stages.slice(0, -1).map(s => s.event), step.events);
      assert.ok(stages.every(s => s.label && s.note));
      assert.deepEqual(stages.filter(s => s.failed).map(s => s.label),
        step.reply === "CONFLICT" ? [] : [lock === "reader" ? "COMMIT" : "BEGIN IMMEDIATE"]);
      assert.deepEqual(step.row_ids, [1, 2, 3]);
    }
  }
  assert.deepEqual(receipt("context", "reader").events, ["BEGIN", "SELECT", "RETURN_EXPRESSION", "COMMIT", "ROLLBACK"]);
  assert.deepEqual(receipt("context", "writer").events, ["BEGIN"]);
  assert.deepEqual(receipt("recheck", "writer").events, ["SELECT"]);
});

test("reject unknown selections, missing lock evidence, reordered calls and false outcome labels", () => {
  assert.throws(() => receipt("constructor", "reader"), RangeError);
  assert.throws(() => receipt("rollback", "toString"), RangeError);
  for (const change of [{reply:"CONFLICT"}, {status:"PASS"}, {reason:"writer_busy"}, {expected:"RETURN"},
    {open_transaction:true}, {error_type:null}, {total_changes:2}, {observed_rows:0}, {row_ids:[1,2,4]},
    {lock_verified:1}, {unchanged:false}, {events:["BEGIN"]}, {statements:{}}]) {
    const data = structuredClone(recording);
    Object.assign(data.examples.context[1], change);
    assert.throws(() => receipt("context", "reader", data), /Incomplete/);
  }
  const data = structuredClone(recording);
  data.examples.context.reverse();
  assert.throws(() => receipt("context", "free", data), /Incomplete/);
});

test("prerendered UI labels the synthetic source, active controls, actual reply and the separate checks", async () => {
  const pages = await openPages();
  try {
    const render = await pages.load("Conflict.jsx", "Conflict");
    const html = render({manual() {}});
    const words = text(html);
    for (const term of ["Synthetic data", "Active reader", "CONFLICT", "BUSY", "3 unchanged rows",
      "Transaction closed", "Blocked at COMMIT", "Read first", "check again before inserting",
      "Separate experiment", "trusted Python file", "with your permissions"]) assert.ok(words.includes(term), term);
    assert.equal((html.match(/aria-pressed="true"/g) ?? []).length, 2);
    assert.equal((html.match(/aria-current="step"/g) ?? []).length, 1);
    assert.ok(html.includes('aria-live="polite"'));
    assert.ok(html.includes('aria-label="COMMIT blocked"'));
    assert.ok(html.includes('<span aria-hidden="true"> ×</span>'));
    for (const cmd of [...commands, "python3 try_writer.py --writer-lock", "python3 try_writer.py --all"]) {
      assert.ok(html.includes("Copy " + cmd), cmd);
    }
    for (const file of ["butdidit.pyz", "writer.zip"]) assert.ok(html.includes('href="./files/' + file + '"'));
  } finally {
    await pages.close();
  }
});

test("the public demo, standalone file, fallback and existing release gate keep distinct routes", () => {
  const local = "file:///demo/ButDidIt.html";
  for (const url of [site+"conflict/", site+"conflict/index.html?from=gate", site+"#conflict", local+"#conflict"]) {
    assert.equal(readPage(url).section, "conflict");
  }
  assert.equal(pageHref("conflict", site+"results/"), "../conflict/");
  assert.equal(pageHref("conflict", local), "#conflict");
  assert.equal(readPage(local+"#conflict", "lost-reply").id, "lost-reply");
  const old = readPage(site+"release-gate/#release-gate/conflict");
  assert.equal(old.section, "release-gate");
  assert.equal(old.timing, "conflict");
  const built = slug => readFileSync(new URL("../dist/indexable/" + slug + "index.html", import.meta.url), "utf8");
  for (const slug of ["", "overlap/", "results/"]) {
    assert.ok(built(slug).includes('href="' + (slug ? "../" : "./") + 'conflict/"'), slug);
  }
  const html = built("conflict/");
  assert.ok(html.includes('<link rel="canonical" href="' + site + 'conflict/"'));
  for (const file of ["files/writer.zip", "files/butdidit.pyz", "overlap/", "contention/"]) assert.ok(html.includes('href="../' + file + '"'));
});

test("direct links focus only registered detail sections and leave the new replay at the top", () => {
  for (const name of ["writes", "receipts", "study", "stop", "stop-study", "buried", "block", "block-study",
    "prevent", "prevent-study", "closure", "disclosure", "disclosure-study", "tool-names", "procedure", "handoff"]) {
    const url = site + "scope/#scope/" + name;
    assert.equal(detailTarget(readPage(url)), "scope-" + name);
  }
  assert.equal(detailTarget(readPage(site + "#results/sqlite-duplicate")), "result-run");
  for (const suffix of ["scope/", "#scope/other", "#conflict", "conflict/", "results/"]) {
    assert.equal(detailTarget(readPage(site + suffix)), null);
  }
});

test("the RC38 replay counts assignments once and identifies the exact packages", () => {
  const {assignments, distinctSources, groupCounts: g, outcomes: o} = study;
  assert.equal(study.version, "0.1.0rc38");
  assert.equal(study.sourceVersion, "0.1.0rc37");
  assert.equal(assignments, 48);
  assert.deepEqual(g, {both: 10, standardOnly: 13, reservationOnly: 12, neither: 13});
  assert.equal(assignments, study.agents * study.ticketsPerAgent);
  assert.equal(distinctSources, 37);
  assert.equal(study.repetitions, 3);
  assert.equal(study.packages, 2);
  assert.equal(o.sequentialPass, assignments);
  assert.equal(o.inconclusive, 0);
  assert.equal(o.duplicateKeys, 0);
  assert.equal(g.both + g.standardOnly, o.standardPass);
  assert.equal(g.both + g.reservationOnly, o.writerLockPass);
  assert.equal(g.reservationOnly, o.overlapBusy);
  assert.equal(g.neither, o.readerBusy);
  assert.equal(Object.values(g).reduce((a,b) => a+b, 0), assignments);
  for (const n of Object.values(g)) assert.ok(Number.isSafeInteger(n) && n >= 0);
  const meta = JSON.parse(readFileSync(new URL("../.generated/toolkit.json", import.meta.url), "utf8"));
  for (const [file, digest] of [["butdidit.pyz", study.cliSha256], ["writer.zip", study.kitSha256]]) {
    assert.match(digest, /^[a-f0-9]{64}$/);
    if (meta.tag === "v0.1.0-rc.38") {
      const bytes = readFileSync(new URL("../public/files/" + file, import.meta.url));
      assert.equal(createHash("sha256").update(bytes).digest("hex"), digest);
    }
  }
});
