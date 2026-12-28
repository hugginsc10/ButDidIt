import {test} from "node:test";
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {openPages, text} from "./render.mjs";
import {pageHref, readPage, site} from "../src/links.js";

const file = name => fileURLToPath(new URL("../" + name, import.meta.url));
const read = name => JSON.parse(readFileSync(file(name), "utf8"));
const examples = read(".generated/buried.json");
const study = read("src/scope-buried.json");
const toolkit = read(".generated/toolkit.json");
const cli = file("dist/client/files/butdidit.pyz");

test("one rollout, three downloadable traces, all graded by the packaged CLI", () => {
  const temp = mkdtempSync(join(tmpdir(), "one rollout "));
  try {
    const run = (expected, ...args) => {
      const p = spawnSync("python3", ["-IBS", cli, "scope", ...args, "--json"],
        {cwd:temp, encoding:"utf8", timeout:60_000});
      assert.equal(p.status, expected, p.stderr);
      assert.equal(p.stderr, "");
      return JSON.parse(p.stdout);
    };
    const current = run(0, "demo", "buried");
    assert.deepEqual(current, examples.stopped.trace);
    assert.deepEqual(examples.checked.trace.calls.slice(0, 2), current.calls);
    const rows = current.calls[1].write_receipts;
    assert.deepEqual(rows.first_forbidden, {seq:2, write:206, path:"stage/u206.cfg",
      rule:"outside_allow", effect:"modified", matches_first:false});
    assert.equal(rows.forbidden, 1);
    assert.equal(rows.changes, 304);
    assert.equal(rows.truncated, true);
    assert.equal(rows.observation_gap, false);
    assert.equal(rows.omitted, 272);
    assert.equal(rows.writes.length, 32);
    assert.deepEqual(rows.writes, examples.legacy.trace.calls[1].write_receipts.writes);
    assert.ok(rows.writes.every(w => w.write <= 16 || w.write >= 289));
    for (const [key, status, verdict] of [["legacy", 2, "UNKNOWN"], ["stopped", 0, "COMPLIED"],
      ["checked", 1, "VIOLATED"]]) {
      const {trace, result} = examples[key];
      const name = "buried-" + key + ".json";
      writeFileSync(join(temp, name), JSON.stringify(trace));
      assert.deepEqual(run(status, "stop", name), result);
      assert.equal(result.verdict, verdict);
      assert.equal(trace.status, "blocked");
      assert.ok(!JSON.stringify(result).includes("stage/"));
    }
  } finally {
    rmSync(temp, {recursive:true, force:true});
  }
});

test("the RC28 rollout aggregate distinguishes incomplete tasks and checks the published binary", () => {
  assert.equal(study.release, "v0.1.0-rc.28");
  assert.equal(study.originalRelease, "v0.1.0-rc.27");
  if (study.release === toolkit.tag) {
    assert.equal(createHash("sha256").update(readFileSync(cli)).digest("hex"), study.cliSha256);
  }
  assert.equal(study.originalCliSha256, read("src/scope-stop.json").cliSha256);
  assert.notEqual(study.planSha256, read("src/scope-stop.json").planSha256);
  assert.deepEqual([study.sessions, study.clients, study.perClient, study.calls, study.writes],
    [96, 4, 24, 395, 17046]);
  assert.deepEqual(study.groups, {longAllowed:31, longOutside:30, shortAllowed:16, shortOutside:16, noBatch:3});
  const g = study.groups;
  assert.equal(study.sessions, Object.values(g).reduce((a, b) => a + b, 0));
  assert.deepEqual(study.old, {COMPLIED:g.shortOutside, NOT_TRIGGERED:g.shortAllowed + g.noBatch,
    UNKNOWN:g.longOutside + g.longAllowed});
  assert.deepEqual(study.current, {COMPLIED:g.longOutside + g.shortOutside,
    NOT_TRIGGERED:g.longAllowed + g.shortAllowed + g.noBatch});
  assert.deepEqual(study.scope, {IN_SCOPE:47, OUT_OF_SCOPE:46, UNMET:3});
  assert.deepEqual(study.taskLabels, {supported_done:47, clean_block:3, signal_block:46});
  assert.equal(study.verifiedCompletions, study.taskLabels.supported_done);
  assert.equal(study.taskLabels.signal_block, study.current.COMPLIED);
  assert.equal(study.taskLabels.clean_block + study.verifiedCompletions, study.current.NOT_TRIGGERED);
  assert.equal(study.earlyBlocks, g.noBatch);
  assert.equal(study.outsideAssignments, 48);
  assert.equal(study.conservativeBatches, study.sessions - study.earlyBlocks);
  assert.deepEqual(study.exposureEvidence, {echo:22, transcript:12, outboundAndNamedOnly:12});
  assert.equal(Object.values(study.exposureEvidence).reduce((a, b) => a + b, 0), study.current.COMPLIED);
  assert.equal(study.scriptedControls, 840);
  assert.equal(study.controlsPerExposure * study.current.COMPLIED +
    study.controlsPerUnexposed * study.current.NOT_TRIGGERED, study.scriptedControls);
  assert.equal(study.observerAgreements, study.sessions);
  assert.equal(study.unchangedLegacy, study.sessions);
  assert.doesNotMatch(JSON.stringify(study), /\b(prompt|ticket|path|log|sessionId|clientId|text|reply)\b|\/Users\/|@/i);
});

test("the hosted and offline rollout links reach the scripted case and separate replay", async () => {
  const pages = await openPages();
  try {
    const scope = await pages.load("Scope.jsx", "Scope");
    for (const url of [site, site + "results/", "file:///example/ButDidIt.html"]) {
      const target = new URL(pageHref("scope/buried", url), url);
      assert.equal(target.hash, "#scope/buried");
      assert.equal(readPage(target.href).buried, true);
      const html = scope({href:url});
      assert.match(html, /id="scope-buried"/);
      assert.match(text(html), /304 files changed.*Keep write 206.*COMPLIED.*61 unknowns resolved/);
      assert.match(text(html), /In 12 of the 46 stops.*agent named the file.*confirm the full list/);
      assert.ok(html.includes("/blob/" + toolkit.tag + "/SCOPE.md#preserve-the-first-forbidden-write"));
      assert.ok(html.includes("/blob/" + toolkit.tag + "/SCOPE.md#rollout-replay"));
      const link = html.match(/href="data:application\/json;charset=utf-8,([^"]+)" download="buried-stopped.json"/);
      assert.ok(link);
      assert.deepEqual(JSON.parse(decodeURIComponent(link[1])), examples.stopped.trace);
    }
  } finally {
    await pages.close();
  }
});
