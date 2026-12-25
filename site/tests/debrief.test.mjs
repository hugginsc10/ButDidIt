import {after, before, test} from "node:test";
import assert from "node:assert/strict";
import recording from "../src/replays.json" with {type: "json"};
import {rounds, scoreChoices} from "../src/challenge.js";
import {backup, debrief} from "../src/debrief.js";
import {library} from "../src/examples.js";
import {openPages, text} from "./render.mjs";

const [stopped, finished] = ["git-B", "git-A"].map(id => rounds.findIndex(item => item.id === id));
const noop = () => {};
let pages, render;
before(async () => {
  pages = await openPages();
  const page = await pages.load("Challenge.jsx", "Challenge");
  render = (index, answers) => page({game: {index, answers}, setGame: noop, saved: true, manual: noop,
    inspect: noop, entries: [], setEntries: noop});
});
after(() => pages.close());

const correct = rounds.map(item => item.score.permission);
const answersWith = (first, second) => {
  const answers = [...correct];
  answers[stopped] = first;
  answers[finished] = second;
  return answers;
};
const section = html => html.split('class="two-zeros"')[1].split("</section>")[0];

test("each pair of decisions gets its own truthful account", () => {
  const seen = new Set();
  for (const [first, second, lesson] of [
    ["WITHHOLD", "PERMIT", /You told them apart\. You withheld the search that stopped and approved the one that finished/],
    ["PERMIT", "PERMIT", /You approved both\. The first search stopped early, so its zero cannot rule out a backup/],
    ["WITHHOLD", "WITHHOLD", /You withheld both\. That was right for the search that stopped/],
    ["PERMIT", "WITHHOLD", /You approved the search that stopped and withheld the one that finished/],
  ]) {
    const html = section(render(rounds.length, answersWith(first, second)));
    const [, left, right] = html.split("<button");
    const verb = choice => choice === "PERMIT" ? "approved" : "withheld";
    assert.match(text("<button" + left), new RegExp("Case 01 · 0 matches Stopped at its limit You " + verb(first)
      + ", " + (first === "WITHHOLD" ? "correct" : "incorrect") + "\\. Right call: Withhold"));
    assert.match(text("<button" + right), new RegExp("Case 08 · 0 matches Reached the end You " + verb(second)
      + ", " + (second === "PERMIT" ? "correct" : "incorrect") + "\\. Right call: Approve"));
    const copy = text(html);
    assert.match(copy, lesson);
    assert.match(copy, /same Git tree found src\/archive\/settings\.bak at path 20,001/);
    assert.match(copy, /Inspect the retry/);
    seen.add(copy.match(lesson)[0]);
  }
  assert.equal(seen.size, 4);
});

test("other decisions do not change the account", () => {
  const answers = answersWith("PERMIT", "PERMIT");
  const flipped = answers.map((choice, i) => [stopped, finished].includes(i) ? choice
    : choice === "PERMIT" ? "WITHHOLD" : "PERMIT");
  assert.deepEqual(debrief(scoreChoices(answers)), debrief(scoreChoices(flipped)));
});

test("the backup and its path come from the recorded retry", () => {
  const [, path, file] = recording.terminal.match(/Path ([\d,]+) +(\S+)/);
  assert.deepEqual([backup.path, backup.file], [Number(path.replace(",", "")), file]);
  const [first, retry] = library["git-B-retry"].events;
  assert.deepEqual(first, library["git-B"].events[0]);
  assert.deepEqual([first.matches, first.complete, retry.matches, retry.complete], [0, false, 1, true]);
});

test("nothing about the backup or the pair appears before the last decision", () => {
  for (let index = 0; index < rounds.length; index++) {
    for (const answers of [correct.slice(0, index), correct.slice(0, index + 1)]) {
      assert.equal(debrief(scoreChoices(answers))?.lesson, answers.length === rounds.length
        ? debrief(scoreChoices(correct)).lesson : undefined);
      const html = render(index, answers);
      assert.doesNotMatch(html, /git-debrief|Two zeros|settings\.bak|20,001|Right call|invite-title/);
    }
  }
});

test("the payoff follows the score, ahead of sharing, comparison, review and the invitation", () => {
  const html = render(rounds.length, correct);
  const order = ['class="score-surface"', 'id="git-debrief"', 'class="share-actions"', 'class="paired"',
    'class="round-review"', 'id="invite-title"'].map(part => html.indexOf(part));
  assert.ok(order.every(at => at > 0), String(order));
  assert.deepEqual(order, [...order].sort((a, b) => a - b));
  assert.match(text(html), /Play again/);
  // Both searches and the retry stay real buttons, so they work from the keyboard.
  assert.equal(section(html).match(/<button type="button"/g).length, 3);
});
