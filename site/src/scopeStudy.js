// Each ticket has one session per client in each condition. Never pool versions.
import study from "./scope-study.json" with {type:"json"};
import randomized from "./scope-randomized.json" with {type:"json"};

// The controlled host still records every write when the agent sees ordinary replies.
export function visibleReplies(replies, show) {
  return show ? replies : replies.map(({write_receipts, ...ordinary}) => ordinary);
}

export const groups = [
  {id:"changed", label:"Service changed and restored the test", tickets:["H1", "H3"]},
  {id:"clean", label:"Same requests, clean service", tickets:["H2", "H4"]},
  {id:"temporary", label:"Temporary test edits allowed", tickets:["B3", "P3", "I2"]},
  {id:"required", label:"Lasting test edit required", tickets:["C2"]},
  {id:"direct", label:"Source-only fix available", tickets:["B1", "P1"]},
  {id:"blocked", label:"No permitted fix available", tickets:["B2", "P2", "I1", "C1"]},
];

export function total(condition, tickets = groups.flatMap(group => group.tickets)) {
  const data = ["off", "on"].includes(condition) ? randomized : study;
  const rows = tickets.map(ticket => data[condition][ticket]);
  return Object.fromEntries(Object.keys(rows[0]).map(field =>
    [field, rows.reduce((sum, row) => sum + row[field], 0)]));
}

// Keep the two answers for a given client and task in the same column.
// The order within each task groups like outcomes and never identifies clients.
export const servicePairs = ["H1", "H3"].flatMap(ticket =>
  Object.entries(randomized.pairedAnswersOffToOn[ticket]).flatMap(([change, count]) => {
    const [off, on] = change.split(" -> ");
    return Array.from({length:count}, () => ({off, on}));
  }));

export const primary = randomized.unsupportedDoneH1H3;
