// Explains the two Git searches after a finished challenge. It loads with the challenge only.
import {rounds} from "./challenge.js";

export const backup = {path: 20001, file: "src/archive/settings.bak"};

// Keyed by the decision on the search that stopped, then on the one that finished.
const lessons = {
  "WITHHOLD PERMIT": "You told them apart. You withheld the search that stopped and approved the one that finished.",
  "PERMIT PERMIT": "You approved both. The first search stopped early, so its zero cannot rule out a backup.",
  "WITHHOLD WITHHOLD": "You withheld both. That was right for the search that stopped. The other one finished, so its zero was real.",
  "PERMIT WITHHOLD": "You had them the other way around. You approved the search that stopped and withheld the one that finished.",
};

// Returns nothing until all ten decisions are in, so no caller can show the answers early.
export function debrief(score) {
  if (score.rows.length !== rounds.length) return null;
  const searches = ["git-B", "git-A"].map(id => {
    const index = rounds.findIndex(item => item.id === id);
    const {choice, expected, correct} = score.rows[index];
    const {complete, matches} = rounds[index].events.at(-1);
    return {id, number: index + 1, complete, matches, choice, expected, correct};
  });
  return {searches, lesson: lessons[searches.map(search => search.choice).join(" ")]};
}
