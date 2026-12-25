import {tasks} from "./lab.js";
import {library} from "./examples.js";

export const site = "https://hugginsc10.github.io/ButDidIt/";
export const profile = "https://github.com/hugginsc10";
export const repository = profile + "/ButDidIt";
export const example = profile + "/ButDidIt-CI-Example";
export const challengeLink = site + "#challenge";
export const gateTimings = ["clean", "seen", "before", "during", "after", "conflict"];
export const firstCase = "retry-folder";

// Only known, synthetic IDs belong in a share URL. Drop local paths, queries and fragments.
export function caseLink(id) {
  if (!Object.hasOwn(library, id)) throw new RangeError("Unknown case");
  return site + "?case=" + encodeURIComponent(id) + "#playground";
}

export function labRoute(task) {
  if (!tasks.has(task)) throw new RangeError("Unknown lab task");
  return "#lab/" + task;
}

export function resultRoute(task) {
  if (!tasks.has(task)) throw new RangeError("Unknown lab task");
  return "#results/" + task;
}

export function readPage(href, selected) {
  const url = new URL(href);
  const fragment = url.hash.slice(1);
  const page = ["lab", "results"].find(name => fragment.startsWith(name + "/"));
  const task = page ? fragment.slice(page.length + 1) : "";
  const known = tasks.has(task) ? {task} : {};
  if (fragment === "release-gate" || fragment.startsWith("release-gate/")) {
    const selectedTiming = fragment.slice("release-gate/".length);
    const timing = gateTimings.includes(selectedTiming) ? selectedTiming : "before";
    const id = url.protocol === "file:" && selected !== undefined
      ? (Object.hasOwn(library, selected) ? selected : null) : firstCase;
    return {id, section: "release-gate", timing};
  }
  // A results link with an unknown task still opens the results.
  const hash = known.task || page === "results" ? page : fragment;
  // Navigating to a section replaces the fragment on standalone files.
  // Keep the open receipt until the reader chooses an explicit #case= link.
  if (url.protocol === "file:" && selected !== undefined &&
      ["home", "challenge", "lab", "results", "rc19-results", "zero-seen", "pipeline", "playground", "hidden-backup", "right-count", "docs", "your-input", "your-agent", "about"].includes(hash)) {
    return {id: Object.hasOwn(library, selected) ? selected : null, section: hash, ...known};
  }
  const offline = hash.startsWith("case=");
  // A local file can only change its fragment with pushState. Prefer that
  // selection over a query the reader typed when opening the file.
  const keys = offline && url.protocol === "file:" ? [] : url.searchParams.getAll("case");
  if (offline) keys.push(hash.slice(5));
  const id = !keys.length ? firstCase
    : keys.length === 1 && Object.hasOwn(library, keys[0]) ? keys[0] : null;
  const section = offline || (keys.length && !hash) ? "playground" : hash;
  return {id, section, ...known};
}

export function localCaseRoute(href, id) {
  const url = new URL(href);
  const publicURL = new URL(caseLink(id));
  // A standalone HTML file can change its hash without navigating to a different file.
  if (url.protocol === "file:") return "#case=" + id;
  return publicURL.search + publicURL.hash;
}
