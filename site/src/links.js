import {tasks} from "./lab.js";
import {library, releaseTag} from "./examples.js";

export const site = "https://hugginsc10.github.io/ButDidIt/";
export const profile = "https://github.com/hugginsc10";
export const repository = profile + "/ButDidIt";
export const releaseSource = repository + "/blob/" + releaseTag + "/";
export const example = profile + "/ButDidIt-CI-Example";
export const challengeLink = site + "#challenge";
export const gateTimings = ["clean", "seen", "before", "during", "after", "conflict"];
export const firstCase = "retry-folder";
const scopeSections = ["scope/writes", "scope/receipts", "scope/study", "scope/stop", "scope/stop-study", "scope/buried", "scope/block", "scope/block-study",
  "scope/prevent", "scope/prevent-study", "scope/closure", "scope/disclosure", "scope/disclosure-study", "scope/tool-names",
  "scope/procedure", "scope/handoff"];
export const subpages = ["zero-seen", "rc19-results", "challenge", "pipeline", "release-gate", "contention", "overlap", "conflict", "lab", "results", "one-receipt", "scope"];

// Detail IDs are derived from the same allowlist as navigation and standalone routing.
export function detailTarget(route) {
  if (route.section === "results" && route.task) return "result-run";
  if (route.section !== "scope") return null;
  const name = scopeSections.find(key => route[key.slice(6)] === true);
  return name ? name.replace("/", "-") : null;
}

// Detect clean subpath URLs such as /ButDidIt/challenge/ on http(s) hosts.
export function pathSection(href) {
  if (!href) return "";
  const url = typeof href === "string" ? new URL(href) : href;
  if (url.protocol === "file:") return "";
  const trimmed = url.pathname.replace(/\/index\.html$/, "").replace(/\/+$/, "");
  const last = trimmed.slice(trimmed.lastIndexOf("/") + 1);
  return subpages.includes(last) ? last : "";
}

export function siteRootPrefix(href) {
  if (!href) return "./";
  const url = typeof href === "string" ? new URL(href) : href;
  if (!pathSection(url)) return "./";
  return /\/(?:index\.html)?$/.test(url.pathname) ? "../" : "./";
}

export function pageHref(target, currentHref) {
  if (!currentHref) return "#" + target;
  const url = typeof currentHref === "string" ? new URL(currentHref) : currentHref;
  if (url.protocol === "file:") return "#" + target;
  const base = siteRootPrefix(url);
  if (scopeSections.includes(target)) return base + "scope/#" + target;
  if (target === "home") return base;
  if (subpages.includes(target)) return base + target + "/";
  return pathSection(url) ? base + "#" + target : "#" + target;
}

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
  const pathPage = pathSection(url);
  const page = ["lab", "results"].find(name => fragment.startsWith(name + "/"));
  const task = page ? fragment.slice(page.length + 1) : "";
  const known = tasks.has(task) ? {task} : {};
  if (scopeSections.includes(fragment)) {
    const id = url.protocol === "file:" && selected !== undefined
      ? (Object.hasOwn(library, selected) ? selected : null) : firstCase;
    return {id, section:"scope", [fragment.slice(6)]:true};
  }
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
      [...subpages, "home", "playground", "hidden-backup", "right-count", "docs", "your-input", "your-chat", "your-agent", "about"].includes(hash)) {
    return {id: Object.hasOwn(library, selected) ? selected : null, section: hash, ...known};
  }
  const offline = hash.startsWith("case=");
  // A local file can only change its fragment with pushState. Prefer that
  // selection over a query the reader typed when opening the file.
  const keys = offline && url.protocol === "file:" ? [] : url.searchParams.getAll("case");
  if (offline) keys.push(hash.slice(5));
  const id = !keys.length ? firstCase
    : keys.length === 1 && Object.hasOwn(library, keys[0]) ? keys[0] : null;
  if (!hash && !keys.length && pathPage) {
    return pathPage === "release-gate"
      ? {id, section: "release-gate", timing: "before"}
      : {id, section: pathPage};
  }
  const section = offline || (keys.length && !hash) ? "playground" : hash;
  return {id, section, ...known};
}

// One fragment navigation can fire popstate and then hashchange. Reuse the
// first route so the second event cannot restart focus after a reader has moved.
export function restorePage(href, current, saved) {
  const next = readPage(href, saved === undefined ? current.id : saved);
  const keys = Object.keys(next);
  if (keys.length === Object.keys(current).length &&
      keys.every(key => Object.hasOwn(current, key) && next[key] === current[key])) return current;
  return next;
}

export function localCaseRoute(href, id) {
  const url = new URL(href);
  const publicURL = new URL(caseLink(id));
  // A standalone HTML file can change its hash without navigating to a different file.
  if (url.protocol === "file:") return "#case=" + id;
  const base = pathSection(url) ? siteRootPrefix(url) : "";
  return base + publicURL.search + publicURL.hash;
}
