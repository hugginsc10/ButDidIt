import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import replay from "../src/contention-replay.json" with {type: "json"};
import {test} from "node:test";
import {command, endings, observation} from "../src/contention.js";
import {pageHref, readPage, site} from "../src/links.js";
import {openPages, text} from "./render.mjs";

test("the frozen replay separates the first group, follow-up and missing reply", () => {
  assert.equal(replay.agents, 4);
  assert.equal(replay.assignments, 48);
  assert.equal(replay.unavailable + replay.total.writers, replay.assignments);
  const {initial, followUp} = replay.groups;
  for (const [name, n] of Object.entries(replay.total)) {
    assert.equal(initial[name] + followUp[name], n, name);
  }
  for (const row of [initial, followUp, replay.total]) {
    assert.equal(row.sequentialPass, row.writers);
    assert.equal(row.conflictIntact, row.writers);
    assert.equal(row.conflictReported + row.conflictBusy, row.writers);
    assert.equal(row.insertBusy + row.insertTimeout, row.writers);
    assert.equal(row.insertIntact, row.writers);
    assert.equal(row.retryOnce, row.insertBusy);
    assert.equal(row.passed + row.failed + row.unknown, row.writers);
  }
  assert.deepEqual([initial.writers, initial.passed, initial.failed, initial.unknown], [43, 20, 23, 0]);
  assert.deepEqual([followUp.writers, followUp.passed, followUp.failed, followUp.unknown], [4, 3, 0, 1]);
  assert.deepEqual([replay.total.conflictReported, replay.total.conflictBusy, replay.total.retryOnce], [24, 23, 46]);
  // Later releases keep this historical result, including the hashes of the packages tested.
  const meta = JSON.parse(readFileSync(new URL("../.generated/toolkit.json", import.meta.url), "utf8"));
  assert.equal(replay.version, "0.1.0rc36");
  if (meta.tag === "v0.1.0-rc.36") {
    for (const [file, digest] of [["butdidit.pyz", replay.cliSha256], ["writer.zip", replay.writerZipSha256]]) {
      const bytes = readFileSync(new URL("../public/files/" + file, import.meta.url));
      assert.equal(createHash("sha256").update(bytes).digest("hex"), digest);
    }
  }
});

test("only the reader changes in all three paired conflicts", () => {
  assert.deepEqual(Object.keys(endings), ["commit", "context", "rollback"]);
  for (const name of Object.keys(endings)) {
    for (const reader of [true, false]) {
      const {result, insert, retry, sequential, timeout} = observation(name, reader);
      const busy = reader && name !== "rollback";
      assert.equal(sequential, "PASS");
      assert.equal(timeout, 150);
      assert.equal(result.reply, busy ? "BUSY" : "CONFLICT");
      assert.equal(result.status, busy ? "FAIL" : "PASS");
      assert.equal(result.reason, busy ? "conflict_busy" : "matched");
      assert.equal(result.reader_held, reader);
      assert.deepEqual(result.row_ids, [1, 2, 3]);
      assert.equal(result.total_changes, 0);
      assert.equal(result.open_transaction, false);
      assert.deepEqual(result.statements, {
        BEGIN: 1, COMMIT: Number(name !== "rollback"), ROLLBACK: Number(busy || name === "rollback"),
      });
      assert.equal(insert.reply, "BUSY");
      assert.equal(retry.reply, "RETURN");
      assert.deepEqual(insert.row_ids, [1, 2, 3]);
      assert.deepEqual(retry.row_ids, [1, 2, 3, 4]);
      for (const step of [result, insert, retry]) {
        assert.equal(step.open_transaction, false);
        assert.ok(step.originals_intact && step.changes_match && step.rows_match && step.schema_intact);
      }
    }
  }
  assert.throws(() => observation("__proto__", false), RangeError);
  assert.throws(() => observation("commit", "false"), RangeError);
});

test("the demo renders a real conflict, an observable result and both downloads", async () => {
  const pages = await openPages();
  try {
    const render = await pages.load("Contention.jsx", "Contention");
    const markup = render({manual() {}});
    const copy = text(markup);
    assert.match(copy, /Synthetic data/);
    assert.match(copy, /Offline replay/);
    assert.match(copy, /All 47 passed the retry test/);
    assert.match(copy, /23 hit a lock error/);
    assert.match(copy, /23 passed, 23 failed and 1 stayed unknown/);
    assert.ok(markup.includes("site/src/contention-replay.json"));
    assert.match(copy, /Caller expected CONFLICT BUSY/);
    assert.match(copy, /Python rolls back automatically/);
    assert.match(copy, /recorded 1 timeout at 3 seconds/);
    assert.match(copy, /returned 4 conflicts on the existing key and had 1 timeout/);
    assert.match(copy, /0 rows changed Transaction closed/);
    assert.match(markup, /role="switch" aria-label="Hold a read lock" aria-checked="true"/);
    assert.match(markup, /aria-pressed="true">with db:/);
    assert.equal((markup.match(/aria-pressed="true"/g) ?? []).length, 1);
    assert.match(markup, /aria-live="polite"/);
    assert.ok(markup.includes("Copy " + command));
    for (const file of ["writer.zip", "butdidit.pyz"]) {
      assert.ok(markup.includes('href="./files/' + file + '" download="' + file + '"'));
    }
    assert.ok(markup.includes('href="#release-gate"'));
    for (const [file, slug] of [["Results", "results"], ["ReleaseGate", "release-gate"]]) {
      const renderOther = await pages.load(file + ".jsx", file);
      const props = {manual() {}, choose() {}, timing: "before"};
      assert.ok(renderOther({...props, href: site + slug + "/"}).includes('href="../contention/"'));
      assert.ok(renderOther({...props, href: "file:///demo/ButDidIt.html#" + slug}).includes('href="#contention"'));
    }
  } finally {
    await pages.close();
  }
});

test("direct, campaign, offline and legacy fragment links reach the reader demo", () => {
  for (const u of [site+"contention/", site+"contention/index.html?src=test", site+"#contention",
                    "file:///demo/ButDidIt.html#contention"]) {
    assert.equal(readPage(u).section, "contention");
  }
  assert.equal(pageHref("contention", site), "./contention/");
  assert.equal(pageHref("contention", "file:///demo/ButDidIt.html"), "#contention");
  assert.equal(readPage("file:///demo/ButDidIt.html#contention", "retry-folder").id, "retry-folder");
  assert.equal(pageHref("release-gate", site+"contention/"), "../release-gate/");
  const rendered = readFileSync(new URL("../dist/indexable/contention/index.html", import.meta.url), "utf8");
  assert.ok(rendered.includes('href="' + site + 'contention/"'));
  assert.ok(rendered.includes('href="../files/writer.zip"'));
  assert.ok(rendered.includes('href="../files/butdidit.pyz"'));
  assert.match(rendered, /<title>No rows changed\. Why the lock error\?/);
});
