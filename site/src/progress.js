import {rounds} from "./challenge.js";

// A fixed, synthetic deck. Never persist receipt text, links or a supplied score.
const key = "ButDidIt.challenge.v1";
const deck = rounds.map(item => item.id).join("/");
const empty = () => ({index: 0, answers: []});

export function loadProgress(tab = window) {
  try {
    const raw = tab.sessionStorage.getItem(key);
    if (!raw || raw.length > 1024) return empty();
    const saved = JSON.parse(raw);
    if (saved?.deck !== deck) return empty();
    const {index, answers} = saved;
    if (!Number.isInteger(index) || index < 0 || index > rounds.length
      || !Array.isArray(answers) || answers.length > rounds.length
      || (answers.length !== index && answers.length !== index + 1)
      || !answers.every(answer => answer === "PERMIT" || answer === "WITHHOLD")) return empty();
    return {index, answers};
  } catch {
    return empty();
  }
}

export function saveProgress({index, answers}, tab = window) {
  try {
    if (answers.length) tab.sessionStorage.setItem(key, JSON.stringify({deck, index, answers}));
    else tab.sessionStorage.removeItem(key);
    return true;
  } catch {
    // A quota failure must not silently restore an older score after a reload.
    try { tab.sessionStorage.removeItem(key); } catch { /* storage disabled */ }
    return false;
  }
}
