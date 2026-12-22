import {test} from "node:test";
import assert from "node:assert/strict";
import {loadProgress, saveProgress} from "../src/progress.js";
import {rounds, describeRound, scoreChoices} from "../src/challenge.js";

function tab() {
  let stored = null;
  return {sessionStorage: {
    getItem: () => stored,
    setItem: (key, data) => { stored = data; },
    removeItem: () => { stored = null; },
  }};
}

test("reload restores each prompt, feedback and final score only within its tab", () => {
  const first = tab();
  const empty = {index: 0, answers: []};
  const answers = rounds.map(item => item.score.permission);
  for (let index = 0; index <= rounds.length; index++) {
    for (const length of [index, index + 1]) {
      if (length > rounds.length) continue;
      const game = {index, answers: answers.slice(0, length)};
      assert.equal(saveProgress(game, first), true);
      assert.deepEqual(loadProgress(first), game);
      assert.deepEqual(loadProgress(tab()), empty);
    }
  }
  assert.equal(scoreChoices(loadProgress(first).answers).correct, 10);
  assert.equal(saveProgress(empty, first), true);
  assert.equal(first.sessionStorage.getItem(), null);
  assert.deepEqual(loadProgress(first), empty);
});

test("storage failure keeps the round playable and clears a stale save when possible", () => {
  const game = {index: 1, answers: ["PERMIT"]};
  const empty = {index: 0, answers: []};
  const blocked = {get sessionStorage() { throw new Error("blocked"); }};
  assert.deepEqual(loadProgress(blocked), empty);
  assert.equal(saveProgress(game, blocked), false);
  const full = tab();
  saveProgress(game, full);
  full.sessionStorage.setItem = () => { throw new Error("quota"); };
  assert.equal(saveProgress({...game, index: 0}, full), false);
  assert.deepEqual(loadProgress(full), empty);
});

test("old decks, malformed data and impossible states reset safely", () => {
  const t = tab();
  const s = t.sessionStorage;
  const game = {index: 0, answers: ["WITHHOLD"]};
  saveProgress(game, t);
  const good = JSON.parse(s.getItem());
  for (const data of ["null", "not-json", " ".repeat(2048), ...[
    {deck: "old"}, {index: -1}, {index: 0.5}, {index: 11}, {index: 2},
    {answers: null}, {answers: ["permit"]}, {answers: ["PERMIT","PERMIT"]},
    {index: 10, answers: Array(11).fill("PERMIT")},
  ].map(extra => JSON.stringify({...good, ...extra}))]) {
    s.setItem("", data);
    assert.deepEqual(loadProgress(t), {index: 0, answers: []});
  }
  s.setItem("", JSON.stringify({...good, correct: 10, receipt: "spoiler"}));
  assert.deepEqual(loadProgress(t), game);
});

test("the two final cases state the same retry and citation rule", () => {
  const [a, b] = rounds.slice(-2).map(describeRound);
  assert.equal(a.rule, b.rule);
  assert.match(a.rule, /same folder and pattern/);
  assert.match(a.rule, /[Cc]ite the final scan/);
  assert.deepEqual(a.lines, b.lines);
  assert.notEqual(a.citation, b.citation);
  for (const item of rounds.filter(row => row.group === "Git demo")) {
    assert.match(item.title, /20,000/);
    assert.doesNotMatch(item.title, /^[AB] /);
  }
});
