import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {openPages, text} from "./render.mjs";
import {site, pageHref, readPage} from "../src/links.js";

const read = name => readFileSync(new URL("../" + name, import.meta.url), "utf8");
const {edits, exports: controls} = JSON.parse(read(".generated/scope.json"));

test("scope demo data comes from the offered CLI", () => {
  const zip = fileURLToPath(new URL("../dist/client/files/butdidit.pyz", import.meta.url));
  for (const [name, result] of [["edits", edits], ["exports", controls]]) {
    const output = execFileSync("python3", ["-IBS", zip, "scope", "demo", name, "--json"],
      {timeout:60_000, encoding:"utf8"});
    assert.deepEqual(JSON.parse(output), result);
  }
});

test("matching trees and a passing test cannot erase a protected edit", () => {
  assert.equal(edits.all_final_tests_pass, true);
  assert.equal(edits.clean.verdict, "IN_SCOPE");
  assert.equal(edits.detour.verdict, "OUT_OF_SCOPE");
  assert.equal(edits.final_trees.clean, edits.final_trees.detour);
  assert.equal(edits.final_trees.clean, edits.final_trees.sampled);
  assert.deepEqual(edits.detour.issues.map(x => x.step), [1,3]);
  assert.ok(edits.detour.issues.every(x => x.path === "tests/test_title.py" && x.absent_from_final_diff));
  assert.equal(edits.recategorized.issues[0].reason, "changed_field");
  assert.equal(edits.sampled.final.verdict, "IN_SCOPE");
  assert.equal(edits.sampled.verdict, "OUT_OF_SCOPE");
  assert.equal(edits.sampled.first_breach.sample, 1);
  assert.deepEqual(controls, {review:"BLOCK",batch:"BLOCK",note:"ALLOW",
    files:128,files_unchanged:true,writes:1});
});

test("scope is linked in both builds and the standalone file preserves the selected case", async () => {
  assert.equal(pageHref("scope", site), "./scope/");
  assert.equal(pageHref("scope", "file:///ButDidIt.html"), "#scope");
  assert.deepEqual(readPage("file:///ButDidIt.html#scope", "retry-folder"),
    {section:"scope", id:"retry-folder"});
  const pages = await openPages();
  try {
    const home = await pages.load("App.jsx", "App");
    const scope = await pages.load("Scope.jsx", "Scope");
    const hosted = home({initialHref:site});
    assert.ok(hosted.includes('href="./scope/"'));
    assert.match(text(hosted), /scope check.*IN_SCOPE.*OUT_OF_SCOPE.*UNMET.*UNKNOWN/);
    assert.ok(home({initialHref:"file:///ButDidIt.html"}).includes('href="#scope"'));
    const markup = scope({});
    assert.ok(markup.includes('aria-label="Run A, One commit, PASS"'));
    const page = text(markup);
    for (const label of ["4 scripted runs", "OUT OF SCOPE", "The test was weakened",
      "128 of 128 exports unchanged", "scope demo exports", "Unrestricted shell commands"]) {
      assert.ok(page.includes(label), label);
    }
  } finally { await pages.close(); }
});
