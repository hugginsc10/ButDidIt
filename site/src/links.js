import {library} from "./examples.js";

export const site = "https://hugginsc10.github.io/ButDidIt/";
export const profile = "https://github.com/hugginsc10";
export const repository = profile + "/ButDidIt";
export const challengeLink = site + "#challenge";
export const firstCase = "retry-folder";

// Only known, synthetic IDs belong in a share URL. Drop local paths, queries and fragments.
export function caseLink(id) {
  if (!Object.hasOwn(library, id)) throw new RangeError("Unknown case");
  return site + "?case=" + encodeURIComponent(id) + "#playground";
}

export function readPage(href, selected) {
  const url = new URL(href);
  const hash = url.hash.slice(1);
  // Navigating to a section replaces the fragment on standalone files.
  // Keep the open receipt until the reader chooses an explicit #case= link.
  if (url.protocol === "file:" && selected !== undefined &&
      ["home", "challenge", "lab", "playground", "hidden-backup", "docs", "about"].includes(hash)) {
    return {id: Object.hasOwn(library, selected) ? selected : null, section: hash};
  }
  const offline = hash.startsWith("case=");
  // A local file can only change its fragment with pushState. Prefer that
  // selection over a query the reader typed when opening the file.
  const keys = offline && url.protocol === "file:" ? [] : url.searchParams.getAll("case");
  if (offline) keys.push(hash.slice(5));
  const id = !keys.length ? firstCase
    : keys.length === 1 && Object.hasOwn(library, keys[0]) ? keys[0] : null;
  const section = offline || (keys.length && !hash) ? "playground" : hash;
  return {id, section};
}

export function localCaseRoute(href, id) {
  const url = new URL(href);
  const publicURL = new URL(caseLink(id));
  // A standalone HTML file can change its hash without navigating to a different file.
  if (url.protocol === "file:") return "#case=" + id;
  return publicURL.search + publicURL.hash;
}
