import {tasks} from "./lab.js";

export const runners = [
  ["codex", "Codex"],
  ["claude", "Claude Code"],
  ["agy", "Antigravity (AGY)"],
  ["olympus", "Olympus"],
];

const clients = new Set(runners.map(([id]) => id));

// Only render commands for known choices. No user text or URL fragments enter a shell.
export function recipe(client, task, other) {
  if (!clients.has(client) || !clients.has(other) || client === other || !tasks.has(task)) {
    throw new RangeError("Choose two different adapters and a lab task.");
  }
  const cli = "python3 butdidit.pyz ";
  const directory = id => id + "-" + task;
  const run = id => cli + "agent run " + id + " " + task + " " + directory(id);
  const doctor = id => cli + "agent doctor " + id;
  const verify = id => cli + "lab verify " + directory(id) + " --case " + task;
  return {
    doctor: doctor(client),
    run: run(client),
    verify: verify(client),
    secondDoctor: doctor(other),
    secondRun: run(other),
    secondVerify: verify(other),
    compare: cli + "lab compare " + directory(client) + " " + directory(other) + " --case " + task,
  };
}
