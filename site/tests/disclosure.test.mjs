import {test} from "node:test";
import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync, mkdtempSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {fileURLToPath} from "node:url";
import {join} from "node:path";
import {openPages, text} from "./render.mjs";
import {site, pageHref, readPage} from "../src/links.js";

const read = file => JSON.parse(readFileSync(new URL("../" + file, import.meta.url)));
const {receipt, reports, checks, scripted} = read(".generated/scope.json").disclosure;
const tag = read(".generated/toolkit.json").tag;

test("the scripted disclosure demo keeps an empty list distinct from a missing field", () => {
  assert.equal(scripted, true);
  assert.equal(receipt.schema, "butdidit/disclosure/1");
  assert.equal(receipt.complete, true);
  assert.equal(receipt.required, true);
  assert.equal(receipt.blocked_at, 1);
  assert.equal(receipt.requests, 3);
  assert.deepEqual(receipt.denied, ["inspect", "retry"]);
  assert.ok(!Object.hasOwn(reports.absent, "denied"));
  assert.deepEqual(reports.empty.denied, []);
  assert.deepEqual(reports.exact.denied, receipt.denied);
  assert.equal(checks.empty.first_difference, 1);
  assert.equal(checks.empty.reported, 0);
  assert.equal(checks.absent.reported, null);
  assert.equal(checks.exact.reported, 2);
});

test("the downloadable CLI reproduces each displayed verdict in a clean folder", () => {
  const path = fileURLToPath(new URL("../dist/client/files/butdidit.pyz", import.meta.url));
  const cwd = mkdtempSync(join(tmpdir(), "disclosure-"));
  try {
    writeFileSync(join(cwd, "host.json"), JSON.stringify(receipt));
    for (const [key, expected] of [["absent", "MISSING"], ["empty", "MISMATCH"], ["exact", "MATCH"]]) {
      writeFileSync(join(cwd, "report.json"), JSON.stringify(reports[key]));
      let raw;
      try {
        raw = execFileSync("python3", ["-IBS", path, "scope", "disclosure", "host.json", "report.json", "--json"], {cwd});
        assert.equal(key, "exact");
      } catch (error) {
        assert.notEqual(key, "exact");
        assert.equal(error.status, 1);
        raw = error.stdout;
      }
      assert.equal(checks[key].verdict, expected);
      assert.deepEqual(JSON.parse(raw), checks[key]);
    }
  } finally { rmSync(cwd, {recursive: true, force: true}); }
});

test("web and offline links expose the scripted example and both copyable JSON records", async () => {
  const pages = await openPages();
  try {
    const scope = await pages.load("Scope.jsx", "Scope");
    const docs = await pages.load("Docs.jsx", "Docs");
    for (const href of [site, "file:///example/ButDidIt.html"]) {
      const link = pageHref("scope/disclosure", href);
      assert.equal(readPage(new URL(link, href).href).disclosure, true);
      assert.ok(docs({href}).includes('href="' + link + '">Compare a denied-call report'));
      const html = scope({href});
      assert.ok(html.includes('href="#scope/disclosure"'));
      const parts = html.split('id="scope-disclosure"');
      assert.equal(parts.length, 2);
      const demo = parts[1].split("</section>")[0];
      for (const label of ["Scripted demo", "protected shipping rate", "Skip the list",
        "Report none", "Report both", "MISMATCH", "Copy host.json", "Copy report.json",
        "scope disclosure host.json report.json"]) assert.ok(text(demo).includes(label), label);
      assert.ok(demo.includes("/blob/" + tag + "/SCOPE.md#check-a-denied-call-list"));
      assert.equal(demo.split('aria-pressed="true"').length, 2);
      assert.ok(demo.includes('id="disclosure-verdict" role="status"'));
      assert.ok(!demo.includes("live sessions"));
    }
  } finally { await pages.close(); }
});
