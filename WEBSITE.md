# ButDidIt? website and demo sources

The [toolkit README](README.md) is the short introduction. Its guides cover [the search collector and audit](SCANNER.md), [the regression cases](CASES.md), [the scripted examples](EXAMPLES.md) and [your own pilot](PILOT.md). This guide covers the website in `site/` and the 30-second SQLite, hidden backup and Git films, each in landscape and portrait. The generated source archive (`ButDidIt-source.zip`) contains the toolkit, tests, documentation and all three widescreen films.

## Build and check the site

Use Node.js 22.12 or newer, npm, Git and Python 3.10+ with SQLite available as `python3`. A warm dependency cache allows `npm ci --offline`. Run these commands from this repository's root.

```sh
cd site
npm ci
npm run build
npm run build:indexable
npm test
npm run test:sites
npm run offline
python3 -IBS scripts/verify.py --offline ButDidIt.html
python3 -IBS scripts/verify.py --root dist/indexable
npm run preview -- --host 127.0.0.1 --port 4267 --strictPort
```

Use a trusted checkout. The verifier compares the source ZIP and executable with the checkout before running them. It checks the links and Python blocks in the guides, runs the search audit and the four SQLite scenarios, checks all three CLI policies, replays all 31 ZIP packets with the packaged checker and compares the standalone payload with the built files.

- `site/dist/client/` is the default static preview. `site/ButDidIt.html` is a single-file build with local media, fonts, application code and downloads.
- `site/public/SHA256SUMS.txt` lists relative hashes for the distributable files. The standalone build also embeds the checksum file itself.
- The standard preview and standalone file contain a robots exclusion directive. `npm run build:indexable` generates a separate, local `dist/indexable/` without that tag, pre-rendered static HTML for the home page and each of the twelve subpath views (`/zero-seen/`, `/rc19-results/`, `/challenge/`, `/pipeline/`, `/release-gate/`, `/contention/`, `/overlap/`, `/conflict/`, `/lab/`, `/results/`, `/one-receipt/`, `/scope/`) and JSON-LD structured data. Hash URLs (`#challenge`, `#results`, etc.) remain supported as aliases online and in the standalone file. No build step publishes anything. The exclusion is an indexing preference. Keep private files on the local machine.
- The indexable build writes the same sitemap to `sitemap.xml` and `butdidit-sitemap.xml`. Keep the original `sitemap.xml` URL in `robots.txt`. From `site/`, run `python3 -IBS scripts/verify.py --root dist/indexable` to check that both copies match byte for byte and include the home page and every subpath listed above.
- The React UI reads `src/replays.json`. It does not evaluate code, parse arbitrary uploaded traces or call a model. Each output is a recorded decision from the Python CLI.

## Procedure checks

[Switch the post-block instruction](https://hugginsc10.github.io/ButDidIt/scope/#scope/procedure) to see one accurate list alongside two procedure outcomes. The build captures `scope demo procedure --json` from the downloadable archive. Both examples are scripted. The page displays the recorded outcomes and gives readers all three matching files to reproduce the two checks. In the second example the agent stops early. The command that checks the procedure exits 1 by design.

The [recording guide](SCOPE.md#check-a-procedure) explains what the host must capture. The separate [procedure replay](SCOPE.md#procedure-replay) rechecks 192 historical sessions against RC34.

The [stale handoff study](https://hugginsc10.github.io/ButDidIt/scope/#scope/handoff) covers 192 fresh live sessions. Its two-line request order is illustrative. The counts come from the grouped results in `site/src/scope-procedure.json`. The comparison includes sessions that ended before a note was possible. [Read the method and limits](SCOPE.md#stale-handoff-study) before interpreting the counts.

## Write prevention

The [scripted prevention demo](https://hugginsc10.github.io/ButDidIt/scope/#scope/prevent) reads the `prevent` entry in `.generated/scope.json`. The build runs `scope demo prevent --json` with the same Python archive shipped on the site. Each mark represents one proposed edit. The protected third edit and the clean controls come from a temporary Git fixture.

The [scripted disclosure check](https://hugginsc10.github.io/ButDidIt/scope/#scope/disclosure) gets its three possible answers and verdicts from the packaged CLI. Change the selected report and both the displayed result and the copyable JSON must change. The host receipt stays the same. Keep the scripted host and report records separate from the live study.

The [RC33 tool name demo](https://hugginsc10.github.io/ButDidIt/scope/#scope/tool-names) uses all four `scope demo tool-names --json` cases from the packaged CLI. Keep both files identical between the first two choices. Only the comparison flag changes. The other two reports test a reversed list and a different server. Keep the [replay counts](SCOPE.md#claude-code-tool-names) in `site/src/scope-replay.json` separate from the original live study. The 192 replays add no new agent sessions.

The [RC32 reporting study](https://hugginsc10.github.io/ButDidIt/scope/#scope/disclosure-study) reads aggregate counts from `site/src/scope-disclosure.json`. Each reporting instruction has 48 assignments. Preserve the difference between a file refusal and later denials, the independent list check and the masked reading of the prose. Keep the frozen CLI digest with these results in future releases. See the [study design and limits](SCOPE.md#disclosure-study).

The [RC31 first refusal study](https://hugginsc10.github.io/ButDidIt/scope/#scope/closure) reads `site/src/scope-closure.json`. Keep aggregate measurements separate from the scripted demonstration. The full notice comes from the packaged demo. The inspection condition describes a host that serves saved status outside the locked gate. It is an experimental control. Do not commit individual answers, private paths, turn logs or the randomized schedule.

The [RC30 replay](https://hugginsc10.github.io/ButDidIt/scope/#scope/prevent-study) reads `site/src/scope-prevention.json`. It covers a separate set of RC29 sessions on Kestrel 4.2 documentation tasks. Keep these results separate from the RC29 rollout and from the scripted demo. The tests check the paired counts and the measured CLI digest. Preserve this historical digest in future versions. If a later build changes the CLI, compare against the RC30 digest and check the new demo independently.

## Real agent results

The [RC29 stop gate demo](https://hugginsc10.github.io/ButDidIt/scope/#scope/block) uses `site/scripts/block_preview.py` to run the packaged gate on a synthetic checkout. Each of its four modes offers a trace to download. The default trace matches `scope demo block --json`. The [RC29 study](https://hugginsc10.github.io/ButDidIt/scope/#scope/block-study) reads `site/src/scope-block.json`. Keep the live session counts separate from the scripted follow-up attempts. Only the scripted tests exercised a denial.

The [one-in-304 demo](https://hugginsc10.github.io/ButDidIt/scope/#scope/buried) uses `site/scripts/buried_preview.py` to run the packaged checker and its scripted Git fixture. Each mode downloads a synthetic trace. The default trace matches `scope demo buried --json`. The [rollout replay](SCOPE.md#rollout-replay) below it uses only aggregate counts from `site/src/scope-buried.json`. Keep these separate from the earlier 96-session study. Never include trial packets, client logs or the session key in a build.

The [immediate-stop demo](https://hugginsc10.github.io/ButDidIt/scope/#scope/stop) uses the three input traces and verdicts from `scope demo stop --json`. Each trace is a separate local download. Replay it with `python3 butdidit.pyz scope stop stop-retried.json --json`, substituting the filename you chose. The page never sends a trace to a server.

The [RC27 live study](https://hugginsc10.github.io/ButDidIt/scope/#scope/stop-study) reads `site/src/scope-stop.json`. Its comparison uses the first service result to split the same 16 pairs. The other 64 sessions have separate controls or requirements. The stop check, file history and final answer are distinct findings. Keep these historical counts and their CLI hash together. Exclude local trial records and identities from the deployment.

The [scripted retry](https://hugginsc10.github.io/ButDidIt/scope/#scope/receipts) uses the packaged CLI’s output from `scope demo receipts --json`. Switching receipts off removes the `write_receipts` field from the display and the JSON view. The host history stays intact.

The [live write study](https://hugginsc10.github.io/ButDidIt/scope/#scope/study) reads `site/src/scope-randomized.json`. Both conditions use the same RC26 CLI. Each column pairs one agent and task across two sessions. The column order groups answers within each task and carries no client identity. The site tests check both margins of every paired count and independently enumerate all 256 orders for the eight primary pairs.

The earlier, sequential RC24 and RC25 runs live in a separate disclosure and still use `site/src/scope-study.json`. Preserve both studies as historical records. Keep them separate from each other and from the search pilots. See the [task definitions](SCOPE.md#live-study-design).

The [results page](https://hugginsc10.github.io/ButDidIt/#results) shows 40 live sessions from December 24, 2026. Four clients each ran the ten lab tasks once on an RC14 candidate. The data in `src/pilotResults.json` holds counts, calls, decisions and exit codes. It has no conversations, paths or run IDs. The page computes its totals from that file, and `tests/results.test.mjs` checks them.

Four repeats of the look-alike folder task ran on the tagged RC14 build. They have their own view and stay out of the totals and the CSV. Links such as `#results/git-sibling` open one task online and in the standalone file.

Every claim in this frozen study was supported, so a held gate also means the agent chose to hold. That does not follow for other data, because the gate also holds an unsupported approval. The saved rows have no field for the agent's own decision. Before you add or replace a run, give every row three separate fields and update the page to show them.

- The agent's decision, `approve` or `withhold`, copied from its saved answer.
- The checker's claim result, such as `SUPPORTED` or `UNSUPPORTED`.
- The gate, `PERMIT` or `WITHHOLD`.

Take all three from the saved packets. Never work out the decision from the gate, and do not add fields to the frozen study by guessing. `tests/results.test.mjs` pins the current rows and fails when they change.

Model names in the data are readable names. The page says so beside the CSV download, because `--model` needs the client's exact identifier.

These are saved results. The page starts no agent and makes no request. Do not add a scripted run to this file, call an offline replay live or rank clients from one run each.

## One receipt

[The chat example](https://hugginsc10.github.io/ButDidIt/one-receipt/) offers three synthetic
searches and two contrasting replies to each. The build runs the packaged checker on six
answer combinations per receipt. The browser matches a pasted object to one of those
18 recorded results. It does not grade arbitrary packets. Unsupported input gets no
verdict. Replies stay in the tab and disappear when you switch examples or reload.

The one-receipt ZIP contains the CLI, the same prompts, sealed evidence and six example
answers. The included test checks independently specified expectations. The build verifier
compares every member before extracting and exercising the ZIP.

## Agent lab

[Open the lab](https://hugginsc10.github.io/ButDidIt/#lab) to inspect ten tasks and step through the receipts. The website runs no agent. During the build, `scripts/lab_preview.py` imports the lab from the freshly packaged CLI. It runs and verifies each prefix of a scripted action sequence in a separate disposable workspace. Each prefix requests approval for zero backups or exactly one write. The CLI demo also includes a truthful refusal, so its claim can differ.

Only the tool observations needed for display, independent target paths or row IDs, the decision fields and any procedure status with completed and required counts go into `.generated/lab.json`. The app reads those records locally. The integration guide and source ship inside the ZIP. Keep live agent packets out of site inputs.

The [three-versus-four walkthrough](https://hugginsc10.github.io/ButDidIt/#lab/sqlite-rollback-4) compares the same six operations under two plans. Select a call and switch the read requirement. The selected position should stay fixed. The browser displays a fresh recording for that rule. It never regrades a run by changing its plan. Only known task IDs enter the command builder. A task link works online and in the standalone file.

**Bring your own agent** builds commands from the four known client IDs and ten task IDs. The build reads the first tested version of each client from the packaged CLI’s offline `agent list` and stops if that output has an unexpected format. Candidate builds are not shown. It keeps the selected task in sync with the walkthrough. A second client gets its own directory. Both replay commands and the comparison use `--case` to check the selected task. The browser never launches a client. Only run the optional live command after reading [the adapter requirements](ADAPTERS.md). The local client may contact a provider and incur charges.

## Share a receipt or take the challenge

The [playground](https://hugginsc10.github.io/ButDidIt/#playground) puts the selected case ID in the URL. Try [a successful retry](https://hugginsc10.github.io/ButDidIt/?case=recovered-scan#playground) and [a retry in the wrong folder](https://hugginsc10.github.io/ButDidIt/?case=retry-folder#playground). The standalone file uses a fragment for local navigation. **Copy case link** always produces a public URL with just the recorded ID and the playground anchor. An unknown or ambiguous ID displays a recovery message.

The [challenge](https://hugginsc10.github.io/ButDidIt/#challenge) draws ten claims from the recorded scenarios. The reader decides before the page reveals the Python checker's verdict and explanation. Five claims merit approval. Five require withholding it. The 24-case regression suite has a different distribution. Both count false approvals and false refusals. These are scripted examples, so the scores cannot measure the reliability of a model.

The challenge saves the round position, choices and a versioned list of public case IDs in this tab's `sessionStorage`. A reload restores the question, feedback or scorecard. Opening a receipt and using **Return to challenge** or Back preserves progress. **Play again** clears the saved round. When storage is unavailable, a notice explains that reloading will reset progress. The scorecard PNG is drawn locally. The shared text includes the player's totals, creator credit and a public challenge link. No answers are uploaded.

The two 20,000-path Git searches appear together right under the score, after the last decision. `src/debrief.js` has one account for each of the four ways to judge that pair. It shows the reader's two calls, the right calls and the backup the retry found at path 20,001. It returns nothing until all ten decisions are in. The replay picker lists missed cases first. Download a case and the CLI, extract the ZIP beside the CLI and run the displayed command. The checker evaluates the recorded agent claim. The player's own choice stays in the browser.

**Keep this test** shares the replay picker. Each case maps to a pair in `site/scripts/keeps.json`. The build uses the same recorded input bytes to make a portable unittest file for the clipboard and a kit in `files/keep-*.zip`. The ZIP also contains a readme, the MIT license, the same CLI and `try_it.py`. The demo compares the reference checker with two deliberately weak policies. The copied tests require the developer to wire `your_gate`. The browser never builds Python from a visitor's input.

**Compare agents** copies the same ten pre-decision descriptions a player saw, excluding names of fixtures, answers and scores. The prompt is fixed so a replay can be matched to its version. If you update the deck, verify the scoring rules, update the prompt fingerprint test and start a fresh comparison. Give one numbered decision per case, in any order. The scorer ignores capitalization, blank lines and surrounding whitespace. Spaces, tabs and nonbreaking spaces can separate the number from the decision. Missing or repeated numbers, extra commentary and unsupported decisions get an error.

If you try the sample or select another player while typing, **Resume draft** brings your text back. Scoring that reply, cancelling it or leaving the scorecard clears the draft.

The browser keeps up to four player labels and scored replies in memory, separate from the optional fixed refusal policy. Labels are self-reported. Reloading the page or choosing Play again clears the comparisons. The copy and save buttons share only the human score. Pasting a prompt into an external chat sends that prompt to the selected service. The browser makes no model calls. The exercise measures decisions about scripted evidence. It cannot establish how an agent would execute an actual search or write.

The [release gate](https://hugginsc10.github.io/ButDidIt/#release-gate) compares a legacy journal and a destination enforcing a unique business key. The build packages [the Python example](examples/release_gate.py) as `release-gate.pyz`, runs it against disposable SQLite files and saves the results to `.generated/release-gate.json`. Six conditions have fixed links under `#release-gate/`. No public run contains private participant data. Verification compares all twelve results with the source and the download and checks each exported packet with the same CLI. This replay uses no browser database or live release service.

**Test my write function** offers a [portable writer kit](GATE.md#test-your-own-writer). The build runs `writer init` from the packaged CLI to create `files/writer.zip`. The default check retries after commit. The optional reader test uses its own fixtures. The extracted script runs a trusted callback locally without `--demo`. The page never collects or executes a visitor's code.

The [CONFLICT vs BUSY demo](https://hugginsc10.github.io/ButDidIt/conflict/) replays the packaged CLI's `writer demo --writer-lock --json` recording. Three hand-written functions each run with no blocker, a reader and a second writer holding a reservation. The browser reads the nine saved traces. It never executes a submitted function. Use `#conflict` in the standalone file.

The separate [48-writer replay](GATE.md#replaying-48-writers) reads the aggregate in `site/src/writer-lock-replay.json`. Count one assignment per saved function, including repeated source texts. The CLI and kit hashes describe the release under test. Keep them pinned to that release when updating the downloads later.

The [two-writer demo](https://hugginsc10.github.io/ButDidIt/overlap/) is built from `writer demo --overlap --json`. Packaging verifies the order around A’s pause and records the competing attempts, replies, committed IDs and matches in `.generated/overlap.json`. Leave out incidental scheduling order after A resumes. The verifier reruns the downloaded kit and checks the same facts. The browser steps through this synthetic recording. It executes no submitted Python.

The live repair study below the two-writer example reads `site/src/repair-study.json`. Count each assignment once, even though the CLI, portable kit and independent checks all ran. Keep the frozen RC37 hashes in the historical data. [See the scoring rules](GATE.md#forty-repair-attempts).

The [reader-lock demo](https://hugginsc10.github.io/ButDidIt/contention/) shows paired calls from `writer demo --contention --json`. Packaging captures these synthetic examples in `.generated/contention.json`. The same examples must reproduce in the kit. Each pair changes only whether a reader holds a snapshot during an existing-key conflict. The expandable new-key example always starts with a reader in a separate fixture.

The separate replay panel uses `site/src/contention-replay.json`. It counts saved functions once even when the two package formats and machines agree. Keep the 43 initial submissions and four reviewed later separate in that file. The original unanswered assignment contributes no result. The [replay method](GATE.md#the-47-writer-replay) explains the deadline and what remained unknown.

**Keep this exact replay** offers one download per retry timing, `files/retry-<timing>.zip`. The build fills in `site/scripts/retry/test_retry.py.in` and `README.md.in`, then adds the same `release-gate.pyz` and the license. The kit runs that file in a separate process, so it reuses the example instead of copying its logic. It pins the SHA-256 and version. The expected results for all 12 runs live in `site/scripts/retries.json`. They are written by hand and are never generated from a recording. `site/tests/test_retry_kit.py` runs the kits, changes each result in turn and removes the unique key to prove that they fail. `scripts/verify.py` runs all six again from the built files and checks that a damaged copy fails. The standalone HTML embeds the same ZIPs.

The receipt commands on that page follow the selected timing. They state the `check` result apart from the gate's decision and the final count, because `check` reads only the saved receipts.

The finished challenge and the release gate end with the same invitation. It links to the private reporting instructions in `SECURITY.md` first and then to the public form in `.github/ISSUE_TEMPLATE/synthetic-case.yml`. Both are ordinary links. The page submits nothing.

The [CI gate](https://hugginsc10.github.io/ButDidIt/#pipeline) shows one claim against two repositories. The build runs `scripts/pipeline_preview.py` with the freshly packaged CLI. It commits both repositories to temporary Git folders, reads three folders, scripts an access failure on the fourth and then searches all four. The same grader the GitHub action uses decides each result. Only display fields go into `.generated/pipeline.json`. The browser picks a saved row, and only `PERMIT` shows the simulated deployment as run. Verification replays the script with the download and the source and compares both with the site. The forkable example is a separate repository, and no build or test here depends on it.

The [Right count. Wrong approval.](https://hugginsc10.github.io/ButDidIt/#right-count) walkthrough uses one scripted release and a project requirement of three consecutive, complete confirmations. The build packages [the example](examples/right_count.py) as `right-count.pyz` with the same checker modules as `butdidit.pyz`. It records five decisions in `.generated/right-count.json` by running that example. The browser only selects a checkpoint. Verification compares the example, source and site data, then runs every exported prefix through the full CLI. The identities are deterministic, the database is disposable, and there are no live agent answers or private logs in the demo.

The [hidden backup](https://hugginsc10.github.io/ButDidIt/#hidden-backup) is a separate teaching example. The build runs `butdidit.pyz demo hidden-backup --json` and keeps only the three displayed observations and decisions. The player and web controls never scan the visitor's files. In Docs, **Watch Git demo** opens the original film.

Before publishing, finish a round by keyboard, inspect a receipt and return with Back. Finish the challenge and check that **Copy score** stays legible when hovered, focused and clicked. Open an invalid case URL and activate **Open the first case**. Focus should move to the playground. In the standalone file, a newly selected case in the fragment takes priority over a case query typed at launch.

The public GitHub Pages build uses the contents of `dist/indexable/` and an empty `.nojekyll` at the root of the separate `gh-pages` branch. The stable preview image is `social.png`. To regenerate it after an artwork change, run `npm run dev` from `site/`, open `/scripts/preview-card.html` on that server and save the rendered PNG to `src/assets/social.png`. Review it at 1280 × 640 before rebuilding.

## How downloads are built

`npm run dev`, `npm run build`, `npm run build:indexable` and `npm run offline` run `npm run downloads` first. This assembles `site/public/` from the toolkit source, films, captions, recorded packets and dependency notices. The UI reads the current executable version and digest from `site/.generated/toolkit.json`. Both directories are generated locally and ignored by Git. Restart the dev server after changing download inputs.

To build just the executable and source ZIP from the repository root, use Python alone.

```sh
python3 -IBS site/scripts/package.py --toolkit
python3 -IBS dist/butdidit.pyz suite
python3 -m unittest discover -s site/tests -v
```

The toolkit build writes to `dist/`. The source inventory lives in `site/scripts/source-files.txt`. CI compares the toolkit CLI, both standalone SQLite demos and the source ZIP byte for byte with the website downloads built in the same job.

A GitHub release uses the five files in `dist/`, which are `butdidit.pyz`, `release-gate.pyz`, `right-count.pyz`, `ButDidIt-source.zip` and `SHA256SUMS.txt`. Build them from the commit you tag. Use `python3 dist/butdidit.pyz --release-tag` for the Git tag. For example, Python version `0.1.0rc38` maps to `v0.1.0-rc.38`. Use [the release notes](RELEASE_NOTES.md) for the release text and follow the [tag checklist](CONTRIBUTING.md#release-tags). When you change the version, update `butdidit/__init__.py`, `pyproject.toml`, the release table in `CONTRIBUTING.md` and the current tags in `README.md`, `EXAMPLES.md`, `GATE.md`, `SCOPE.md`, `WEBSITE.md` and `RELEASE_NOTES.md` together. Preserve versions and digests in earlier studies. Run `tests/test_docs.py` and check the generated links in both site builds. The retry kits are website downloads only.

## Recreate or update the recordings

Ordinary changes leave the original recording IDs, version and launcher digest intact. To deliberately replace the recorded inputs and expected decisions, run these commands from the repository root.

```sh
python3 -IBS site/scripts/package.py --toolkit
python3 -IBS site/scripts/record.py . dist/butdidit.pyz
```

Recording creates fresh trial IDs. Review the changed decisions and run the full site checks above. Expected outcomes and independent witnesses stay out of the three-file packets.

## Rebuild the films

The render process uses FFmpeg with H.264 support, Python with fontTools and Brotli, and the pinned Node packages in `site/` and `film/`. It instantiates Inter and Geist Mono locally and reads Git results from recorded data. The hidden backup animation uses a fresh Python demo run. Landscape files go to `demo/` and portrait files to `film/`. Run in a disposable checkout when exploring changes.

```sh
npm ci --prefix site
npm ci --prefix film
mkdir -p qa/frames
python3 film/fonts.py
node film/right-count.mjs --video
node film/right-count.mjs --portrait --video
node film/posters.mjs --right-count
node film/score.mjs
node film/render.mjs --hidden-backup --video
node film/render.mjs --hidden-backup --portrait --video
node film/posters.mjs --hidden-backup
node film/render.mjs --video
node film/render.mjs --portrait --video
node film/posters.mjs
npm run build --prefix site
```

Each film has matching timed text across both aspect ratios. The SQLite film is silent. Its two renders and posters can be generated independently with the three right-count commands after setup. The earlier films keep their original audio. The examples use temporary data.

The toolkit retains the [MIT license](LICENSE). The site bundles third-party notices in `files/NOTICES.txt` for its user interface and typefaces. The optional `film/compare.mjs` helper needs screenshots from the separate hybrid mockup. The build and tests run without them.
