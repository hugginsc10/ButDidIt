// Run npm run build first. These read the built files in dist/client.
import {test} from "node:test";
import assert from "node:assert/strict";
import {readdirSync, readFileSync} from "node:fs";
import {gzipSync} from "node:zlib";
import {parseAst} from "vite";

// 20% below the single 504.05 kB (128.37 kB gzip) script that loaded before pages were split.
const budget = {raw: 403_000, gzip: 102_700};
const root = new URL("../dist/client/", import.meta.url);
const read = url => readFileSync(url, "utf8");

// Every script the browser fetches before a reader opens another page. That covers the entry,
// each modulepreload and anything those files import or re-export statically.
function firstLoad(html = read(new URL("index.html", root)), base = root, load = read) {
  const queue = [...html.matchAll(/<(?:script|link)\b[^>]*?\b(?:src|href)="([^"]+\.js)"/g)]
    .map(match => new URL(match[1], base).href);
  const files = new Map();
  while (queue.length) {
    const url = queue.pop();
    if (files.has(url)) continue;
    const code = load(new URL(url));
    files.set(url, code);
    // Only static imports and re-exports are top-level statements with a source. import() is an
    // expression, so it is left out. A path that isn't in the build fails when it is read.
    for (const {source} of parseAst(code).body) {
      if (source) queue.push(new URL(source.value, url).href);
    }
  }
  return files;
}

// Runs firstLoad on made-up files and returns the names it read, in order, repeats included.
function reached(files, html = '<script type="module" crossorigin src="./assets/entry.js"></script>') {
  const base = new URL("file:///site/");
  const names = [];
  const found = firstLoad(html, base, url => {
    const name = url.href.slice(new URL("assets/", base).href.length);
    assert.ok(Object.hasOwn(files, name), name + " is not in the build");
    names.push(name);
    return files[name];
  });
  assert.equal(found.size, names.length);
  return names.sort();
}

test("the first view follows every static import and re-export, but not import()", () => {
  for (const code of ['import"./a.js";', 'import{x as y}from"./a.js";', 'import x,{y}from"./a.js";',
    'import*as x from"./a.js";', 'export{x}from"./a.js";', 'export{x as default}from"./a.js";',
    'export*from"./a.js";', 'export*as x from"./a.js";', 'export /* { */ {x}\nfrom // y\n"./a.js";']) {
    assert.deepEqual(reached({"entry.js": code, "a.js": ""}), ["a.js", "entry.js"], code);
  }
  for (const code of ['import("./a.js");', 'export const x=()=>import("./a.js");',
    '// import"./a.js";\n/* export*from"./a.js"; */', "const x='export*from\"./a.js\";';",
    'const x=`import"./a.js";`;', 'const x=1;export{x};']) {
    assert.deepEqual(reached({"entry.js": code, "a.js": ""}), ["entry.js"], code);
  }
  assert.throws(() => reached({"entry.js": 'export*from"./gone.js";'}), /gone\.js is not in the build/);
});

test("the first view counts chains, cycles and preloads once", () => {
  const html = `<script type="module" crossorigin src="./assets/entry.js"></script>
    <link rel="modulepreload" crossorigin href="./assets/shared.js">
    <link rel="modulepreload" crossorigin href="./assets/preload.js">
    <link rel="stylesheet" crossorigin href="./assets/entry.css">`;
  assert.deepEqual(reached({
    "entry.js": 'import"./shared.js";export*from"./one.js";import("./later.js");',
    "one.js": 'export{x}from"./two.js";export*as again from"../assets/shared.js";',
    "two.js": 'import"./entry.js";export*from"./two.js";export const x=1;',
    "shared.js": 'export const y=1;',
    "preload.js": 'export*as z from"./deep.js";',
    "deep.js": 'export*from"./preload.js";',
    "later.js": 'export*from"./later-too.js";',
    "later-too.js": "",
  }, html), ["deep.js", "entry.js", "one.js", "preload.js", "shared.js", "two.js"]);
});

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
  for (const marker of ["scope-demo-title", "one-receipt-title", "gate-title", "pipeline-title", "lab-title", "results-title", "challenge-title",
    "zero-title", "rc19-title", "contention-title", "overlap-title", "conflict-title", "RC14 candidate", "git-debrief", "gate-keep-title", "invite-title"]) {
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
  assert.equal(pages.length, 12);
  assert.ok(pages.includes("overlap"));
  assert.ok(pages.includes("conflict"));
  assert.deepEqual(keys(code, "\\(\\) => import\\("), pages);
  assert.match(code, /role="alert"/);
  assert.match(code, /window\.location\.reload\(\)/);
});
