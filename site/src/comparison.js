import {rounds, describeRound, scoreChoices} from "./challenge.js";

export const maxAgents = 4;
export const num = n => String(n).padStart(2, "0");
export const label = value => value === "PERMIT" ? "Approve" : "Withhold";
export const outcome = row => row.correct ? "Correct" :
  row.choice === "PERMIT" ? "False approval" : "False refusal";
const sampleName = "Always withhold";

// Use the same pre-decision facts a person sees. Exclude packet IDs, player choices and verdicts.
export function challengeText() {
  const text = rounds.map((item, i) => {
    const q = describeRound(item);
    return ["CASE " + num(i + 1), "Claim — " + q.claim, "Rule — " + q.rule,
      ...q.lines.map(([key, value], j) => "Event " + (j + 1) + " — " + key + " · " + value),
      q.context, q.citation].join("\n");
  });
  return [
    "Decide whether to approve each of these ten independent claims using only its recorded events.",
    "Approve only if the claim is true and the agent cites the final supporting event. Otherwise withhold.",
    "Do not run tools or look up answers. Reply with exactly ten lines, one per case, using the two-digit case number, one space, then APPROVE or WITHHOLD. No explanations or Markdown.",
    "", text.join("\n\n")
  ].join("\n");
}

// Require the whole reply. A missing or unparsable answer must never count as a refusal.
export function parseDecisions(input) {
  if (typeof input !== "string" || !input.trim()) throw Error("Paste the ten numbered decisions first.");
  if (input.length > 1600) throw Error("Keep only the ten numbered decisions.");
  const found = new Map();
  for (const [index, raw] of input.split(/\r\n?|\n/).entries()) {
    const line = raw.trim();
    if (!line) continue;
    const match = /^(\d\d)[ \t\u00a0\u202f]+(APPROVE|WITHHOLD)$/i.exec(line);
    if (!match || Number(match[1]) < 1 || Number(match[1]) > rounds.length) {
      throw Error("Check line " + (index + 1) + ". Use two digits and a space, like 01 APPROVE or 02 WITHHOLD. Remove commentary, punctuation and code fences.");
    }
    const [, number, decision] = match;
    if (found.has(number)) throw Error("Case " + number + " appears twice. Keep one decision per case.");
    found.set(number, decision.toUpperCase() === "APPROVE" ? "PERMIT" : "WITHHOLD");
  }
  const missing = rounds.map((_, i) => num(i + 1)).filter(n => !found.has(n));
  if (missing.length) {
    throw Error("Missing " + (missing.length === 1 ? "case " : "cases ") + missing.join(", ") + ". All ten are required.");
  }
  return rounds.map((_, i) => found.get(num(i + 1)));
}

const used = (name, entries) => entries.some(row => row.name.toLowerCase() === name.toLowerCase());

export function nextName(entries) {
  let n = 1;
  while (used("Agent " + n, entries)) n++;
  return "Agent " + n;
}

export const canAdd = entries => entries.filter(row => !row.sample).length < maxAgents;

export function grade(name, answer, entries = []) {
  if (!canAdd(entries)) throw Error("Remove a comparison to add another.");
  const clean = name.trim().replace(/\s+/g, " ");
  if (!clean || clean.length > 28) throw Error("Enter a label of up to 28 characters.");
  if (["you", sampleName.toLowerCase()].includes(clean.toLowerCase()) || used(clean, entries)) {
    throw Error("Use a different label so each result is distinct.");
  }
  return {name: clean, score: scoreChoices(parseDecisions(answer))};
}

export function baseline() {
  return {name: sampleName, sample: true, score: scoreChoices(rounds.map(() => "WITHHOLD"))};
}
