# Prototype Instructions

Run the local server yourself and open the preview in the browser available to this environment. Do not give the user server-start instructions when you can run it.

Before making substantial visual changes, use the Product Design plugin's `get-context` skill when the visual source is unclear or no longer matches the current goal. When the user gives durable prototype-specific design feedback, preferences, or decisions, record them in `AGENTS.md`.

When implementing from a selected generated mock, treat that image as the source of truth for layout, component anatomy, density, spacing, color, typography, visible content, and hierarchy.

Build app UI in `src/`. Keep `.openai/hosting.json`, `worker/index.js`, `scripts/prepare-sites-build.mjs`, and `tests/sites-worker.test.mjs` intact so the same local prototype can be handed to Sites. Before a Sites handoff, run `npm run build` and `npm run test:sites`; the build must leave `dist/client/index.html`, `dist/server/index.js`, and `dist/.openai/hosting.json`.

The chosen ButDidIt? hybrid combines the dark waveform concept with the skeptical raccoon mask. When the local design references are available, use reference/desktop.png and reference/mobile.png for this responsive website. The checkout includes the current artwork in src/assets/. Preserve “Are we running on evidence or vibes?” and keep the denied search distinct from the successful retry after a temporary error. The website replays synthetic examples and, at `#results`, shows saved results from live runs.

Lead with purpose. A developer who has never seen the site should learn what the tool does from the first screen, on desktop and mobile. Say what it checks in plain words, show one short example, then offer one demo and one link to real results. The evidence or vibes line is secondary. Explain a term before using it, never imply general verification or background monitoring, and keep live results separate from scripted examples.

In the first screen, call ButDidIt a Python CLI and library. Show its result as a finding such as “Unknown” and never as an action, because it does not block approvals. Say that the developer's own tools record the calls. Keep the page metadata in step with the hero, and describe `pilot run` and `pilot report` as two steps.
