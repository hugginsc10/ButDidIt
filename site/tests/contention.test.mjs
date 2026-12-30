import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {command, endings, observation} from "../src/contention.js";
import {pageHref, readPage, site} from "../src/links.js";
import {openPages, text} from "./render.mjs";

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
    assert.match(copy, /Caller expected CONFLICT BUSY/);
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
