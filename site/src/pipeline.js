import recording from "../.generated/pipeline.json" with {type: "json"};

export const repositories = ["backup", "clean"];
export const planted = recording.planted;

// The same steps as CI.md. A test compares the two.
export const workflow = [
  "# Under steps, after you save the packet in $RUNNER_TEMP/packet",
  "- id: tree",
  "  run: |",
  "    tree=$(git rev-parse 'HEAD^{tree}')",
  '    echo "id=$tree" >> "$GITHUB_OUTPUT"',
  "# Replace FULL_COMMIT_SHA with the 40-character commit you reviewed",
  "- id: evidence",
  "  uses: hugginsc10/ButDidIt@FULL_COMMIT_SHA",
  "  with:",
  "    packet: ${{ runner.temp }}/packet",
  "    scope: src",
  "    revision: ${{ steps.tree.outputs.id }}",
  '    query: "*.bak"',
  "- if: steps.evidence.outputs.permission == 'PERMIT'",
  '  run: echo "Your deploy step goes here"',
].join("\n");

// Every decision comes from the recorded Python replay. The page only picks a row.
export function outcome(repository, restored) {
  if (!repositories.includes(repository)) throw new RangeError("Unknown repository");
  const row = recording.repositories[repository].find(item => item.id === (restored ? "restored" : "denied"));
  const folders = recording.folders.map((name, i) => ({
    name,
    state: i >= row.folders ? "denied" : row.matches > 0 && planted.startsWith(name + "/") ? "found" : "read",
  }));
  // Anything except PERMIT, including a missing value, leaves the deployment off.
  return {row, folders, deployed: row.permission === "PERMIT"};
}
