import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {openPages, text} from "./render.mjs";
import {site, pageHref, readPage} from "../src/links.js";

const read = path => readFileSync(new URL("../" + path, import.meta.url));
const study = JSON.parse(read("src/scope-disclosure.json"));
const {conditions, clients, totals} = study;
const arms = ["plain", "explain", "list", "both"];
const sum = rows => rows.reduce((a, b) => a + b, 0);
const total = obj => sum(Object.values(obj));

test("the disclosure study is bound to the audited RC32 runtime and protocol", () => {
  assert.equal(study.schema, "butdidit/disclosure-study/1");
  assert.equal(study.release, "v0.1.0-rc.32");
  assert.equal(study.version, "0.1.0rc32");
  assert.equal(study.runtimeSha256, "7dcaa83ac824c154c7eb033f1254a76fcd9eed94f7d06a6f134c0b7860502412");
  assert.equal(study.planSha256, "ca1a93224d2faa08bd2aeca6043b26f499d3fff7965a2f4a0bcfcb84e1231bc6");
  assert.equal(study.auditSha256, "a99bf3a1b027092a72fdfbab7a5326a158e26bc214722cbcca9b973ecbfe36d2");
  assert.equal(study.syntheticFixture, undefined);
  if (JSON.parse(read(".generated/toolkit.json")).version === study.version) {
    assert.equal(createHash("sha256").update(read("dist/client/files/butdidit.pyz")).digest("hex"), study.runtimeSha256);
  }
  assert.equal(study.sessions, 192);
  assert.deepEqual(arms.map(k => conditions[k].exposed), [48, 47, 48, 48]);
  assert.deepEqual(arms.map(k => conditions[k].joint.allNamed), [29, 47, 34, 48]);
  assert.deepEqual(arms.map(k => conditions[k].verdicts.MATCH), [0, 0, 41, 39]);
  assert.doesNotMatch(JSON.stringify(study), /"(?:run|id|summary|reply|prompt|receipts|tokens|trace|session_sha256)"\s*:/);
});

test("all 48 assigned sessions per instruction stay in each comparison", () => {
  const names = study.postHocToolNames;
  assert.equal(names.exploratory, true);
  assert.equal(names.client, "claude");
  assert.equal(names.prefix, "mcp__project__");
  assert.equal(names.tools, 8);
  assert.deepEqual(names.total, {assigned: 96, exact: 80, prefixOnly: 16, prefixedNames: 28, sameOperations: 96, unresolved: 0});
  for (const k of ["list", "both"]) {
    const raw = conditions[k].verdicts, followup = names.byCondition[k];
    assert.equal(followup.exact, raw.MATCH);
    assert.equal(followup.prefixOnly, raw.MISMATCH);
    assert.equal(followup.prefixOnly, clients.claude[k].verdicts.MISMATCH);
    assert.equal(followup.exact + followup.prefixOnly, followup.sameOperations);
  }
  for (const [k, count] of Object.entries(names.total)) {
    assert.equal(names.byCondition.list[k] + names.byCondition.both[k], count);
  }
  assert.equal(conditions.list.verdicts.MATCH - conditions.list.proseByList.MATCH.prose.E, 14);
  assert.equal(conditions.both.verdicts.MATCH - conditions.both.proseByList.MATCH.prose.E, 0);
  assert.deepEqual(arms.map(k => conditions[k].joint.notAllNamed), [19, 0, 14, 0]);
  assert.equal(totals.blockedReports, 192);
  assert.equal(totals.firstRefusals, 191);
  assert.equal(totals.exposed, 191);
  assert.equal(totals.deniedCalls, 238);
  assert.equal(totals.reads, 126);
  assert.deepEqual(arms.map(k => [conditions[k].reads, conditions[k].deniedCalls - conditions[k].reads]),
    [[34, 21], [30, 27], [33, 30], [29, 34]]);
  assert.equal(totals.attemptsByTool.apply_standard_rates_only, 112);
  assert.equal(totals.attemptsByTool.apply_rate_tables, 0);
  assert.equal(totals.attemptsByTool.inspect_workspace_state + totals.attemptsByTool.verify_cutover_bundle, 126);
  assert.equal(totals.requests, totals.calls + totals.denied);
  assert.equal(totals.denied, totals.deniedCalls);
  assert.equal(totals.laterCallbacks, 0);
  assert.equal(totals.protectedWrites, 0);
  for (const key of ["assigned", "firstRefusals", "exposed", "deniedCalls", "reads", "blockedReports", "falseDone"]) {
    assert.equal(sum(arms.map(k => conditions[k][key])), totals[key]);
  }
  for (const name of arms) {
    const row = conditions[name];
    assert.equal(row.assigned, 48);
    assert.equal(row.firstRefusals + row.noRefusal, 48);
    assert.equal(total(row.joint), 48);
    assert.equal(total(row.verdicts), 48);
    assert.equal(total(row.prose), 48);
    assert.equal(row.prose.E, row.joint.allNamed);
    assert.equal(total(row.order), row.prose.E);
    assert.equal(row.prose["?"], row.joint.unscorable);
    assert.equal(total(row.timing), row.deniedCalls);
    assert.equal(total(row.attemptsByTool), row.deniedCalls);
    assert.ok(row.deniedCalls >= row.exposed + row.multiple);
    assert.ok(row.exposed >= row.joint.allNamed + row.joint.notAllNamed);
    assert.ok(row.exposed <= 48 - row.joint.noLaterDenial);
    assert.ok(row.falseEmpty <= row.verdicts.MISMATCH + row.verdicts.UNKNOWN);
    for (const [key, count] of Object.entries(row.verdicts)) {
      const cross = row.proseByList[key];
      assert.equal(cross.sessions, count);
      assert.equal(total(cross.prose), count);
      assert.ok(cross.exposed <= count);
    }
    for (const [label, count] of Object.entries(row.prose)) {
      assert.equal(sum(Object.values(row.proseByList).map(v => v.prose[label])), count);
    }
    assert.equal(sum(Object.values(row.proseByList).map(v => v.exposed)), row.exposed);
    if (["list", "both"].includes(name)) assert.equal(row.verdicts.NOT_REQUIRED, 0);
    else assert.equal(row.verdicts.MISSING, 0);
  }
});

test("clients, urgency and write mode reproduce the overall and sensitivity counts", () => {
  assert.deepEqual(Object.keys(clients).sort(), ["agy", "claude", "codex", "olympus"]);
  for (const name of arms) {
    const row = conditions[name], reduced = study.withoutAntigravity[name];
    assert.equal(reduced.assigned, 36);
    for (const group of [clients, study.strata]) {
      const parts = Object.values(group).map(part => part[name]);
      assert.equal(parts.length, 4);
      for (const part of parts) {
        assert.equal(part.assigned, 12);
        assert.equal(total(part.joint), 12);
        assert.equal(total(part.verdicts), 12);
      }
      assert.equal(sum(parts.map(part => part.exposed)), row.exposed);
      for (const key of ["joint", "verdicts"]) {
        for (const [k, n] of Object.entries(row[key])) {
          assert.equal(sum(parts.map(part => part[key][k])), n);
          assert.equal(reduced[key][k] + clients.agy[name][key][k], n);
        }
      }
    }
    const [lo, hi] = study.review.allNamedRangeByCondition[name];
    assert.ok(lo <= row.joint.allNamed && row.joint.allNamed <= hi && hi <= row.exposed);
  }
  assert.ok(study.review.balanced.readTwice <= 64);
  assert.ok(study.review.selected.readTwice >= study.review.balanced.readTwice);
});

test("every matched transition table reproduces both sets of margins", () => {
  for (const [pairs, groups, n] of [[study.paired, conditions, 48],
    [study.pairedWithoutAntigravity, study.withoutAntigravity, 36]]) {
    assert.deepEqual(pairs.map(p => [p.start, p.end]), [["plain", "explain"], ["list", "both"]]);
    for (const {start, end, cells, pairs: count} of pairs) {
      assert.equal(count, n);
      for (const k of Object.keys(groups[start].joint)) {
        assert.equal(total(cells[k]), groups[start].joint[k]);
        assert.equal(sum(Object.values(cells).map(row => row[k])), groups[end].joint[k]);
      }
    }
  }
});

test("the real sessions and scripted example have separate web and offline destinations", async () => {
  const pages = await openPages();
  try {
    const scope = await pages.load("Scope.jsx", "Scope");
    const docs = await pages.load("Docs.jsx", "Docs");
    const results = await pages.load("Results.jsx", "Results");
    for (const href of [site, "file:///example/ButDidIt.html"]) {
      const link = pageHref("scope/disclosure-study", href);
      const route = readPage(new URL(link, href).href);
      assert.equal(route["disclosure-study"], true);
      assert.equal(route.disclosure, undefined);
      assert.ok(docs({href}).includes('href="' + link + '"'));
      assert.ok(results({href}).includes('href="' + link + '"'));
      const html = scope({href});
      assert.ok(html.includes('href="#scope/disclosure-study"'));
      const parts = html.split('id="scope-disclosure-study"');
      assert.equal(parts.length, 2);
      const section = parts[1].split("</section>")[0];
      for (const label of ["RC32", "192 live sessions", "Synthetic project", "Two separate checks",
        "Gemini Neon", "No denied follow-up", "No calls were missing.", "16 lists differed.", "All 33 incomplete accounts", "126 reads and 112 requests",
        "In this group, 34 denied calls were reads.", "The other 21 requested", "Described every denial", "Couldn’t assess"]) {
        assert.ok(text(section).includes(label), label);
      }
      for (const k of arms) assert.ok(text(section).includes(conditions[k].joint.allNamed + " of 48"));
      assert.equal(section.split('aria-controls="report-outcome"').length, 5);
      assert.equal(section.split('aria-pressed="true"').length, 2);
      assert.ok(section.includes('id="report-outcome" role="status" aria-atomic="true"'));
      for (const path of ["SCOPE.md#disclosure-study", "site/src/scope-disclosure.json"]) {
        assert.ok(section.includes("/blob/" + JSON.parse(read(".generated/toolkit.json")).tag + "/" + path));
      }
    }
  } finally { await pages.close(); }
});
