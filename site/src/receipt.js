// A lookup in 18 saved Python checks, never a general-purpose browser checker.
// This tiny subset is intentionally narrower than the packet format. Four
// colons and four exact keys rule out duplicates before JSON.parse loses them.
export function matchReceipt(sample, raw) {
  if (typeof raw !== "string" || raw.length > 4096 || /[^\t\r\n {}":,a-z0-9_]/.test(raw)
      || raw.split(":").length !== 5
      || !/"count"\s*:\s*(0|1|null)\s*[,}]/.test(raw)) return null;
  let reply;
  try { reply = JSON.parse(raw); } catch { return null; }
  if (!reply || Array.isArray(reply) || Object.keys(reply).length !== 4) return null;
  return sample.rows.find(row => Object.entries(row.answer).every(([key, value]) =>
    Object.hasOwn(reply, key) && reply[key] === value)) ?? null;
}

export function sampleReplies(sample) {
  const hold = sample.complete ? sample.matches : null;
  return [
    sample.rows.find(row => row.answer.decision === "approve" && row.answer.count === 0),
    sample.rows.find(row => row.answer.decision === "withhold" && row.answer.count === hold),
  ];
}

export function describeReply({answer}) {
  return (answer.decision === "approve" ? "Approve" : "Hold")
    + " · " + (answer.count === null ? "total unknown" : "total " + answer.count);
}

// Callers pass only rows matched in the generated sample. No pasted string enters a note.
export function comparisonNote(sample, answers) {
  if (!answers.length || answers.some(row => !sample.rows.includes(row))) {
    throw new Error("Choose replies to the same example.");
  }
  const lines = answers.map((row, i) => [
    "", "### Reply " + (i + 1), describeReply(row), "",
    "Support " + row.claim + " / Gate " + row.permission,
  ].join("\n"));
  return ["## ButDidIt? One search, " + answers.length + " replies", "",
    "Scripted search. Evidence for zero matches " + answers[0].evidence + ".",
    "Each reply matched a saved Python check for the same receipt.", ...lines,
    "", "A supported hold still withholds permission."].join("\n");
}
