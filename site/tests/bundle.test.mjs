// Run npm run build first. These read the built files in dist/client.
import {test} from "node:test";
import assert from "node:assert/strict";
import {readdirSync, readFileSync} from "node:fs";
import {gzipSync} from "node:zlib";

// 20% below the single 504.05 kB (128.37 kB gzip) script that loaded before pages were split.
const budget = {raw: 403_000, gzip: 102_700};
const root = new URL("../dist/client/", import.meta.url);
const read = url => readFileSync(url, "utf8");

// Every script the browser fetches before a reader opens another page. That covers the entry,
// each modulepreload and anything those files import statically.
function firstLoad() {
  const html = read(new URL("index.html", root));
  const queue = [...html.matchAll(/<(?:script|link)\b[^>]*?\b(?:src|href)="([^"]+\.js)"/g)]
    .map(match => new URL(match[1], root).href);
  const files = new Map();
  while (queue.length) {
    const url = queue.pop();
    if (files.has(url)) continue;
    const code = read(new URL(url));
    files.set(url, code);
    for (const [, path] of code.matchAll(/\bimport\s*(?:[\w$\s{},*]+?\bfrom\s*)?["'](\.[^"']+\.js)["']/g)) {
      queue.push(new URL(path, url).href);
    }
  }
  return files;
}

test("the first home page view stays within its JavaScript budget", () => {
  const files = [...firstLoad().values()];
  assert.ok(files.length > 0);
  const raw = files.reduce((sum, code) => sum + Buffer.byteLength(code), 0);
  const gzip = files.reduce((sum, code) => sum + gzipSync(code).length, 0);
  console.log(`First view JavaScript: ${files.length} file(s), ${raw} bytes, ${gzip} gzip`);
  assert.ok(raw <= budget.raw, `${raw} bytes is over the ${budget.raw} budget`);
  assert.ok(gzip <= budget.gzip, `${gzip} gzip bytes is over the ${budget.gzip} budget`);
});

test("off-home pages and the earlier pilot stay out of the first view", () => {
  const first = firstLoad();
  const assets = new URL("assets/", root);
  const later = readdirSync(assets).filter(name => name.endsWith(".js"))
    .map(name => new URL(name, assets).href).filter(url => !first.has(url)).map(url => read(new URL(url)));
  const home = [...first.values()].join("\n");
  for (const marker of ["gate-title", "pipeline-title", "lab-title", "results-title", "challenge-title",
    "zero-title", "rc19-title", "RC14 candidate"]) {
    assert.ok(!home.includes(marker), marker + " loads with the home page");
    assert.ok(later.some(code => code.includes(marker)), marker + " is missing from the build");
  }
});

test("every page that replaces the home page has a loader and a failed load can recover", () => {
  const source = name => read(new URL("../src/" + name, import.meta.url));
  const keys = (text, value) => [...text.matchAll(new RegExp(`^  "?([\\w-]+)"?: ${value}`, "gm"))]
    .map(match => match[1]).sort();
  const pages = keys(source("App.jsx").split("const pages = {")[1].split("};")[0], "\\[");
  const code = source("Pages.jsx");
  assert.equal(pages.length, 7);
  assert.deepEqual(keys(code, "\\(\\) => import\\("), pages);
  assert.match(code, /role="alert"/);
  assert.match(code, /window\.location\.reload\(\)/);
});
