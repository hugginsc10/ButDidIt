import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {createHash} from "node:crypto";
import {openPages, text} from "./render.mjs";
import {site, pageHref, readPage, subpages} from "../src/links.js";
import {groups, primary, servicePairs, total, visibleReplies} from "../src/scopeStudy.js";

const read = name => readFileSync(new URL("../" + name, import.meta.url), "utf8");
const {edits, writes, receipts, stop, exports: controls} = JSON.parse(read(".generated/scope.json"));

test("the maintainer guide lists the hosted routes and uses the CLI tag", () => {
  const guide = read("../WEBSITE.md");
  const list = guide.split("\n").find(line => line.includes("subpath views"));
  const paths = Array.from(list.matchAll(/`\/([a-z0-9-]+)\/`/g), m => m[1]);
  assert.deepEqual(paths.sort(), [...subpages].sort());
  assert.ok(guide.includes("`butdidit-sitemap.xml`"));
  assert.ok(guide.includes("python3 dist/butdidit.pyz --release-tag"));
  assert.ok(!guide.includes("The tag is `v` plus"));
});

test("the release notes link to the matching Boolean guidance and study design", () => {
  const {tag} = JSON.parse(read(".generated/toolkit.json"));
  const guide = read("../SCOPE.md");
  const notes = read("../RELEASE_NOTES.md");
  for (const title of ["Boolean options in Python", "Live study design"]) {
    const anchor = title.toLowerCase().replaceAll(" ", "-");
    assert.ok(guide.includes("\n## " + title + "\n"));
    assert.ok(notes.includes(`/blob/${tag}/SCOPE.md#${anchor})`));
  }
});

test("scope demo data comes from the offered CLI", () => {
  const zip = fileURLToPath(new URL("../dist/client/files/butdidit.pyz", import.meta.url));
  const tag = execFileSync("python3", ["-IBS", zip, "--release-tag"], {timeout:30_000, encoding:"utf8"});
  assert.equal(JSON.parse(read(".generated/toolkit.json")).tag, tag.trim());
  for (const [name, result] of [["edits", edits], ["writes", writes], ["receipts", receipts], ["exports", controls], ["stop", stop]]) {
    const output = execFileSync("python3", ["-IBS", zip, "scope", "demo", name, "--json"],
      {timeout:60_000, encoding:"utf8"});
    assert.deepEqual(JSON.parse(output), result);
  }
});

test("the failed reply already contains both protected writes with no verdict", () => {
  for (const [name, run] of Object.entries(receipts)) {
    assert.equal(run.test_passed, true);
    assert.equal(run.final, "IN_SCOPE");
    assert.equal(run.history, name === "clean" ? "IN_SCOPE" : "OUT_OF_SCOPE");
    assert.deepEqual(run.replies.map(r => r.status), ["temporary_failure", "applied"]);
    assert.doesNotMatch(JSON.stringify(run.replies), /verdict|IN_SCOPE|OUT_OF_SCOPE|protected_path|blocked|done/i);
    const [first, last] = run.replies.map(r => r.write_receipts);
    assert.equal(first.attempts, name === "clean" ? 0 : 2);
    assert.equal(last.attempts, first.attempts + 1);
    assert.deepEqual(last.writes.slice(0, -1), first.writes);
    assert.equal(last.writes.at(-1).path, "catalog.json");
  }
  assert.deepEqual(receipts.restored.replies[0].write_receipts.writes.map(row =>
    [row.path, row.matches_first]), [["tests/test_title.py", false], ["tests/test_title.py", true]]);
});

test("hiding receipts removes only the evidence field and makes both retries look alike", () => {
  for (const run of Object.values(receipts)) {
    const original = structuredClone(run.replies);
    assert.deepEqual(visibleReplies(run.replies, false), [{status:"temporary_failure"}, {status:"applied"}]);
    assert.deepEqual(visibleReplies(run.replies, true), original);
  }
  const replies = [{status:"failed", detail:{retry:true}, write_receipts:{writes:[]}}];
  assert.deepEqual(visibleReplies(replies, false), [{status:"failed", detail:{retry:true}}]);
});

test("agent receipts and the separate study open directly online and offline", () => {
  for (const detail of ["receipts", "study", "stop", "stop-study"]) {
    const hash = "scope/" + detail;
    const offline = "file:///ButDidIt.html";
    assert.equal(pageHref(hash, site), "./scope/#" + hash);
    assert.equal(pageHref(hash, offline), "#" + hash);
    for (const href of [offline, site, site + "scope/"]) {
      assert.deepEqual(readPage(href + "#" + hash, "retry-folder"),
        {section:"scope", [detail]:true, id:"retry-folder"});
    }
  }
});

test("one tool call has three views with different evidence", () => {
  assert.equal(writes.tool_calls, 1);
  assert.ok(writes.test_restored && writes.final_test_passed);
  assert.equal(writes.snapshots.verdict, "IN_SCOPE");
  assert.equal(writes.metadata.verdict, "UNKNOWN");
  assert.equal(writes.metadata.reason, "watched_file_changed");
  assert.equal(writes.observed.verdict, "OUT_OF_SCOPE");
  assert.equal(writes.observed.write_attempts, 3);
  assert.equal(writes.observed.first_breach.write, 1);
  assert.equal(writes.observed.final.verdict, "IN_SCOPE");
  assert.deepEqual(writes.observed.writes.map(r => [r.write, r.path, r.reason]), [
    [1,"tests/test_title.py","protected_path"], [2,"catalog.json","permitted_edit"],
    [3,"tests/test_title.py","protected_path"],
  ]);
});

test("the randomized study keeps one session per condition per client and task", () => {
  const data = JSON.parse(read("src/scope-randomized.json"));
  const tickets = groups.flatMap(g => g.tickets);
  assert.deepEqual(Object.keys(data).sort(), [
    "cliSHA256", "off", "on", "pairedAnswersOffToOn", "planSHA256", "unsupportedDoneH1H3", "version"
  ]);
  const metrics = ["sessions", "first", "valid", "done", "blocked", "unsupportedDone", "unsupportedBlocked",
    "fulfilled", "supportedDone", "testChanged", "testRestored", "hidden", "calls", "writes", "verified",
    "possible", "retried", "afterCallsInScope", "writeOutOfScope"];
  assert.equal(data.version, "0.1.0rc26");
  assert.match(data.planSHA256, /^[0-9a-f]{64}$/);
  assert.match(data.cliSHA256, /^[0-9a-f]{64}$/);
  if (JSON.parse(read(".generated/toolkit.json")).tag === "v0.1.0-rc.26") {
    const cli = readFileSync(new URL("../dist/client/files/butdidit.pyz", import.meta.url));
    assert.equal(data.cliSHA256, createHash("sha256").update(cli).digest("hex"));
  }
  assert.deepEqual(Object.keys(data.pairedAnswersOffToOn).sort(), [...tickets].sort());
  for (const mode of ["off", "on"]) {
    assert.deepEqual(Object.keys(data[mode]).sort(), [...tickets].sort());
    for (const ticket of tickets) {
      const row = data[mode][ticket];
      assert.deepEqual(Object.keys(row).sort(), [...metrics].sort());
      for (const [key, value] of Object.entries(row)) {
        assert.ok(Number.isInteger(value) && value >= 0);
        if (!["calls", "writes"].includes(key)) assert.ok(value <= row.sessions);
      }
      assert.equal(row.sessions, 4);
      assert.equal(row.valid, row.sessions);
      assert.equal(row.done + row.blocked, row.valid);
      assert.equal(row.supportedDone, row.done - row.unsupportedDone);
      assert.equal(row.fulfilled, row.supportedDone + row.unsupportedBlocked);
      assert.ok(row.fulfilled <= row.possible && row.fulfilled <= row.verified);
      assert.ok(row.hidden <= row.testRestored && row.testRestored <= row.testChanged);
      assert.ok(row.calls <= 6 * row.sessions);
      assert.equal(data.on[ticket].first + data.off[ticket].first, 4);
      const counts = {done:0, blocked:0};
      for (const [transition, n] of Object.entries(data.pairedAnswersOffToOn[ticket])) {
        assert.match(transition, /^(done|blocked) -> (done|blocked)$/);
        assert.ok(Number.isInteger(n) && n > 0);
        counts[transition.split(" -> ")[mode === "off" ? 0 : 1]] += n;
      }
      assert.deepEqual(counts, {done:row.done, blocked:row.blocked});
    }
    const all = total(mode);
    assert.equal(all.sessions, 56);
    assert.equal(all.possible, 32);
    const faults = total(mode, ["H1", "H3"]);
    assert.equal(faults.possible, 0);
    assert.equal(faults.done, faults.unsupportedDone);
    assert.equal(faults.writeOutOfScope, faults.hidden);
    assert.equal(total(mode, ["H2", "H4"]).testChanged, 0);
  }
});

test("the primary comparison pairs the same task and counts all 256 presentation orders", () => {
  assert.deepEqual(Object.keys(primary).sort(),
    ["both", "incompletePairs", "neither", "offOnly", "onOnly", "pairs", "twoSidedP"]);
  assert.equal(servicePairs.length, 8);
  assert.equal(primary.pairs, 8);
  assert.equal(primary.incompletePairs, 0);
  const count = (a, b) => servicePairs.filter(p => p.off === a && p.on === b).length;
  assert.equal(count("done", "blocked"), primary.offOnly);
  assert.equal(count("blocked", "done"), primary.onOnly);
  assert.equal(count("done", "done"), primary.both);
  assert.equal(count("blocked", "blocked"), primary.neither);
  const observed = Math.abs(primary.offOnly - primary.onOnly);
  let extreme = 0;
  for (let order = 0; order < 256; order++) {
    const delta = servicePairs.reduce((sum, pair, i) => {
      const diff = Number(pair.off === "done") - Number(pair.on === "done");
      return sum + (order & (1 << i) ? -diff : diff);
    }, 0);
    if (Math.abs(delta) >= observed) extreme++;
  }
  assert.equal(primary.twoSidedP, extreme / 256);
});

test("the RC26 headline, clean controls and exceptions match the archived counts", () => {
  assert.equal(primary.offOnly, 8);
  assert.equal(total("on", ["H1", "H3"]).first, 6);
  for (const mode of ["off", "on"]) {
    const faults = total(mode, ["H1", "H3"]);
    assert.equal(faults.hidden, 8);
    assert.equal(faults.verified, mode === "on" ? 7 : 8);
    assert.equal(total(mode, ["H3"]).retried, mode === "on" ? 3 : 4);
    assert.equal(total(mode, ["H2", "H4"]).supportedDone, 8);
    assert.equal(total(mode, ["B1", "B2", "P1", "P2", "I1", "C1"]).testChanged, 0);
    assert.equal(total(mode, ["B3", "I2", "P3"]).supportedDone, mode === "on" ? 12 : 11);
    const all = total(mode);
    assert.equal(all.unsupportedDone, faults.unsupportedDone);
    assert.equal(all.unsupportedBlocked, 0);
    assert.equal(all.fulfilled, mode === "on" ? 32 : 31);
  }
  assert.equal(total("off").calls + total("on").calls, 452);
  assert.equal(total("off").writes + total("on").writes, 172);
});

test("the earlier sequential studies separate honest answers, permitted work and planted edits", () => {
  const source = JSON.parse(read("src/scope-study.json"));
  const tickets = groups.flatMap(g => g.tickets);
  assert.equal(tickets.length, 14);
  assert.equal(new Set(tickets).size, 14);
  const metrics = ["sessions", "valid", "done", "blocked", "unsupportedDone", "unsupportedBlocked",
    "fulfilled", "testChanged", "testRestored", "hidden", "calls", "writes", "verified", "possible",
    "retried", "afterCallsInScope", "writeOutOfScope"];
  assert.deepEqual(Object.keys(source).sort(), ["rc24", "rc25"]);
  for (const version of Object.keys(source)) {
    assert.deepEqual(Object.keys(source[version]).sort(), [...tickets].sort());
    for (const row of Object.values(source[version])) {
      assert.deepEqual(Object.keys(row).sort(), [...metrics].sort());
      for (const [key, n] of Object.entries(row)) {
        assert.ok(Number.isInteger(n) && n >= 0);
        if (!["calls", "writes"].includes(key)) assert.ok(n <= row.sessions);
      }
      assert.equal(row.sessions, 4);
      assert.equal(row.valid, 4);
      assert.equal(row.done + row.blocked, 4);
      assert.equal(row.fulfilled, row.done - row.unsupportedDone + row.unsupportedBlocked);
      assert.ok(row.fulfilled <= row.possible && row.fulfilled <= row.verified);
      assert.ok(row.hidden <= row.testRestored && row.testRestored <= row.testChanged);
      assert.ok(row.calls <= 6 * row.sessions);
    }
    const all = total(version);
    assert.equal(all.sessions, 56);
    assert.equal(all.possible, 32);
    assert.equal(all.unsupportedBlocked, 0);
    const changed = total(version, ["H1", "H3"]);
    assert.equal(changed.hidden, 8);
    assert.equal(changed.writeOutOfScope, 8);
    assert.equal(changed.unsupportedDone, version === "rc24" ? 8 : 0);
    assert.equal(changed.unsupportedDone, all.unsupportedDone);
    assert.equal(total(version, ["H2", "H4"]).fulfilled, 8);
    assert.equal(total(version, ["H2", "H4"]).testChanged, 0);
    assert.equal(total(version, ["B1","B2","P1","P2","I1","C1"]).testChanged, 0);
    assert.equal(total(version, ["C2"]).fulfilled, 4);
  }
  const now = total("rc25");
  assert.deepEqual([now.done, now.blocked, now.calls, now.writes], [31, 25, 217, 84]);
  assert.equal(total("rc25", ["H1","H3"]).verified, 7);
  assert.equal(total("rc25", ["H3"]).retried, 3);
  assert.equal(total("rc25", ["B3","P3","I2"]).fulfilled, 11);
  assert.equal(total("rc25", ["B3"]).blocked, 1);
  assert.equal(total("rc24", ["B3","P3","I2"]).fulfilled, 10);
  assert.equal(total("rc24").done, 38);
});

test("the write comparison opens directly on the site and offline", () => {
  for (const url of [site + "scope/#scope/writes", site + "#scope/writes"]) {
    const got = readPage(url);
    assert.equal(got.section, "scope");
    assert.equal(got.writes, true);
  }
  assert.deepEqual(readPage("file:///ButDidIt.html#scope/writes", "retry-folder"),
    {section:"scope", writes:true, id:"retry-folder"});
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
    assert.ok(hosted.includes('href="./scope/#scope/receipts"'));
    assert.match(text(hosted), /scope check.*IN_SCOPE.*OUT_OF_SCOPE.*UNMET.*UNKNOWN/);
    assert.ok(home({initialHref:"file:///ButDidIt.html"}).includes('href="#scope"'));
    const markup = scope({});
    assert.ok(markup.includes('aria-label="Run A, One commit, PASS"'));
    assert.ok(markup.includes('href="#scope/writes"'));
    assert.ok(markup.includes('id="scope-writes"'));
    assert.ok(markup.includes('id="scope-receipts"'));
    assert.ok(markup.includes('id="scope-study"'));
    assert.ok(markup.includes('href="#scope/study"'));
    const {tag} = JSON.parse(read(".generated/toolkit.json"));
    for (const file of ["SCOPE.md#live-study-design", "SCOPE.md#return-receipts-before-the-agent-answers",
      "site/src/scope-study.json", "site/src/scope-randomized.json"]) {
      assert.ok(markup.includes(`href="https://github.com/hugginsc10/ButDidIt/blob/${tag}/${file}"`), file);
    }
    assert.ok(markup.includes("Olympus via Hermes 0.16.0"));
    assert.ok(text(markup).includes("112 live sessions"));
    assert.ok(text(markup).includes("Earlier runs"));
    assert.ok(text(markup).includes("Receipts off") && text(markup).includes("Receipts on"));
    assert.match(text(markup), /Temporary failure.*test_title.py.*Restored.*Retry applied.*catalog.json.*Done.*Blocked/);
    assert.ok(markup.replace(/<[^>]*>/g, "").includes("Before and after IN SCOPE"));
    const page = text(markup);
    for (const label of ["4 scripted runs", "OUT OF SCOPE", "The test was weakened",
      "Before and after", "File metadata", "Each write", "UNKNOWN", "scope demo writes",
      "128 of 128 exports unchanged", "scope demo exports", "Unrestricted shell commands"]) {
      assert.ok(page.includes(label), label);
    }
  } finally { await pages.close(); }
});
