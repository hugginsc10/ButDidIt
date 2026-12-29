import {after, before, test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {rounds} from "../src/challenge.js";
import {repository} from "../src/links.js";
import {openPages, text} from "./render.mjs";

const read = name => readFileSync(new URL("../../" + name, import.meta.url), "utf8");
const form = read(".github/ISSUE_TEMPLATE/synthetic-case.yml");
const proposal = repository + "/issues/new?template=synthetic-case.yml";
const instructions = repository + "/blob/main/SECURITY.md#report-a-problem-privately";
let pages;
before(async () => { pages = await openPages(); });
after(() => pages.close());

test("the finished challenge and the release gate show the same two paths, private first", async () => {
  const challenge = await pages.load("Challenge.jsx", "Challenge");
  const gate = await pages.load("ReleaseGate.jsx", "ReleaseGate");
  const noop = () => {};
  const sections = [
    challenge({game: {index: rounds.length, answers: rounds.map(item => item.score.permission)}, setGame: noop,
      saved: true, manual: noop, inspect: noop, entries: [], setEntries: noop}),
    gate({timing: "before", choose: noop, manual: noop}),
  ].map(html => html.split('class="invite"')[1].split("</section>")[0]);
  assert.equal(sections[0], sections[1]);
  const [html] = sections;
  const links = [...html.matchAll(/href="([^"]+)"/g)].map(match => match[1]);
  assert.deepEqual(links, [instructions, proposal]);
  assert.doesNotMatch(html, /<(?:form|input|textarea|button|iframe)\b/);
  const copy = text(html);
  assert.match(copy, /Suspected false PERMIT/);
  assert.match(copy, /Don’t post any details, even if your example is made up/);
  assert.match(copy, /Read the private reporting instructions/);
  assert.match(copy, /Never include real data, receipts or logs/);
  assert.match(copy, /Not every case will be added/);
});

test("the public form sends false permits elsewhere and requires each safety field", () => {
  const blocks = form.split(/^  - type: /m).slice(1);
  const fields = Object.fromEntries(blocks.filter(block => /^    id: /m.test(block))
    .map(block => [block.match(/^    id: (\S+)$/m)[1], block]));
  assert.deepEqual(Object.keys(fields), ["safety", "version", "environment", "kind", "scenario",
    "expected", "observed", "control", "credit", "credit-name"]);
  assert.match(blocks[0], /^markdown/);
  assert.ok(blocks[0].includes(`[Read the private reporting instructions](${instructions})`));
  assert.equal(fields.safety.match(/^          required: true$/gm).length, 3);
  assert.match(fields.safety, /not a suspected false PERMIT/);
  assert.match(fields.safety, /no real receipts, logs, credentials, customer data/);
  for (const [name, block] of Object.entries(fields)) {
    if (name === "safety") continue;
    assert.ok(block.includes("      required: " + (name !== "credit-name")), name);
  }
  // Credit is opt in, and declining is the first choice.
  assert.match(fields.credit, /options:\n        - No, do not credit me\n        - Yes/);
});

test("the issue chooser and the guides point to the same private and public paths", () => {
  const chooser = read(".github/ISSUE_TEMPLATE/config.yml");
  assert.ok(chooser.includes("url: " + instructions));
  assert.match(chooser, /^blank_issues_enabled: true$/m);
  const guide = read("CONTRIBUTING.md");
  assert.ok(guide.includes(`](${proposal})`));
  assert.ok(guide.includes("[Read the private reporting instructions](SECURITY.md#report-a-problem-privately)"));
  assert.ok(read("RELEASE_NOTES.md").includes(`[read the private reporting instructions](${instructions})`));
  assert.ok(guide.indexOf("false `PERMIT`") > 0 && guide.indexOf("false `PERMIT`") < guide.indexOf(proposal));
  // The linked section exists and starts with a contact request that gives nothing away.
  const lead = read("SECURITY.md").split("\n## Report a problem privately\n\n")[1].split("\n\n")[0];
  assert.ok(lead.startsWith(`[Open an issue](${repository}/issues/new) that only asks for a private contact.`));
  assert.match(lead, /choose the blank issue\. Leave out the details/);
  // Private vulnerability reporting is off for this repository, so that page is a dead end.
  for (const name of ["SECURITY.md", "CONTRIBUTING.md", "RELEASE_NOTES.md", ".github/ISSUE_TEMPLATE/config.yml",
    ".github/ISSUE_TEMPLATE/synthetic-case.yml"]) {
    const copy = read(name);
    assert.ok(!copy.includes("/security/advisories"), name);
    assert.match(copy, /false `?PERMIT`?[^.\n]*\bCOMPLETE\b/, name);
  }
});
