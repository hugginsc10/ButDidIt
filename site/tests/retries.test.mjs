import {after, before, test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import toolkit from "../.generated/toolkit.json" with {type: "json"};
import expected from "../scripts/retries.json" with {type: "json"};
import {gateTimings} from "../src/links.js";
import {cases, exportCommand, kit, pair, receiptChecks, replayCommand} from "../src/retries.js";
import {openPages, text} from "./render.mjs";

let pages, render;
before(async () => {
  pages = await openPages();
  const page = await pages.load("ReleaseGate.jsx", "ReleaseGate");
  render = timing => page({timing, choose() {}, manual() {}});
});
after(() => pages.close());

test("the handwritten expectations match all twelve recorded runs", () => {
  assert.deepEqual(expected.map(row => row.timing), gateTimings);
  assert.deepEqual(Object.keys(cases), gateTimings);
  let compared = 0;
  for (const row of expected) {
    assert.equal(row.title, cases[row.timing][0]);
    for (const run of pair(row.timing)) {
      assert.deepEqual({reads: run.reads, receipt: run.permission, authorized: run.authorized, rows: run.row_ids},
        row[run.policy]);
      assert.equal(run.final, row[run.policy].rows.length);
      compared++;
    }
  }
  assert.equal(compared, 12);
});

test("each timing offers its own kit with the version we ship", () => {
  for (const timing of gateTimings) {
    const {path, file} = kit(timing);
    // ZIP entry names are stored as plain text, so the bytes show which test is inside.
    const archive = readFileSync(new URL("../public/" + path, import.meta.url));
    for (const name of [file, "release-gate.pyz", "README.md", "LICENSE"]) {
      assert.ok(archive.includes("retry-" + timing + "/" + name), name);
    }
    const html = render(timing);
    assert.ok(html.includes(`href="./${path}" download="retry-${timing}.zip"`));
    assert.ok(html.includes(`aria-label="Copy python3 ${file}"`));
    for (const other of gateTimings.filter(id => id !== timing)) {
      assert.ok(!html.includes("retry-" + other + ".zip"), other);
    }
  }
  assert.match(toolkit.version, /^\d+\.\d+\.\d+(?:rc\d+)?$/);
  const readme = readFileSync(new URL("../../README.md", import.meta.url), "utf8");
  assert.ok(readme.includes("/releases/tag/" + toolkit.tag + ")"));
  for (const bad of ["", "constructor", "later"]) {
    for (const read of [kit, pair, receiptChecks, replayCommand]) assert.throws(() => read(bad), RangeError);
  }
});

test("the first command follows the visible retry and the agent statement matches both replies", () => {
  for (const timing of gateTimings) {
    const html = render(timing);
    const line = text(html.split("</header>")[0]);
    const counts = pair(timing).map(run => run.answer.count);
    const status = text(html.match(/<p class="sr-only" role="status" aria-atomic="true">([\s\S]*?)<\/p>/)[1]);
    assert.ok(status.startsWith(cases[timing][0] + ". "));
    assert.ok(!html.includes('class="gate-result" aria-live'));
    for (const run of pair(timing)) {
      const policy = run.policy === "legacy" ? "Allow repeats" : "Unique key";
      const decision = run.authorized ? "approved" : "held";
      assert.ok(status.includes(`${policy}. Reported ${run.answer.count}, release ${decision}, final count ${run.final}.`));
    }
    assert.match(line, /simulated AI agent.*ButDidIt/);
    if (timing === "seen") {
      assert.deepEqual(counts, [2, 1]);
      assert.match(line, /two rows.*one with a unique key/);
    } else {
      assert.deepEqual(counts, [1, 1]);
      assert.match(line, /one row on all three reads/);
      assert.ok(line.includes(timing === "after" ? "After read 3" : "After commit"));
    }
    const commands = [...html.matchAll(/aria-label="Copy (python3 [^"]+)"/g)].map(m => m[1]);
    assert.equal(commands[0], "python3 release-gate.pyz --timing " + timing);
    assert.equal(commands[1], "python3 release-gate.pyz");
    assert.ok(html.includes('href="./files/writer.zip" download="writer.zip"'));
    assert.ok(commands.includes("python3 try_writer.py --demo"));
    assert.ok(commands.includes("python3 try_writer.py"));
    assert.match(text(html), /separate test retries a write after commit/);
    assert.match(text(html), /Exit 0 means all four deliveries passed/);
    assert.equal(text(html).includes("two rows are expected"), timing !== "clean");
  }
});

test("the receipt commands follow the selected retry for both databases", () => {
  for (const timing of gateTimings) {
    const html = render(timing);
    const copied = [...html.matchAll(/aria-label="Copy (python3 [^"]+)"/g)].map(match => match[1]);
    assert.ok(copied.includes(exportCommand));
    assert.deepEqual(copied.filter(command => command.includes(" check ")), ["legacy", "unique"].map(policy =>
      `python3 butdidit.pyz check release-checks/${timing}-${policy} --json`));
  }
});

test("receipt permission, gate decision and final count are stated separately", () => {
  const facts = timing => receiptChecks(timing).map(row => [row.permission, row.exit, row.gate, row.final]);
  const one = "The database ended with 1 row.", two = "The database ended with 2 rows.";
  const approved = "The gate read 1 row and approved the release.";
  const held = "The gate read 2 rows and held the release.";
  const unique = ["PERMIT", 0, approved, one];
  assert.deepEqual(Object.fromEntries(gateTimings.map(timing => [timing, facts(timing)])), {
    clean: [unique, unique],
    seen: [["WITHHOLD", 1, "The gate skipped its recheck and held the release.", two], unique],
    before: [["PERMIT", 0, held, two], unique],
    during: [["PERMIT", 0, approved, two], unique],
    after: [["PERMIT", 0, approved, two], unique],
    conflict: [["PERMIT", 0, held, two], unique],
  });
  const copy = text(render("before"));
  assert.match(copy, /Receipt check: expect PERMIT and exit 0\. Separately: The gate read 2 rows and held the release\. The database ended with 2 rows\./);
  assert.match(copy, /Export once\..+reuse it when you switch timing/);
  assert.doesNotMatch(copy, /on purpose/);
  assert.match(text(render("seen")), /expect WITHHOLD and exit 1\. seen-legacy exits 1 on purpose/);
  assert.match(copy, /It does not approve a release/);
  assert.match(copy, /It does not test your own service or database/);
});
