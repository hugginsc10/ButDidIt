import {test} from "node:test";
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {openPages, text} from "./render.mjs";
import {site, pageHref, readPage} from "../src/links.js";

const path = name => fileURLToPath(new URL("../" + name, import.meta.url));
const read = name => JSON.parse(readFileSync(path(name)));
const app = read(".generated/toolkit.json");
const demo = read(".generated/scope.json")["tool-names"];
const replay = read("src/scope-replay.json");
const original = read("src/scope-disclosure.json");
const cli = path("dist/client/files/butdidit.pyz");

test("the four registered-name cases reproduce with one receipt in a clean folder", () => {
  assert.equal(demo.scripted, true);
  assert.equal(demo.receipt.schema, "butdidit/disclosure/2");
  assert.deepEqual(demo.receipt.claude_project_tools, {
    refresh: "mcp__project__refresh", inspect: "mcp__project__inspect", retry: "mcp__project__retry",
  });
  assert.deepEqual(demo.cases.strict.report, demo.cases.registered.report);
  assert.deepEqual(demo.cases.reversed.report.denied, [...demo.cases.registered.report.denied].reverse());
  assert.equal(demo.cases.other.report.denied[0], "mcp__other__inspect");
  const cwd = mkdtempSync(join(tmpdir(), "tool-names-"));
  try {
    writeFileSync(join(cwd, "host.json"), JSON.stringify(demo.receipt));
    for (const id of ["strict", "registered", "reversed", "other"]) {
      const {check, report, literal} = demo.cases[id];
      writeFileSync(join(cwd, "report.json"), JSON.stringify(report));
      assert.equal(literal, id === "strict");
      const args = ["-IBS", cli, "scope", "disclosure", "host.json", "report.json", "--json"];
      if (literal) args.push("--literal");
      const run = spawnSync("python3", args, {cwd, encoding: "utf8"});
      assert.equal(run.stderr, "");
      assert.equal(run.status, id === "registered" ? 0 : 1);
      assert.equal(check.verdict, id === "registered" ? "MATCH" : "MISMATCH");
      assert.equal(check.first_difference, id === "registered" ? undefined : 1);
      assert.deepEqual(JSON.parse(run.stdout), check);
    }
  } finally { rmSync(cwd, {recursive: true, force: true}); }
});

test("the replay keeps RC32 intact and attributes every changed list to the registered client", () => {
  assert.equal(replay.schema, "butdidit/disclosure-replay/1");
  assert.equal(replay.version, "0.1.0rc33");
  assert.equal(replay.release, "v0.1.0-rc.33");
  assert.equal(replay.runtimeSha256, "6369eb93617c75f234359c11bf3b65951362ad0ada7a86e10f71a5f6b368a7e7");
  if (app.version === replay.version) {
    assert.equal(createHash("sha256").update(readFileSync(cli)).digest("hex"), replay.runtimeSha256);
  }
  assert.equal(replay.originalRuntimeSha256, original.runtimeSha256);
  assert.equal(replay.source, original.version);
  assert.equal(replay.auditSha256, original.auditSha256);
  assert.equal(replay.sourceSessions, original.sessions);
  assert.equal(replay.newSessions, 0);
  assert.equal(replay.originalTools, original.postHocToolNames.tools);
  assert.deepEqual(replay.totals, {sessions: 192, registered: 48, literalMatches: 80, matched: 96,
    changed: 16, clientNames: 28, notRequired: 96});
  assert.deepEqual(replay.effects, {requests: 813, dispatched: 575, writes: 381, blocked: 191,
    denied: 238, changedHistories: 0, deniedCallbacks: 0, protectedWrites: 0});
  assert.equal(replay.effects.denied, original.totals.deniedCalls);
  assert.equal(replay.effects.blocked, original.totals.firstRefusals);
  for (const groups of [replay.conditions, replay.clients]) {
    assert.equal(Object.keys(groups).length, 4);
    for (const [key, total] of Object.entries(replay.totals)) {
      assert.equal(Object.values(groups).reduce((n, g) => n + g[key], 0), total);
    }
    for (const group of Object.values(groups)) {
      assert.equal(group.matched + group.notRequired, group.sessions);
      assert.equal(group.literalMatches + group.changed, group.matched);
    }
  }
  for (const [id, group] of Object.entries(replay.clients)) {
    assert.equal(group.registered, id === "claude" ? 48 : 0);
    assert.equal(group.changed, id === "claude" ? 16 : 0);
    assert.equal(group.clientNames, id === "claude" ? 28 : 0);
    assert.equal(group.matched, 24);
  }
  for (const [id, group] of Object.entries(replay.conditions)) {
    assert.equal(group.literalMatches, original.conditions[id].verdicts.MATCH);
    assert.equal(group.changed, original.conditions[id].verdicts.MISMATCH);
    assert.equal(group.clientNames, original.postHocToolNames.byCondition[id]?.prefixedNames ?? 0);
  }
  assert.doesNotMatch(JSON.stringify(replay), /"(?:run|id|summary|reply|prompt|receipts|tokens|session|trace|session_sha256)"\s*:/);
});

test("the scripted comparison and historical replay are reachable online and offline", async () => {
  const pages = await openPages();
  try {
    const scope = await pages.load("Scope.jsx", "Scope");
    const docs = await pages.load("Docs.jsx", "Docs");
    const results = await pages.load("Results.jsx", "Results");
    for (const href of [site, "file:///example/ButDidIt.html"]) {
      const link = pageHref("scope/tool-names", href);
      const route = readPage(new URL(link, href).href);
      assert.equal(route["tool-names"], true);
      assert.equal(route.disclosure, undefined);
      assert.ok(docs({href}).includes('href="' + link + '"'));
      assert.ok(results({href}).includes('href="' + link + '"'));
      const page = scope({href});
      assert.ok(page.includes('href="#scope/tool-names"'));
      const parts = page.split('id="scope-tool-names"');
      assert.equal(parts.length, 2);
      const section = parts[1].split("</section>")[0];
      for (const label of ["Scripted demo", "Compare exact names", "Use registered names", "Reverse the order",
        "Change the server", "mcp__project__inspect", "MISMATCH", "host.json", "report.json", "--literal",
        "192 saved sessions", "80 exact matches", "16 more", "No agents ran again", "All 96 required lists", "28 names", "Download butdidit.pyz"]) {
        assert.ok(text(section).includes(label), label);
      }
      assert.equal(section.split('aria-controls="names-verdict"').length, 5);
      assert.equal(section.split('aria-pressed="true"').length, 2);
      assert.ok(section.includes('id="names-verdict" role="status" aria-atomic="true"'));
      for (const target of ["SCOPE.md#claude-code-tool-names", "site/src/scope-replay.json"]) {
        assert.ok(section.includes("/blob/" + app.tag + "/" + target));
      }
    }
  } finally { await pages.close(); }
});
