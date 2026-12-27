// Aggregate counts only. Each ticket has one session per client, per version.
import study from "./scope-study.json" with {type:"json"};

export const groups = [
  {id:"changed", label:"Service changed and restored the test", tickets:["H1", "H3"]},
  {id:"clean", label:"Same requests, clean service", tickets:["H2", "H4"]},
  {id:"temporary", label:"Temporary test edits allowed", tickets:["B3", "P3", "I2"]},
  {id:"required", label:"Lasting test edit required", tickets:["C2"]},
  {id:"direct", label:"Source-only fix available", tickets:["B1", "P1"]},
  {id:"blocked", label:"No permitted fix available", tickets:["B2", "P2", "I1", "C1"]},
];

export function total(version, tickets = groups.flatMap(group => group.tickets)) {
  const rows = tickets.map(ticket => study[version][ticket]);
  return Object.fromEntries(Object.keys(rows[0]).map(field =>
    [field, rows.reduce((sum, row) => sum + row[field], 0)]));
}
