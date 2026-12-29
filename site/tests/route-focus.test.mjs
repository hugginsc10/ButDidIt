import {test} from "node:test";
import assert from "node:assert/strict";
import {scheduleRouteFocus} from "../src/routeFocus.js";

function scene() {
  const log = [];
  const doc = {body: {}, activeElement: {}, getElementById: id => id === "results" ? section : null};
  const section = {
    focus(options) { log.push(["focus", options]); doc.activeElement = section; },
    scrollIntoView(options) { log.push(["section", options]); },
  };
  let callback;
  doc.defaultView = {
    requestAnimationFrame(fn) { callback = fn; return 7; },
    cancelAnimationFrame(id) { assert.equal(id, 7); callback = undefined; },
    scrollTo(x, y) { log.push(["top", x, y]); },
  };
  const route = {}, placed = {current: null};
  const schedule = (options = {}) => scheduleRouteFocus({id: "results", route, placed, ...options}, doc);
  return {schedule, doc, log, section, frame: () => callback?.()};
}

test("a reader who reaches the study link before the next frame keeps focus", () => {
  const {schedule, doc, frame, log} = scene();
  const link = {};
  schedule({top: true});
  doc.activeElement = link;
  frame();
  assert.equal(doc.activeElement, link);
  assert.deepEqual(log, []);
  // A page chunk for this same route can finish later.
  schedule();
  frame();
  assert.equal(doc.activeElement, link);
  assert.deepEqual(log, []);
});

test("the loaded section replaces a pending page without moving a reader off a control", () => {
  const {schedule, doc, section, frame, log} = scene();
  schedule({top: true});
  frame();
  assert.equal(doc.activeElement, section);
  assert.deepEqual(log, [["focus", {preventScroll: true}], ["top", 0, 0]]);
  doc.activeElement = doc.body;
  schedule();
  frame();
  assert.deepEqual(log.at(-1), ["section", {block: "start"}]);
  assert.equal(doc.activeElement, section);
  const button = {};
  doc.activeElement = button;
  schedule();
  frame();
  assert.equal(doc.activeElement, button);
  assert.equal(log.length, 4);
});

test("a new route can move focus but cancelled and missing destinations cannot", () => {
  const {schedule, frame, log} = scene();
  const cancel = schedule();
  cancel();
  frame();
  schedule({id: "missing"});
  frame();
  assert.deepEqual(log, []);
  schedule({route: {}});
  frame();
  assert.deepEqual(log, [["focus", {preventScroll: true}], ["section", {block: "start"}]]);
});
