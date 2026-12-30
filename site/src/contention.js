// Load the same CLI observations used in the portable writer kit during packaging.
import run from "../.generated/contention.json" with {type: "json"};

export const endings = {
  commit: ["Commit", "The writer explicitly asks SQLite to commit."],
  context: ["with db:", "Python tries to commit when the connection block returns normally."],
  rollback: ["Roll back", "The writer rolls back the unchanged transaction before returning."],
};

export function observation(ending, reader) {
  if (!Object.hasOwn(endings, ending) || typeof reader !== "boolean") {
    throw new RangeError("Choose a recorded transaction ending and reader state.");
  }
  const writer = run.examples[ending];
  const [conflict, insert, retry] = writer.contention.steps;
  const result = reader ? conflict : writer.baseline;
  if (run.mode !== "contention_demo" || run.reproduced !== true ||
      writer.sequential !== "PASS" || result.reader_held !== reader ||
      result.case !== (reader ? "conflict" : "baseline") ||
      result.expected !== "CONFLICT" || !["BUSY", "CONFLICT"].includes(result.reply) ||
      !result.originals_intact || !result.changes_match || !result.schema_intact ||
      result.open_transaction !== false || result.total_changes !== 0 ||
      insert.case !== "insert" || retry.case !== "retry" ||
      insert.status !== "PASS" || retry.status !== "PASS") {
    throw new Error("Incomplete SQLite demonstration");
  }
  return {result, insert, retry, sequential: writer.sequential, timeout: writer.contention.busy_timeout_ms};
}

export const command = "python3 butdidit.pyz writer demo --contention";
