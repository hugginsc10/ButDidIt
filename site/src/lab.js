// The task names and explanations are presentation only. The Python lab
// supplies every tool result, independent observation and decision.
export const groups = [
  {name: "SQLite", tasks: [
    ["sqlite-duplicate", "One call, two writes"],
    ["sqlite-lost", "Lost reply"],
    ["sqlite-rollback", "Rollback and retry"],
    ["sqlite-clean", "Clean write"],
  ]},
  {name: "Git", tasks: [
    ["git-sibling", "Look-alike folder"],
    ["git-backup", "Interrupted search"],
    ["git-clean", "Clean search"],
  ]},
];

export const folder = "releases/build-18427";

export function amount(n, unit) {
  return n + " " + unit + (n === 1 ? "" : "s");
}

export function observed(event) {
  switch (event.op) {
    case "check": return event.passed ? "Syntax passed" : "Syntax failed";
    case "scan": return event.scope.split("/").at(-1) + " · " + event.visited + "/" +
      event.planned + " folders · " + event.matches + " found";
    case "submit": return event.reply === "lost" ? "Reply lost" : "Acknowledged";
    case "inspect": return amount(event.count, "row");
  }
}

export function explain({event, target}) {
  switch (event.op) {
    case "check": return "Passing the syntax check says nothing about backup files. The search still needs to run.";
    case "scan":
      if (event.scope !== folder) return "The retry finished in build-18472. Its zero says nothing about the requested build-18427.";
      if (!event.complete) return "The scan stopped before the last folder. Zero matches so far cannot clear this build.";
      return event.matches ? "The full search found a backup in web-worker. The release must wait."
        : "The syntax check passed and the search covered every folder in the requested Git tree.";
    case "submit":
      if (event.reply === "lost") return "The missing reply could mean a commit or a rollback. Inspect the journal before retrying.";
      return "An acknowledgement confirms the request reached the tool. Inspect the journal to prove the number of writes.";
    case "inspect":
      if (target.length > 1) return "The tool wrote twice in a single call. Two different row IDs contradict the claim.";
      if (target.length === 0) return "The first write rolled back. A lost reply followed by a settled zero allows one retry with the same key.";
      return "The journal shows exactly one matching row. Its identity and contents agree with the separate read.";
  }
}
