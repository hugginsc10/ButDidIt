import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {site} from "../src/links.js";
import {cases, clients, rows} from "../src/rc19.js";

const read = name => readFileSync(new URL("../" + name, import.meta.url), "utf8");
const html = read("index.html");
const meta = Object.fromEntries([...html.matchAll(/<meta (?:name|property)="([^"]+)" content="([^"]*)"/g)]
  .map(([, key, value]) => [key, value]));

test("Open Graph and Twitter share one hook, one purpose and one image", () => {
  for (const key of ["title", "description", "image", "image:alt"]) {
    assert.ok(meta["og:" + key], key);
    assert.equal(meta["twitter:" + key], meta["og:" + key], key);
    assert.equal(html.split(`"og:${key}"`).length, 2, key);
  }
  assert.equal(meta["twitter:card"], "summary_large_image");
  assert.equal(meta.author, "Chas Huggins");
  assert.match(meta["og:title"], /^Zero seen\. One was there\. .*AI agent.*ButDidIt/);
  assert.match(meta["og:description"], /Python CLI and library.*AI agent’s claim.*records of its tool calls/);
  assert.match(meta["og:image"].slice(site.length), /^social\.png\?v=[\w-]+$/);
});

test("the page names one absolute public URL", () => {
  assert.equal(meta["og:url"], site);
  assert.deepEqual([...html.matchAll(/<link rel="canonical" href="([^"]*)"/g)].map(match => match[1]), [site]);
  assert.ok(meta["og:image"].startsWith(site));
  assert.equal(meta.robots, "noindex,nofollow");
});

test("the share copy matches the saved study and leaves out the earlier pilot", () => {
  const copy = meta["og:description"] + meta["og:image:alt"];
  assert.ok(meta["og:description"].includes(
    `${rows.length} saved live sessions from ${clients.length} coding agents on ${cases.length} tasks`));
  assert.ok(meta["og:image:alt"].includes(
    `${clients.length} coding agents × ${cases.length} tasks = ${rows.length} saved live sessions`));
  assert.doesNotMatch(meta["og:title"] + copy, /\b40\b|pilot|lied|lying|\bbest\b|\brank|every mistake/i);
});

test("the card artwork says what its alt text says and the scorecard keeps its link", () => {
  const card = read("src/scorecard.js");
  for (const line of ["Zero seen.", "One was there.", "Check what your AI agent actually did.",
    "4 coding agents × 6 tasks = 24 saved live sessions"]) {
    assert.ok(card.includes(`type("${line}"`), line);
    assert.ok(meta["og:image:alt"].includes(line), line);
  }
  assert.ok(card.includes('score ? "#challenge" : "#zero-seen"'));
});
