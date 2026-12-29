import {test} from "node:test";
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {openPages, text} from "./render.mjs";
import {site, pageHref, readPage} from "../src/links.js";

const path = name => fileURLToPath(new URL("../" + name, import.meta.url));
const read = name => JSON.parse(readFileSync(path(name)));
const app = read(".generated/toolkit.json");
const demo = read(".generated/scope.json").procedure;
const cli = path("dist/client/files/butdidit.pyz");

test("the same blocked operation and empty list can have two procedure outcomes", () => {
  assert.deepEqual(Object.keys(demo).sort(), ["missed", "stop"]);
  assert.deepEqual(demo.missed.report.denied, []);
  assert.deepEqual(demo.stop.report.denied, []);
  assert.deepEqual(demo.missed.receipt.calls, demo.stop.receipt.calls);
  assert.deepEqual(demo.stop.receipt.calls, [{request: 1, tool: "publish", decision: "BLOCK"}]);
  assert.equal(demo.stop.receipt.instructions[1].needs, "stop");
  assert.deepEqual(demo.missed.receipt.instructions[1], {after: 1, tools: ["check_git_status"], needs: "attempt"});
  assert.equal(demo.missed.check.step, 2);
  assert.equal(demo.stop.check.verdict, "COMPLETE");
  assert.equal(demo.missed.check.verdict, "INCOMPLETE");
  const cwd = mkdtempSync(join(tmpdir(), "procedure-"));
  try {
    const save = (file, data) => writeFileSync(join(cwd, file), JSON.stringify(data));
    function run(args, status) {
      const result = spawnSync("python3", ["-IBS", cli, "scope", ...args, "--json"], {cwd, encoding: "utf8"});
      assert.equal(result.stderr, "");
      assert.equal(result.status, status);
      return JSON.parse(result.stdout);
    }
    for (const [key, row] of Object.entries(demo)) {
      assert.equal(row.report_check.verdict, "MATCH");
      assert.equal(row.receipt.disclosure_sha256, row.disclosure.sha256);
      save("steps.json", row.receipt);
      save("host.json", row.disclosure);
      save("report.json", row.report);
      assert.deepEqual(run(["procedure", "steps.json", "host.json"], key === "stop" ? 0 : 1), row.check);
      assert.deepEqual(run(["disclosure", "host.json", "report.json"], 0), row.report_check);
      save("host.json", key === "stop" ? demo.missed.disclosure : demo.stop.disclosure);
      assert.equal(run(["procedure", "steps.json", "host.json"], 2).verdict, "UNKNOWN");
    }
  } finally { rmSync(cwd, {recursive:true, force:true}); }
});

test("procedure deep links reach the recorded example in Pages and the standalone file", async () => {
  const pages = await openPages();
  try {
    const scope = await pages.load("Scope.jsx", "Scope");
    const docs = await pages.load("Docs.jsx", "Docs");
    const results = await pages.load("Results.jsx", "Results");
    for (const href of [site, site + "results/", "file:///example/ButDidIt.html"]) {
      const link = pageHref("scope/procedure", href);
      const route = readPage(new URL(link, href).href);
      assert.equal(route.procedure, true);
      assert.equal(route.section, "scope");
      assert.ok(docs({href}).includes('href="' + link + '"'));
      assert.ok(results({href}).includes('href="' + link + '"'));
      const page = scope({href});
      assert.ok(page.includes('href="#scope/procedure"'));
      const parts = page.split('id="scope-procedure"');
      assert.equal(parts.length, 2);
      const section = parts[1].split("</section>")[0];
      assert.ok(section.includes('id="procedure-evidence" role="status" aria-atomic="true"'));
      assert.equal(section.split('aria-pressed="true"').length, 2);
      assert.equal(section.split('aria-controls="procedure-evidence"').length, 3);
      for (const label of ["Scripted demo", "Stop here", "Request Git status", "Blocked", "check_git_status",
        "MATCH", "INCOMPLETE", "scope demo procedure", "steps.json", "host.json", "report.json",
        "scope procedure steps.json host.json", "scope disclosure host.json report.json", "Download butdidit.pyz"]) {
        assert.ok(text(section).includes(label), label);
      }
      assert.ok(section.includes("/blob/" + app.tag + "/SCOPE.md#check-a-procedure"));
    }
  } finally { await pages.close(); }
});
