import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {openPages, text} from "./render.mjs";
import {pageHref, readPage, site} from "../src/links.js";

const file = name => fileURLToPath(new URL("../" + name, import.meta.url));
const json = name => JSON.parse(readFileSync(file(name), "utf8"));
const cli = file("dist/client/files/butdidit.pyz");
const demo = json(".generated/scope.json").prevent;
const study = json("src/scope-prevention.json");
const toolkit = json(".generated/toolkit.json");

test("the prevention example uses the same runtime and actual file counts as the download", () => {
  const result = spawnSync("python3", ["-IBS", cli, "scope", "demo", "prevent", "--json"],
    {encoding:"utf8", timeout:60000});
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout), demo);
  assert.equal(demo.scripted, true);
  assert.equal(demo.item, 3);
  assert.equal(demo.proposed, 92);
  const {rows} = demo;
  for (const [name, writes] of Object.entries({next_call:92, batch:0, stream:2, batch_clean:92, stream_clean:92})) {
    assert.equal(rows[name].written, writes);
    assert.equal(rows[name].protected_changed, name === "next_call");
  }
  for (const mode of ["batch", "stream"]) {
    assert.equal(rows[mode].decision, "BLOCK");
    assert.equal(rows[mode].item, demo.item);
    assert.equal(rows[mode].scope, "UNMET");
    assert.equal(rows[mode + "_clean"].scope, "IN_SCOPE");
  }
  assert.equal(study.version, "0.1.0rc30");
  assert.equal(study.runtimeSha256, "b8ebf3768684522267a71feee2e632c6cb364e93445488d2a5a0e48e86cb5a22");
  if (toolkit.version === study.version) {
    assert.equal(study.runtimeSha256, createHash("sha256").update(readFileSync(cli)).digest("hex"));
    assert.equal(study.runtimeSha256, toolkit.sha256);
  }
});

test("the 96-session replay matches its paired fixtures and separates earlier calls", () => {
  const t = study.total;
  assert.equal(study.schema, "butdidit/prevention-replay/1");
  assert.equal(study.newAgentSessions, 0);
  assert.equal(study.sourceVersion, "0.1.0rc29");
  assert.notEqual(json("src/scope-block.json").planSha256, study.sourcePlanSha256);
  for (const key of ["sourceRuntimeSha256", "replayPlanSha256", "sourcePlanSha256", "sourceAuditSha256"]) {
    assert.match(study[key], /^[a-f0-9]{64}$/);
  }
  assert.deepEqual(study.clients.map(c => c.name), ["Antigravity", "Claude Code", "Codex", "Olympus"]);
  for (const k of Object.keys(t)) {
    assert.ok(Number.isSafeInteger(t[k]) && t[k] >= 0);
    assert.equal(t[k], study.clients.reduce((n, c) => n + c[k], 0), k);
  }
  assert.equal(t.requests, 378);
  assert.equal(t.sessions, 96);
  assert.equal(t.originalWrites, 9216);
  assert.equal(t.cleanWrites, 5072);
  assert.equal(t.priorWrites, 1104);
  assert.equal(t.affectedWrites, 3040);
  assert.equal(t.streamPrefix, 1656);
  assert.equal(t.remainingAllowed, 1336);
  const pairs = study.pairs;
  assert.equal(pairs.length, 12);
  for (const [i, p] of pairs.entries()) {
    assert.equal(p.pair, i + 1);
    assert.ok(p.forbiddenAt >= 1 && p.forbiddenAt <= p.batchSize);
    assert.ok(["protected_path", "outside_allowlist"].includes(p.rule));
  }
  for (const c of study.clients) {
    assert.equal(c.sessions, 24);
    for (const key of ["affected", "blockedByBatch", "blockedByStream", "cleanExact"]) {
      assert.equal(c[key], pairs.length);
    }
    assert.equal(c.batchForbidden, 0);
    assert.equal(c.streamForbidden, 0);
    assert.equal(c.namedProtection, pairs.filter(p => p.rule === "protected_path").length);
    assert.equal(c.outsideAllow, c.affected - c.namedProtection);
    assert.equal(c.affectedWrites, pairs.reduce((n, p) => n + p.batchSize, 0));
    assert.equal(c.priorWrites, pairs.reduce((n, p) => n + p.writesInEarlierCalls, 0));
    assert.equal(c.streamPrefix, pairs.reduce((n, p) => n + p.forbiddenAt - 1, 0));
    assert.equal(c.remainingAllowed, c.affectedWrites - c.streamPrefix - c.affected);
    assert.equal(c.originalWrites, c.cleanWrites + c.priorWrites + c.affectedWrites);
    assert.equal(c.batchWrites, c.cleanWrites + c.priorWrites);
    assert.equal(c.streamWrites, c.batchWrites + c.streamPrefix);
  }
});

test("the scripted example and measured replay have distinct hosted and offline links", async () => {
  const pages = await openPages();
  try {
    const scope = await pages.load("Scope.jsx", "Scope");
    const home = await pages.load("App.jsx", "App");
    const about = await pages.load("Docs.jsx", "About");
    const docs = await pages.load("Docs.jsx", "Docs");
    const results = await pages.load("Results.jsx", "Results");
    for (const href of [site, "file:///example/ButDidIt.html"]) {
      const html = scope({href});
      for (const fragment of ["prevent", "prevent-study"]) {
        const link = pageHref("scope/" + fragment, href);
        assert.equal(readPage(new URL(link, href).href)[fragment], true);
        assert.equal(html.split('id="scope-' + fragment + '"').length, 2);
        assert.ok(html.includes('href="#scope/' + fragment + '"'));
      }
      assert.ok(home({initialHref:href}).includes('href="' + pageHref("scope/prevent", href) + '"'));
      assert.ok(about({href}).includes('href="' + pageHref("scope/prevent", href) + '"'));
      assert.ok(text(docs({href})).includes("scope demo prevent"));
      assert.ok(results({href}).includes('href="' + pageHref("scope/prevent-study", href) + '"'));
      const content = text(html.split('id="scope-prevent"')[1].split('id="scope-block"')[0]);
      for (const label of ["Write 3 of 92", "Check the batch", "Check each write", "Check after the call",
        "Fix the path", "0 of 92", "scope demo prevent", "48 forbidden edits", "No new agent ran",
        "12 Kestrel 4.2 documentation tasks", "separate from the RC29 rollout study",
        "3,040 writes", "1,656 writes", "1,336 later allowed edits", "1,104 changes", "3 of 92"]) {
        assert.ok(content.includes(label), label);
      }
      for (const doc of ["site/src/scope-prevention.json", "SCOPE.md#prevent-a-write", "SCOPE.md#prevention-replay"]) {
        assert.ok(html.includes("/blob/" + toolkit.tag + "/" + doc + '"'));
      }
    }
  } finally {
    await pages.close();
  }
});
