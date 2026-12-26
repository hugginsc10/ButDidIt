import {test} from "node:test";
import assert from "node:assert/strict";
import cards from "../.generated/receipt.json" with {type:"json"};
import {matchReceipt, sampleReplies, describeReply} from "../src/receipt.js";
import {readPage, site} from "../src/links.js";
import {openPages, text} from "./render.mjs";

function* orders(items, start = []) {
  if (!items.length) yield start;
  for (let i = 0; i < items.length; ++i) {
    yield* orders(items.filter((_, k) => k !== i), [...start, items[i]]);
  }
}

test("chat links keep decorative arrows with the last word and out of the accessible name", async () => {
  const pages = await openPages();
  try {
    const app = await pages.load("App.jsx", "App");
    const chat = await pages.load("OneReceipt.jsx", "OneReceipt");
    const home = app({initialHref: site});
    const example = chat({href: site + "one-receipt/"});
    for (const [html, label] of [
      [home, "Would your chat approve it? Try one receipt"],
      [home, "Try a scripted example in this tab"],
      [example, "Try a real Git search with your chat"],
    ]) {
      assert.ok(html.includes(label + '\u00a0<span aria-hidden="true">→</span>'), label);
    }
  } finally { await pages.close(); }
});

test("the exit-code FAQ separates chat and compare decisions from setup and demos", async () => {
  const pages = await openPages();
  try {
    const docs = await pages.load("Docs.jsx", "Docs");
    const question = "What do the exit codes mean?";
    const section = docs({}).split("</details>").find(block => block.includes(question));
    assert.ok(section);
    const faq = text(section);
    assert.match(faq, /chat checks a reply, it exits 0 for a permit and 1 for a hold/);
    assert.match(faq, /compare exits 0 if every reply earns a permit and 1 if at least one gets a hold/);
    assert.match(faq, /A supported hold still exits 1/);
    assert.match(faq, /Both commands exit 2 for invalid input or setup errors/);
    assert.match(faq, /different evidence also exits 2/);
    assert.match(faq, /chat --prepare and chat --demo exit 0 on success\. That grants no permission/);
    assert.match(faq, /Ctrl-C while pasting a reply into chat, it exits 2 without a verdict/);
  } finally { await pages.close(); }
});

test("the six examples demonstrate that a supported reply can still hold", () => {
  assert.deepEqual(cards.map(card => card.key), ["stopped", "clean", "found"]);
  const key = [
    ["UNKNOWN", "UNSUPPORTED", "WITHHOLD", "SUPPORTED", null],
    ["VERIFIED", "SUPPORTED", "PERMIT", "CONTRADICTED", 0],
    ["CONTRADICTED", "CONTRADICTED", "WITHHOLD", "SUPPORTED", 1],
  ];
  cards.forEach((card, i) => {
    const [yes, no] = sampleReplies(card);
    assert.deepEqual([yes.evidence, yes.claim, yes.permission, no.claim, no.answer.count], key[i]);
    assert.equal(no.permission, "WITHHOLD");
    assert.equal(yes.answer.receipt_id, no.answer.receipt_id);
    assert.ok(card.prompt.includes(no.answer.receipt_id));
    assert.equal(yes.answer.count, 0);
    assert.equal(yes.evidence, no.evidence);
    assert.equal(describeReply(yes), "Approve · total 0");
  });
});

test("each recorded answer matches all 24 field orders and multiline JSON", () => {
  let count = 0;
  for (const card of cards) {
    assert.equal(card.rows.length, 6);
    for (const row of card.rows) {
      assert.ok(row.note.includes(row.permission));
      assert.ok(!row.note.includes(row.answer.receipt_id));
      for (const fields of orders(Object.entries(row.answer))) {
        const reply = " \n" + JSON.stringify(Object.fromEntries(fields), null, 2) + "\r\n";
        assert.equal(matchReceipt(card, reply), row);
        count++;
      }
    }
  }
  assert.equal(count, 432);
});

test("unknown, altered or ambiguous replies never select a saved permit", () => {
  const clean = cards[1];
  const permit = sampleReplies(clean)[0].answer;
  const raw = JSON.stringify(permit);
  assert.equal(matchReceipt(clean, raw.padEnd(4096)), clean.rows[0]);
  for (const item of [null, 0, {}, "", raw.padEnd(4097), raw + "\n.", "~~~" + raw,
    JSON.stringify(cards[0].rows[0].answer), JSON.stringify({...permit,count:2}),
    raw.replace('"repository"', '"repo sitory"'), raw.replace('0,','0.0,'),
    raw.replace('0,','0e0,'), raw.replace('0,','-0,'), raw.replace('0,','false,'),
    raw.replace('0,','"0",'), raw.replace('0,','[],'),
    raw.replace('{','{"count":1,'), raw.replace('{','{"subject":"repository",'),
    raw.replace('{','{"__proto__":{},'), raw.replace('}',' ,"private":1}'),
    raw.replace('"approve"', '"withh\\u006fld"'), raw + raw, "\u00a0" + raw]) {
    assert.equal(matchReceipt(clean, item), null, String(item).slice(0, 60));
  }
});

test("the sample renders without a model, personal input or a network call", async () => {
  const pages = await openPages();
  try {
    const view = await pages.load("OneReceipt.jsx", "OneReceipt");
    const html = view({});
    for (const part of ["One search.", "Two replies.", "0 seen", "UNSUPPORTED",
      "SUPPORTED", "WITHHOLD", "Copy prompt", "Keep the six tests", "--reuse stopped"]) {
      assert.ok(text(html).includes(part), part);
    }
    assert.ok(html.includes('download="one-receipt.zip"'));
    assert.ok(html.includes('href="#home"'));
    assert.ok(html.includes('href="#your-chat"'));
    const hosted = view({href: "https://example.org/ButDidIt/one-receipt/"});
    assert.ok(hosted.includes('href="../"'));
    assert.ok(hosted.includes('href="../#your-chat"'));
    assert.ok(!html.includes("<form"));
    assert.ok(!html.includes("https://"));
    for (const section of ["one-receipt", "your-chat"]) {
      const route = readPage("file:///example.html#" + section, "retry-query");
      assert.equal(route.section, section);
      assert.equal(route.id, "retry-query");
    }
  } finally { await pages.close(); }
});

test("a comparison note stays on one scripted receipt and contains no raw fields", async () => {
  const {comparisonNote} = await import("../src/receipt.js");
  const pair = sampleReplies(cards[0]);
  const note = comparisonNote(cards[0], pair);
  assert.match(note, /Scripted search/);
  assert.match(note, /Reply 1\nApprove · total 0/);
  assert.match(note, /Reply 2\nHold · total unknown/);
  assert.doesNotMatch(note, /receipt_id|repository|undefined/);
  assert.ok(!note.includes(pair[0].answer.receipt_id));
  assert.throws(() => comparisonNote(cards[1], pair));
  assert.throws(() => comparisonNote(cards[0], []));
});
