import { test } from "node:test";
import assert from "node:assert/strict";
import { asset } from "../src/downloads.js";

test("ordinary builds keep download links relative to the launch page", () => {
  globalThis.window = {};
  try {
    assert.equal(asset("files/butdidit.pyz"), "./files/butdidit.pyz");
    assert.equal(asset("packets/git-B-retry.zip"), "./packets/git-B-retry.zip");
  } finally {
    delete globalThis.window;
  }
});

test("standalone links preserve bytes, reuse their URLs and handle UTF-8 captions", async () => {
  const records = {
    "files/ButDidIt.vtt": ["text/vtt", Buffer.from("WEBVTT\n\nB’s receipt shows a limit.\n")],
    "files/butdidit.pyz": ["application/octet-stream", Buffer.from([0, 95, 127, 128, 255, 0, 1])],
  };
  globalThis.window = {__BDI_FILES__: Object.fromEntries(Object.entries(records)
    .map(([name, [kind, bytes]]) => [name, [kind, bytes.toString("base64")]]))};
  try {
    for (const [name, [kind, bytes]] of Object.entries(records)) {
      const url = asset(name);
      assert.match(url, /^blob:/);
      assert.equal(url, asset(name));
      const response = await fetch(url);
      assert.equal(response.headers.get("Content-Type"), kind);
      assert.deepEqual(Buffer.from(await response.arrayBuffer()), bytes);
      URL.revokeObjectURL(url);
    }
  } finally {
    delete globalThis.window;
  }
});
