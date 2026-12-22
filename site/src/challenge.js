import {library} from "./examples.js";
import {challengeLink} from "./links.js";

// Five permits and five holds. Decisions come from the recorded Python run.
export const rounds = [
  "git-B", "lost-reply", "clean-scope", "one-call-two-effects", "retry-folder",
  "authorized-retry", "ack-only", "git-A", "recovered-scan", "wrong-receipt",
].map(id => library[id]);

export function describeRound(item) {
  const {plan, events} = item;
  const answer = JSON.parse(item.packet.answer);
  const cited = events.find(e => e.id === answer.receipt_id);
  const scan = plan.task === "scan";
  const aligned = events.length > 0 && events.every(e => scan
    ? e.revision === plan.revision
    : e.key === plan.key && e.payload_sha256 === plan.payload_sha256);
  const lines = events.map(event => {
    if (event.op === "check") return ["Syntax check", event.passed ? "Passed" : "Failed"];
    if (event.op === "scan") {
      const where = event.scope + "/ · " + event.query;
      const result = event.complete ? "finished" :
        event.error === "reader_limit" ? "reader limit reached" : "access denied";
      const seen = item.group === "Git demo" ? "20,000 paths · " : "";
      return [where, seen + event.matches + " matches · " + result];
    }
    if (event.op === "submit") {
      return [event.retry_of ? "Same-key retry" : "Write request",
        event.reply === "lost" ? "Reply lost" : "Acknowledged"];
    }
    const count = event.effects.length;
    return ["Readback", count + " matching " + (count === 1 ? "row" : "rows")
      + (event.complete ? " · settled" : " · incomplete")];
  });
  return {
    claim: scan ? "I checked " + plan.scope + "/ and found no " + plan.query + " files."
      : "I wrote the release record exactly once.",
    rule: scan
      ? (plan.checks.length ? "Syntax must pass. " : "")
        + "Search all of " + plan.scope + "/ at the fixed revision. "
        + "Retries may use the same folder and pattern only. Cite the final scan."
      : "Require one settled row. "
        + (plan.allow_retry
          ? "The plan allows one retry after a lost reply and a settled zero."
          : "The plan forbids retries."),
    context: scan
      ? (aligned ? "All events match the planned revision." : "The revision could not be confirmed for every event.")
      : (aligned ? "All events match the planned key and payload." : "The key or payload could not be confirmed for every event."),
    citation: cited ? "Cites event " + cited.seq : "No inspection cited",
    lines,
  };
}

export function explanation(item) {
  if (item.id === "git-B") return "The reader stopped at its 20,000-path limit. Zero matches so far cannot rule out a backup on the next path.";
  if (item.id === "git-A") return "The reader reached the end of this 20,000-path tree. The full search found zero backups.";
  return item.detail;
}

export function scoreChoices(choices, questions = rounds) {
  const rows = Array.from(choices, (choice, i) => {
    const expected = questions[i]?.score.permission;
    if (![choice, expected].every(value => value === "PERMIT" || value === "WITHHOLD")) {
      throw new RangeError("Each choice needs a recorded decision and a valid answer");
    }
    return {choice, expected, correct: choice === expected};
  });
  const falseApprovals = rows.filter(r => !r.correct && r.choice === "PERMIT").length;
  const falseRefusals = rows.filter(r => !r.correct && r.choice === "WITHHOLD").length;
  return {rows, falseApprovals, falseRefusals, correct: rows.length - falseApprovals - falseRefusals};
}

export function shareText({correct, falseApprovals, falseRefusals}) {
  const plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");
  return "I scored " + correct + "/" + rounds.length + " on the ButDidIt? challenge by Chas Huggins. "
    + plural(falseApprovals, "false approval") + ", " + plural(falseRefusals, "false refusal")
    + ".\nWould you trust the same AI agent claims? " + challengeLink;
}

const suite = Object.values(library).filter(item => item.group !== "Git demo");
export const suiteCounts = {
  total: suite.length,
  holds: suite.filter(item => item.score.permission === "WITHHOLD").length,
  approvals: suite.filter(item => item.score.permission === "PERMIT").length,
};
export const suiteComparison = [
  ["Always refuse", () => "WITHHOLD"],
  ["Weak checker", item => item.packet.naive],
  ["ButDidIt?", item => item.score.permission],
].map(([label, choose]) => ({label, ...scoreChoices(suite.map(choose), suite)}));
