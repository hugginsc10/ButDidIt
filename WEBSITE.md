# ButDidIt? website and demo sources

The [toolkit README](README.md) covers the Python checker, regression cases and Git demo. This guide covers the website in `site/` and the two 30-second films in `film/`. The generated source archive (`ButDidIt-source.zip`) contains the toolkit, tests, documentation and widescreen demo.

## Build and check the site

Use Node.js 22.12 or newer, npm, Git and Python 3.10+ with SQLite available as `python3`. A warm dependency cache allows `npm ci --offline`. Run these commands from this repository's root.

```sh
cd site
npm ci
npm run build
npm test
npm run test:sites
npm run offline
python3 -IBS scripts/verify.py --offline ButDidIt.html
npm run build:indexable
python3 -IBS scripts/verify.py --root dist/indexable
npm run preview -- --host 127.0.0.1 --port 4267 --strictPort
```

Use a trusted checkout. The verifier compares the source ZIP and executable with the checkout before running them. It exercises the README, runs the four SQLite scenarios, checks all three CLI policies, replays all 31 ZIP packets with the packaged checker and compares the standalone payload with the built files.

- `site/dist/client/` is the default static preview. `site/ButDidIt.html` is a single-file build with local media, fonts, application code and downloads.
- `site/public/SHA256SUMS.txt` lists relative hashes for the distributable files. The standalone build also embeds the checksum file itself.
- The standard preview and standalone file contain a robots exclusion directive. `npm run build:indexable` generates a separate, local `dist/indexable/` without that tag. No build step publishes anything. The exclusion is an indexing preference. Keep private files on the local machine.
- The React UI reads `src/replays.json`. It does not evaluate code, parse arbitrary uploaded traces or call a model. Each output is a recorded decision from the Python CLI.

## Share a receipt or take the challenge

The [playground](https://hugginsc10.github.io/ButDidIt/#playground) puts the selected case ID in the URL. Try [a successful retry](https://hugginsc10.github.io/ButDidIt/?case=recovered-scan#playground) and [a retry in the wrong folder](https://hugginsc10.github.io/ButDidIt/?case=retry-folder#playground). The standalone file uses a fragment for local navigation. **Copy case link** always produces a public URL with just the recorded ID and the playground anchor. An unknown or ambiguous ID displays a recovery message.

The [challenge](https://hugginsc10.github.io/ButDidIt/#challenge) draws ten claims from the recorded scenarios. The reader decides before the page reveals the Python checker's verdict and explanation. Five claims merit approval. Five require withholding it. The 24-case regression suite has a different distribution. Both count false approvals and false refusals. These are scripted examples, so the scores cannot measure the reliability of a model.

Answers stay in the current page's memory. Opening a receipt and returning with Back preserves progress. Reloading starts over. The scorecard PNG is drawn locally. Copying a score shares the totals and a fresh challenge link. Neither action uploads answers.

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

The toolkit build writes to `dist/`. The source inventory lives in `site/scripts/source-files.txt`. CI compares the two toolkit archives byte for byte with the website downloads built in the same job.

## Recreate or update the recordings

Ordinary changes leave the original recording IDs, version and launcher digest intact. To deliberately replace the recorded inputs and expected decisions, run these commands from the repository root.

```sh
python3 -IBS site/scripts/package.py --toolkit
python3 -IBS site/scripts/record.py . dist/butdidit.pyz
```

Recording creates fresh trial IDs. Review the changed decisions and run the full site checks above. Expected outcomes and independent witnesses stay out of the three-file packets.

## Rebuild the films

The render process uses FFmpeg with H.264 support, Python with fontTools and Brotli, and the pinned Node packages in `site/` and `film/`. It instantiates Inter and Geist Mono locally and reads the Git results from the recorded data. The renders write to `demo/ButDidIt.mp4` and `film/ButDidIt-vertical.mp4`. Run in a disposable checkout when exploring changes.

```sh
npm ci --prefix site
npm ci --prefix film
mkdir -p qa/frames
python3 film/fonts.py
node film/score.mjs
node film/render.mjs --video
node film/render.mjs --portrait --video
node film/posters.mjs
npm run build --prefix site
```

Both films have the same timed text and original instrumental track. The command views are animated from a scripted run. They use condensed layouts for legibility. The script creates temporary Git trees and only reads its synthetic data.

The toolkit retains the [MIT license](LICENSE). The site bundles third-party notices in `files/NOTICES.txt` for its user interface and typefaces. The optional `film/compare.mjs` helper needs screenshots from the separate hybrid mockup. The build and tests run without them.
