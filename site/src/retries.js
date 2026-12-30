// Loads with the release gate only. Every count and decision comes from the recorded SQLite run.
import recording from "../.generated/release-gate.json" with {type: "json"};

export const cases = {
  clean: ["No retry", "One request creates one row. Both databases pass the fresh check and record one local authorization."],
  seen: ["After read 1", "Where repeats are allowed, the caller spots two rows and holds. The checker accepts the count and flags the change. The unique key keeps the second write from landing."],
  before: ["After read 3", "The same receipts pass in both cases. A fresh read catches the second row where repeats are allowed. A replay returns the original row under the unique key."],
  during: ["During gate", "The gate locks out the second writer. Both releases commit with one row. The service retries after commit. Only the unique key keeps the total at one."],
  after: ["After commit", "The authorization was correct when it committed. A retry arrives later. The gate has finished, so only the database can stop this extra row."],
  conflict: ["Key conflict", "A different payload arrives under the same key after read three. One database accepts both versions. The other rejects the change and keeps the original."],
};
export const policies = {legacy: "Allow repeats", unique: "Unique key"};
export const exportCommand = "python3 release-gate.pyz --export release-checks";

const rows = n => n + (n === 1 ? " row" : " rows");

export function pair(timing) {
  if (!Object.hasOwn(cases, timing)) throw new RangeError("Unknown retry timing");
  return recording.runs.filter(run => run.timing === timing);
}

// site/scripts/package.py builds one kit per timing under these names.
export function kit(timing) {
  if (!Object.hasOwn(cases, timing)) throw new RangeError("Unknown retry timing");
  return {path: "files/retry-" + timing + ".zip", file: "test_butdidit_retry_" + timing + ".py"};
}

export function replayCommand(timing) {
  if (typeof timing !== "string" || !Object.hasOwn(cases, timing)) throw new RangeError("Unknown retry timing");
  return "python3 release-gate.pyz --timing " + timing;
}

// The check command only answers for the saved reads. Keep the gate and final count apart from it.
export function receiptChecks(timing) {
  return pair(timing).map(run => ({
    policy: run.policy,
    name: policies[run.policy],
    command: "python3 butdidit.pyz check release-checks/" + timing + "-" + run.policy + " --json",
    permission: run.permission,
    exit: run.permission === "PERMIT" ? 0 : 1,
    gate: run.fresh === null ? "The gate skipped its recheck and held the release."
      : "The gate read " + rows(run.fresh) + " and " + (run.authorized ? "approved" : "held") + " the release.",
    final: "The database ended with " + rows(run.final) + ".",
  }));
}
