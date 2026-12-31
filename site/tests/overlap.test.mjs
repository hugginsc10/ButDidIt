import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {command, checkCommand, frames, observation, scenarios, stages} from "../src/overlap.js";
import {pageHref, readPage, site} from "../src/links.js";
import {openPages, text} from "./render.mjs";

test("recorded replies, committed identities and competing attempts for all six pairs", () => {
  assert.deepEqual(Object.keys(scenarios), ["same_data", "changed_data", "different_keys"]);
  for (const id of Object.keys(scenarios)) {
    for (const reserve of [false, true]) {
      const pair = observation(id, reserve);
      const split = id === "different_keys", changed = id === "changed_data";
      assert.ok(pair.closed);
      assert.equal(pair.status, reserve || split ? "PASS" : "FAIL");
      assert.equal(pair.expected, split ? 2 : 1);
      assert.deepEqual(pair.during, reserve ? ["B.RESERVE"] : ["B.SELECT", "B.INSERT", "B.COMMIT", "B.RETURN"]);
      assert.deepEqual(pair.replies, ["RETURN", reserve && changed ? "CONFLICT" : "RETURN"]);
      const a = ["parcel-7", "ready"];
      const b = [split ? "parcel-8" : "parcel-7", changed ? "changed" : "ready"];
      assert.deepEqual(pair.stored, !reserve ? [[1, ...b], [2, ...a]] :
        split ? [[1, ...a], [2, ...b]] : [[1, ...a]]);
      const timeline = frames(pair);
      assert.equal(timeline.length, stages.length);
      assert.equal(timeline[1].b, reserve ? "Waiting for lock" : "Saves row 1");
      assert.equal(timeline[2].a, reserve ? "Saves row 1" : "Saves row 2");
      assert.equal(timeline.at(-1).b, pair.replies[1]);
      assert.match(timeline.at(-1).note, new RegExp("sees " + pair.rows + " row"));
    }
  }
  assert.throws(() => observation("constructor", true), RangeError);
  assert.throws(() => observation("changed_data", "false"), RangeError);
});

test("HTML exposes an outcome, comparison, test commands and attachments before interaction", async () => {
  const pages = await openPages();
  try {
    const render = await pages.load("Overlap.jsx", "Overlap");
    const markup = render({manual() {}});
    const copy = text(markup);
    assert.match(copy, /Synthetic data/);
    assert.match(copy, /Two callers. One delivery./);
    assert.match(copy, /A fresh connection sees 2 rows/);
    assert.match(copy, /BEGIN IMMEDIATE/);
    assert.match(copy, /Both transactions closed/);
    assert.equal((markup.match(/aria-pressed="true"/g) ?? []).length, 2);
    assert.match(markup, /aria-live="polite"/);
    assert.match(markup, /aria-current="step"/);
    for (const cli of [command, checkCommand, "python3 try_writer.py --all"]) assert.ok(markup.includes("Copy " + cli));
    for (const file of ["butdidit.pyz", "writer.zip"]) assert.ok(markup.includes('href="./files/' + file + '"'));
    assert.ok(markup.includes('href="#contention"'));
  } finally {
    await pages.close();
  }
});

test("route, fallback, campaign and shared links preserve the two launch destinations", () => {
  for (const href of [site+"overlap/", site+"overlap/index.html?source=lab", site+"#overlap",
    "file:///demo/ButDidIt.html#overlap"]) assert.equal(readPage(href).section, "overlap");
  assert.equal(pageHref("overlap", site+"contention/"), "../overlap/");
  assert.equal(pageHref("overlap", "file:///demo/ButDidIt.html"), "#overlap");
  assert.equal(readPage("file:///demo/ButDidIt.html#overlap", "lost-reply").id, "lost-reply");
  assert.equal(readPage(site+"#challenge").section, "challenge");
  assert.equal(readPage(site+"contention/").section, "contention");
  const built = slug => readFileSync(new URL("../dist/indexable/" + slug + "index.html", import.meta.url), "utf8");
  for (const slug of ["", "contention/", "results/"]) {
    assert.ok(built(slug).includes('href="' + (slug ? "../" : "./") + 'overlap/"'), slug);
  }
  const page = built("overlap/");
  assert.ok(page.includes('<link rel="canonical" href="' + site + 'overlap/"'));
  for (const target of ["files/writer.zip", "files/butdidit.pyz", "contention/"]) assert.ok(page.includes('href="../'+target+'"'));
});
