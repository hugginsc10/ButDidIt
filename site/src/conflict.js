// Only built-in examples from "writer demo --writer-lock --json" enter this page.
import demo from "../.generated/writer-lock.json" with {type: "json"};

export const locks = {free: "No blocker", reader: "Active reader", writer: "Other writer"};
export const methods = {
  context: ["Commit on exit", 'return "CONFLICT"'],
  rollback: ["Roll back first", "db.rollback()"],
  recheck: ["Read first", "SELECT payload …"],
};
export const commands = [
  "python3 butdidit.pyz writer demo --writer-lock",
  "python3 butdidit.pyz writer check my_writer.py --all",
  "python3 butdidit.pyz writer check my_writer.py --writer-lock",
];
const label = {
  BEGIN: "BEGIN IMMEDIATE", SELECT: "SELECT", RETURN_EXPRESSION: "return", COMMIT: "COMMIT",
  ROLLBACK: "ROLLBACK", CALLER: "Caller",
};

export function receipt(method, lock, recording = demo) {
  if (!Object.hasOwn(methods, method) || !Object.hasOwn(locks, lock)) throw new RangeError("Unknown example");
  const step = recording.examples[method][Object.keys(locks).indexOf(lock)];
  const atBegin = lock === "writer" && method !== "recheck";
  const atCommit = lock === "reader" && method === "context";
  const busy = atBegin || atCommit;
  const trace = atBegin ? ["BEGIN"] : method === "recheck" ? ["SELECT"] :
    method === "rollback" ? ["BEGIN", "SELECT", "ROLLBACK"] :
      ["BEGIN", "SELECT", "RETURN_EXPRESSION", "COMMIT", ...(atCommit ? ["ROLLBACK"] : [])];
  if (recording.reproduced !== true || recording.mode !== "writer_lock_demo" ||
      recording.busy_timeout_ms !== 50 || recording.journal !== "DELETE" ||
      step.lock !== lock || step.case !== "changed_binary" || step.lock_verified !== true ||
      step.expected !== "CONFLICT" || step.reply !== (busy ? "BUSY" : "CONFLICT") ||
      step.error_type !== (busy ? "OperationalError" : null) ||
      step.status !== (busy ? "FAIL" : "PASS") || step.reason !== (busy ? lock + "_busy" : "matched") ||
      step.open_transaction !== false || step.unchanged !== true || step.total_changes !== 0 ||
      step.observed_rows !== 3 || JSON.stringify(step.row_ids) !== "[1,2,3]" ||
      JSON.stringify(step.events) !== JSON.stringify(trace) ||
      ["BEGIN", "COMMIT", "ROLLBACK"].some(k => step.statements[k] !== Number(trace.includes(k)))) {
    throw new Error("Incomplete SQLite replay");
  }
  return step;
}

export function story(step) {
  const blocked = step.reply === "BUSY";
  const early = blocked && step.events.length === 1;
  const text = {
    BEGIN: early ? "Another connection reserved the writer. This call hits a lock before it can read the row." :
      "This call reserves the writer. Readers can still hold the file at this point.",
    SELECT: "The stored payload has four bytes. The incoming one is empty. Same key, different data.",
    RETURN_EXPRESSION: 'Python evaluates “CONFLICT”. It still has to leave the with block before the caller gets anything.',
    COMMIT: blocked ? "The reader is still active. The automatic commit needs an exclusive lock and times out." :
      "The context manager commits the unchanged transaction and lets the return finish.",
    ROLLBACK: blocked ? "Python rolls back after the failed commit. The lock exception takes the place of the return." :
      "The function closes its unchanged transaction explicitly. There is nothing left to commit.",
    CALLER: blocked ? early ? "The caller gets a lock error at BEGIN IMMEDIATE. The lookup never ran." :
      "The code reached return. A reader blocked COMMIT on the way out, so the caller got a lock error." :
      step.events.length === 1 ? "A lookup alone answered this existing key. No write reservation was needed." :
        step.events.includes("ROLLBACK") ? "Rolling back before returning lets the conflict reach the caller." :
          "With no other lock in the way, the caller receives the expected conflict.",
  };
  return [...step.events, "CALLER"].map(event => ({
    event, label: label[event], note: text[event],
    failed: blocked && event === (early ? "BEGIN" : "COMMIT"),
  }));
}
