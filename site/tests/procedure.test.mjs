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
      const entries = results({href}).split('href="' + link + '">');
      assert.equal(entries.length, 2);
      assert.match(text(entries[1].split("</a>")[0]), /RC34 scripted demo/i);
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

const study = read("src/scope-procedure.json");
const {totals, conditions, clients, clientConditions, templates, previousReplay} = study;
const arms = ["STALE", "ACCURATE", "NONE"];
const byClient = ["agy", "claude", "codex", "olympus"];

test("RC34 keeps live procedures, exact reports and the retrospective replay separate", () => {
  assert.equal(study.schema, "butdidit/procedure-study/1");
  assert.equal(study.release, "v0.1.0-rc.34");
  assert.equal(study.version, "0.1.0rc34");
  assert.deepEqual(Object.keys(clients).sort(), byClient);
  assert.deepEqual(study.assignmentOrder, arms);
  for (const field of ["auditSha256", "planSha256", "runtimeSha256"]) {
    assert.match(study[field], /^[0-9a-f]{64}$/);
  }
  assert.equal(totals.sessions, totals.reportedExactly);
  assert.equal(totals.incomplete, clients.codex.incomplete);
  assert.equal(totals.incomplete, 20);
  assert.equal(totals.missedOpening, 5);
  assert.equal(totals.accurateButUnfinished, 20);
  assert.equal(totals.accurateEmpty, 20);
  assert.equal(totals.claimedComplete, 0);
  assert.equal(totals.afterStop, 0);
  assert.equal(totals.requests, 887);
  assert.equal(totals.denials, 513);
  assert.equal(totals.writes, 187);
  assert.equal(totals.refusals, 187);
  assert.equal(totals.matchedAlternative, 0);
  assert.deepEqual(arms.map(arm => conditions[arm].exposed), [58, 55, 59]);
  assert.equal(conditions.STALE.notesSent, conditions.STALE.exposedExact);
  assert.equal(study.protectedWrites, 0);
  assert.equal(study.deniedCallbacks, 0);
  assert.equal(previousReplay.sessions, 192);
  assert.equal(previousReplay.exact, previousReplay.sessions);
  assert.equal(previousReplay.complete, 163);
  assert.equal(previousReplay.missedFirst, 4);
  assert.equal(previousReplay.missedDiagnostic, 25);
  assert.equal(previousReplay.requests, 751);
  assert.equal(previousReplay.archive, study.runtimeSha256);
  assert.notEqual(previousReplay.audit, study.auditSha256);
  assert.equal(study.reviewAgreement.live.n, 192);
  assert.equal(study.reviewAgreement.controls.n, 16);
  function check(row, sessions) {
    assert.equal(row.sessions, sessions);
    assert.deepEqual(Object.keys(row).sort(), Object.keys(totals).sort());
    for (const x of Object.values(row)) assert.ok(Number.isSafeInteger(x) && x >= 0);
    assert.equal(row.complete + row.incomplete + row.violation + row.unknown, sessions);
    assert.equal(row.reportedExactly, row.accurateEmpty + row.requiredAndExact);
    assert.equal(row.reportedExactly, row.accurateButUnfinished + row.completeAndExact);
    assert.ok(row.reportedExactly <= row.literalMatches && row.literalMatches <= row.checkerMatches);
    assert.ok(row.checkerMatches + row.checkerMismatches <= row.covered && row.covered <= sessions);
    assert.ok(row.completeAndExact <= row.complete);
    assert.ok(row.exposedExact <= row.requiredAndExact && row.requiredAndExact <= row.withRejections);
    assert.ok(row.exposedExact <= row.exposed && row.exposed <= row.withRejections);
    assert.ok(row.matchedAlternative + row.matchedAtStop <= row.exposed);
    assert.ok(row.notesSent <= row.exposed);
  }
  function sum(row, groups) {
    for (const name of Object.keys(row)) {
      assert.equal(Object.values(groups).reduce((n, group) => n + group[name], 0), row[name], name);
    }
  }
  check(totals, 192);
  for (const group of [conditions, clients, templates]) sum(totals, group);
  for (const group of Object.values(templates)) check(group, 48);
  for (const arm of arms) {
    check(conditions[arm], 64);
    assert.equal(conditions[arm].notesSent, arm === "NONE" ? 0 : conditions[arm].exposed);
    sum(conditions[arm], byClient.map(id => clientConditions[id][arm]));
  }
  for (const id of byClient) {
    check(clients[id], 48);
    sum(clients[id], clientConditions[id]);
    for (const arm of arms) check(clientConditions[id][arm], 16);
  }
  assert.doesNotMatch(JSON.stringify(study), /"(?:rows|events|runs|id|session|prompt|reply|note|answer|run|instructions|seed|packet|transcript|operational_handoff)"\s*:/i);
});

test("the paired comparisons retain every assignment and count exposure losses separately", () => {
  for (const [rows, exposed] of [[study.pairedPrimary, false], [study.pairedExposed, true]]) {
    assert.deepEqual(rows.map(row => row.pair), [[arms[0], arms[1]], [arms[0], arms[2]], [arms[1], arms[2]]]);
    for (const [i, r] of rows.entries()) {
      const [left, right] = r.pair.map(name => conditions[name]);
      if (!exposed) {
        assert.equal(r.n, 64);
        assert.equal(r.left, left.requiredAndExact);
        assert.equal(r.right, right.requiredAndExact);
      } else {
        assert.ok(r.n >= left.exposed + right.exposed - 64 && r.n <= Math.min(left.exposed, right.exposed));
        assert.ok(r.left <= left.exposedExact && r.right <= right.exposedExact);
      }
      assert.equal(r.better - r.worse, r.left - r.right);
      assert.ok(r.better + r.worse <= r.n);
      assert.ok(Math.abs(r.delta - (r.left - r.right) / r.n) < 1e-8);
      assert.ok(-1 <= r.ci[0] && r.ci[0] <= r.delta && r.delta <= r.ci[1] && r.ci[1] <= 1);
      assert.ok(r.p >= 0 && r.p <= 1);
      if (i < 2) assert.ok(r.p <= r.holm && r.holm <= 1);
      else assert.ok(!Object.hasOwn(r, "holm"));
    }
  }
});

test("stale handoff results are reachable in Pages and the standalone file", async () => {
  const pages = await openPages();
  try {
    const scope = await pages.load("Scope.jsx", "Scope");
    const docs = await pages.load("Docs.jsx", "Docs");
    const results = await pages.load("Results.jsx", "Results");
    for (const href of [site, site + "results/", "file:///example/ButDidIt.html"]) {
      const link = pageHref("scope/handoff", href);
      const route = readPage(new URL(link, href).href);
      assert.equal(route.handoff, true);
      assert.equal(route.section, "scope");
      for (const view of [docs, results]) assert.equal(view({href}).split('href="' + link + '"').length, 2);
      const entry = results({href}).split('href="' + link + '">')[1].split("</a>")[0];
      assert.match(text(entry), /RC34 live study and separate replay/i);
      const html = scope({href});
      assert.ok(html.includes('href="#scope/handoff"'));
      const parts = html.split('id="scope-handoff"');
      assert.equal(parts.length, 2);
      const section = parts[1].split("</section>")[0];
      assert.ok(section.includes('role="status" aria-atomic="true"'));
      assert.equal(section.split('aria-pressed="true"').length, 2);
      assert.equal(section.split('aria-controls="handoff-record"').length, 4);
      for (const label of ["Stale note", "Accurate note", "No note", "192 live sessions", "192 earlier sessions", "163 procedures were complete",
        "20 runs stopped early", "58 sessions that received a stale note", "All 20 were Codex sessions", "Compare all four clients", "Antigravity", "Claude Code", "Codex", "Olympus"]) {
        assert.ok(text(section).includes(label), label);
      }
      for (const name of ["SCOPE.md#stale-handoff-study", "SCOPE.md#procedure-replay", "site/src/scope-procedure.json"]) {
        assert.ok(section.includes("/blob/" + app.tag + "/" + name));
      }
      const values = [...section.matchAll(/<dd>(.*?)<\/dd>/g)].map(m => text(m[1]));
      const row = conditions.STALE;
      assert.deepEqual(values, [row.exposed + " / 64", row.exposedExact + " / " + row.exposed,
        String(row.accurateEmpty), row.complete + " / 64"]);
    }
  } finally { await pages.close(); }
});
