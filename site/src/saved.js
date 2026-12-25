// Both saved studies use these. They live apart from the data so that opening one study,
// or the home page, never downloads the other.
export const names = {agy: "AGY", claude: "Claude Code", codex: "Codex", olympus: "Olympus"};

export function cell(value) {
  if (typeof value === "number") return String(value);
  // A spreadsheet can run text that starts with one of these characters.
  return '"' + (/^[=+\-@\t\r]/.test(value) ? "'" : "") + value.replaceAll('"', '""') + '"';
}
