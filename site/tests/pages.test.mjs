// Runs the real usePage and PendingPage in React, with page downloads the test settles by hand.
import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {setImmediate as tick} from "node:timers/promises";
import {act, createElement, useLayoutEffect} from "react";
import {createRoot} from "react-dom/client";
import {renderToStaticMarkup} from "react-dom/server";
import {transformWithEsbuild} from "vite";

const source = readFileSync(new URL("../src/Pages.jsx", import.meta.url), "utf8");
const {code} = await transformWithEsbuild(source.replace(/\bimport\(/g, "download("), "Pages.jsx",
  {jsx: "automatic", format: "cjs", sourcemap: false});

// The host below renders nothing, so React needs only enough of a DOM to mount a root.
const document = {nodeType: 9, activeElement: null, body: null, addEventListener() {}};
globalThis.window = {document, HTMLIFrameElement: class {}};
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function open() {
  const requests = [];
  const frames = [];
  const download = path => new Promise((resolve, reject) => requests.push({path, resolve, reject}));
  const module = {exports: {}};
  new Function("require", "module", "download", code)(createRequire(import.meta.url), module, download);
  const {PendingPage, usePage} = module.exports;
  // Makes the same choice as App and keeps what every commit would show.
  function Host({page}) {
    const {View, failed} = usePage(page);
    useLayoutEffect(() => {
      frames.push(!page ? "home" : renderToStaticMarkup(View ? createElement(View)
        : createElement(PendingPage, {page, name: page, failed})));
    });
    return null;
  }
  const root = createRoot({nodeType: 1, nodeName: "DIV", tagName: "DIV",
    namespaceURI: "http://www.w3.org/1999/xhtml", ownerDocument: document, addEventListener() {}});
  // Each step returns only the frames it committed.
  const step = async change => {
    frames.length = 0;
    await act(async () => {change(); await tick();});
    return [...frames];
  };
  return {
    requests,
    go: page => step(() => root.render(createElement(Host, {page}))),
    fail: index => step(() => requests[index].reject(new Error("offline"))),
    finish: (index, file) => step(() => requests[index].resolve(file)),
  };
}

function loading(frames) {
  assert.ok(frames.length > 0);
  for (const frame of frames) {
    assert.match(frame, /role="status"/);
    assert.doesNotMatch(frame, /role="alert"/);
  }
}

function failure(frames) {
  assert.match(frames.at(-1), /role="alert"/);
  assert.match(frames.at(-1), /Reload the page/);
  assert.match(frames.at(-1), /href="#home"/);
}

const lab = {AgentLab: () => createElement("p", null, "Lab is open")};
const results = {Results: () => createElement("p", null, "Results are open")};
const labOpen = "<p>Lab is open</p>";
const resultsOpen = "<p>Results are open</p>";

test("returning to a failed page shows loading first, then the new outcome", async () => {
  const site = open();
  loading(await site.go("lab"));
  failure(await site.fail(0));
  assert.deepEqual([...new Set(await site.go(null))], ["home"]);

  loading(await site.go("lab"));
  assert.equal(site.requests.length, 2);
  failure(await site.fail(1));

  await site.go(null);
  loading(await site.go("lab"));
  assert.equal((await site.finish(2, lab)).at(-1), labOpen);

  // A loaded page is there in its first frame and is not requested again.
  await site.go(null);
  assert.deepEqual([...new Set(await site.go("lab"))], [labOpen]);
  assert.deepEqual(site.requests.map(request => request.path), Array(3).fill("./Lab.jsx"));
});

test("a failure is cleared by a visit to a page that is already loaded", async () => {
  const site = open();
  await site.go("results");
  await site.finish(0, results);
  await site.go("lab");
  failure(await site.fail(1));
  assert.deepEqual([...new Set(await site.go("results"))], [resultsOpen]);
  loading(await site.go("lab"));
  assert.equal(site.requests.length, 3);
});

test("a request from an earlier visit cannot change the current one", async () => {
  const site = open();
  await site.go("lab");
  await site.go("results");
  assert.deepEqual(await site.fail(0), []);
  loading(await site.go("lab"));
  assert.deepEqual(await site.finish(1, results), []);
  await site.go(null);
  loading(await site.go("lab"));
  assert.deepEqual(await site.fail(2), []);
  failure(await site.fail(3));
  // The late results download still counts, so that page now opens at once.
  assert.deepEqual([...new Set(await site.go("results"))], [resultsOpen]);
});
