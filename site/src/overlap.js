// Saved synthetic deliveries from the packaged Python checker. Never execute a visitor's code.
import runs from "../.generated/overlap.json" with {type: "json"};

export const command = "python3 butdidit.pyz writer demo --overlap";
export const checkCommand = "python3 butdidit.pyz writer check my_writer.py --all";
export const scenarios = {
  same_data: "Same delivery",
  changed_data: "Changed data",
  different_keys: "Different keys",
};
export const stages = ["A checks", "B arrives", "A resumes", "Read back"];

export function observation(scenario, reserve) {
  if (!Object.hasOwn(scenarios, scenario) || typeof reserve !== "boolean") throw new RangeError("Unknown example");
  const run = reserve ? runs.reference : runs.lookup_first;
  const row = run.cases[scenario];
  const split = scenario === "different_keys";
  const conflict = scenario === "changed_data" && reserve;
  const expected = split ? 2 : 1;
  const gap = reserve ? ["B.RESERVE"] : ["B.SELECT", "B.INSERT", "B.COMMIT", "B.RETURN"];
  if (run.sequential !== "PASS" || run.reader !== "PASS" || !row.closed ||
      row.during.join() !== gap.join() || row.rows !== row.ids.length || row.rows !== row.matches.length ||
      row.replies.join() !== (conflict ? "RETURN,CONFLICT" : "RETURN,RETURN") ||
      row.reason !== (row.rows === expected ? "matched" : "duplicate_write") ||
      row.status !== (row.rows === expected ? "PASS" : "FAIL")) {
    throw new Error("Incomplete two-writer recording");
  }
  const inputs = {A: ["parcel-7", "ready"], B: [split ? "parcel-8" : "parcel-7", scenario === "changed_data" ? "changed" : "ready"]};
  const stored = row.ids.map((id, i) => {
    const label = row.matches[i];
    if (!["A", "B", "AB"].includes(label)) throw new Error("Unexpected stored data");
    return [id, ...inputs[label[0]]];
  });
  return {...row, stored, inputs, expected, split, conflict, reserve};
}

export function frames(run) {
  const {reserve, split, conflict, replies, rows} = run;
  const callerB = conflict ? "Reports conflict" : split ? "Saves its key" : "Reuses row 1";
  const read = reserve ? "A reserves the write transaction before it checks the key." : "A checks the key before reserving a write transaction.";
  const pause = " The key is missing. ButDidIt pauses A just before its insert.";
  const resolved = split ? "Two different keys should produce two rows. Both deliveries survived."
    : !reserve ? "Both callers returned normally. The same key appears twice."
    : conflict ? "A’s data stayed intact. B reported the conflict."
    : "Both callers returned normally. The same key appears once.";
  return [
    {a: "Key missing", b: "Waiting to start", note: read + pause},
    {a: "Paused", b: reserve ? "Waiting for lock" : "Saves row 1",
      note: reserve ? "B tries to reserve the write transaction. It has to wait until A finishes."
        : "B finds its key missing, inserts a row and commits while A is paused."},
    {a: reserve ? "Saves row 1" : "Saves row 2", b: reserve ? callerB : "Already done",
      note: !reserve ? (split ? "A inserts its own key. The two deliveries were independent."
        : "A still relies on its earlier lookup. It inserts the same key again.")
        : split ? "A commits. B can now check its own key and save a second delivery."
        : conflict ? "A commits. B finds the same key with different bytes and returns CONFLICT."
        : "A commits. B sees the matching row and leaves it alone."},
    {a: replies[0], b: replies[1], note: "A fresh connection sees " + rows + (rows === 1 ? " row. " : " rows. ") + resolved},
  ];
}
