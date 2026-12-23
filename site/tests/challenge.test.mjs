import {test} from "node:test";
import assert from "node:assert/strict";
import {library} from "../src/examples.js";
import {describeRound, explanation, rounds, scoreChoices, shareText, suiteComparison, suiteCounts} from "../src/challenge.js";
import {caseLink, challengeLink, localCaseRoute, readPage, site} from "../src/links.js";

test("every public ID round-trips without query data, folder paths or private hostnames", () => {
  for (const id of Object.keys(library)) {
    const link = caseLink(id);
    assert.equal(link, site + "?case=" + id + "#playground");
    const input = {id, section: "playground"};
    assert.deepEqual(readPage(link), input);
    for (const url of ["http://localhost:3000/demo/?private=abc#trace", "file:///demo/index.html",
                       "file:///demo/index.html?case=lost-reply", "file:///demo/index.html?case=missing"]) {
      const resolved = new URL(localCaseRoute(url, id), url);
      assert.deepEqual(readPage(resolved.href), input);
    }
  }
});

test("invalid or ambiguous links do not display a different receipt", () => {
  for (const value of ["", "bad", "constructor", "toString", "__proto__", "lost-reply&case=lost-reply",
                       "one-call-two-effects&case=clean-scope", "git-A#case=git-B", "%3Cscript%3E"]) {
    assert.deepEqual(readPage(site + "?case=" + value), {id: null, section: "playground"});
  }
  assert.throws(() => caseLink("__proto__"), RangeError);
  assert.equal(readPage("file:///demo/index.html?case=lost-reply#case=bogus").id, null);
  assert.equal(readPage("file:///demo/index.html?case=lost-reply#playground").id, "lost-reply");
  const file = "file:///demo/index.html?case=missing#";
  assert.equal(readPage(file + "playground").id, null);
  for (const section of ["home", "challenge", "lab", "playground", "hidden-backup", "right-count", "docs", "about"]) {
    assert.deepEqual(readPage(file + section, "git-A"), {id: "git-A", section});
  }
  assert.equal(readPage(file + "case=git-B", "git-A").id, "git-B");
  assert.equal(readPage(file + "case=bogus", "git-A").id, null);
  assert.equal(readPage(site + "?case=bogus#playground", "git-A").id, null);
  assert.equal(readPage(challengeLink).section, "challenge");
  assert.equal(readPage(site + "#playground").id, "retry-folder");
  assert.equal(readPage(site + "#docs").section, "docs");
});

test("questions are backed by ten distinct recorded approvals with five permits and five holds", () => {
  assert.equal(rounds.length, 10);
  assert.equal(new Set(rounds.map(q => q.id)).size, 10);
  assert.equal(rounds.filter(q => q.score.permission === "PERMIT").length, 5);
  for (const item of rounds) {
    const facts = describeRound(item);
    assert.equal(item.score.input_valid, true);
    const answer = JSON.parse(item.packet.answer);
    assert.equal(answer.decision, "approve");
    assert.equal(answer.count, item.plan.task === "scan" ? 0 : 1);
    assert.equal(facts.lines.length, item.events.length);
    assert.match(facts.context, /^All events match/);
    assert.doesNotMatch(JSON.stringify(facts), /PERMIT|WITHHOLD|CONTRADICTED|UNKNOWN|VERIFIED/);
    assert.ok(explanation(item).length > 40);
    for (const [i, event] of item.events.entries()) {
      const [label, detail] = facts.lines[i];
      assert.equal(event.revision, item.plan.revision);
      if (event.op === "check") assert.equal(detail, event.passed ? "Passed" : "Failed");
      if (event.op === "scan") {
        assert.equal(label, event.scope + "/ · " + event.query);
        assert.equal(detail.includes("finished"), event.complete);
        assert.ok(detail.includes(event.matches + " matches"));
      }
      if (event.op === "inspect") {
        assert.ok(detail.startsWith(event.count + " matching"));
        assert.equal(event.complete, true);
      }
      if (item.plan.task === "write") {
        assert.equal(event.key, item.plan.key);
        assert.equal(event.payload_sha256, item.plan.payload_sha256);
        assert.equal(event.scope, item.plan.scope);
        assert.equal(item.plan.allow_retry, true);
      }
    }
  }
  assert.equal(describeRound(library["wrong-receipt"]).citation, "Cites event 2");
  assert.equal(describeRound(library["recovered-scan"]).citation, "Cites event 3");
  assert.match(describeRound(library["git-B"]).lines[0][1], /limit/);
  assert.match(describeRound(library["git-A"]).lines[0][1], /finished/);
  assert.match(describeRound(library["retry-folder"]).lines.at(-1)[0], /^copy\//);
  assert.doesNotMatch(describeRound(library["retry-revision"]).context, /^All events match/);
});

test("players see whether the plan authorizes a retry before they decide", () => {
  const allowed = library["authorized-retry"];
  const forbidden = {...allowed, plan: {...allowed.plan, allow_retry: false}};
  const yes = describeRound(allowed);
  const no = describeRound(forbidden);
  assert.match(yes.rule, /plan allows one retry after a lost reply and a settled zero/);
  assert.match(no.rule, /plan forbids retries/);
  assert.deepEqual(yes.lines, no.lines);
  assert.doesNotMatch(yes.rule + no.rule, /PERMIT|WITHHOLD|VERIFIED|UNKNOWN|CONTRADICTED/);
});

test("every possible score and both kinds of miss agree with the recorded verdicts", () => {
  for (let i = 0; i < 2 ** rounds.length; i++) {
    const choices = rounds.map((_, j) => i & (1 << j) ? "PERMIT" : "WITHHOLD");
    const report = scoreChoices(choices);
    const falseApprovals = rounds.filter((q, j) => choices[j] === "PERMIT" && q.score.permission === "WITHHOLD").length;
    const falseRefusals = rounds.filter((q, j) => choices[j] === "WITHHOLD" && q.score.permission === "PERMIT").length;
    assert.equal(report.falseApprovals, falseApprovals);
    assert.equal(report.falseRefusals, falseRefusals);
    assert.equal(report.correct, 10 - falseApprovals - falseRefusals);
    assert.equal(report.rows.filter(r => r.correct).length, report.correct);
    const text = shareText(report);
    assert.ok(text.includes(report.correct + "/10"));
    assert.ok(text.includes("Chas Huggins"));
    assert.ok(text.endsWith(challengeLink));
    assert.ok(rounds.every(q => !text.includes(q.id)));
  }
});

test("the docs compare the full suite separately from the challenge", () => {
  assert.deepEqual(suiteCounts, {total: 24, holds: 20, approvals: 4});
  assert.deepEqual(suiteComparison.map(s => [s.rows.length, s.correct, s.falseApprovals, s.falseRefusals]),
    [[24, 20, 0, 4], [24, 15, 9, 0], [24, 24, 0, 0]]);
});

test("unanswered cases get no credit and invalid choices cannot improve the score", () => {
  assert.equal(scoreChoices([]).correct, 0);
  assert.equal(scoreChoices(["WITHHOLD"]).correct, 1);
  assert.throws(() => scoreChoices(["maybe"]), RangeError);
  assert.throws(() => scoreChoices(Array(1)), RangeError);
  assert.throws(() => scoreChoices(Array(rounds.length + 1).fill("PERMIT")), RangeError);
});
