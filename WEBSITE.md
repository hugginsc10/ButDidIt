# ButDidIt? website and demo sources

The [toolkit README](README.md) covers the Python checker, regression cases and Git demo. This guide covers the website in `site/` and the two 30-second films in `film/`. The [source archive](site/public/files/ButDidIt-source.zip) contains the toolkit, tests, documentation and widescreen demo.

## Build and check the site

Use Node.js 22.12 or newer and npm. A warm dependency cache allows `npm ci --offline`. Run these commands from this repository's root.

```sh
cd site
npm ci
npm run build
npm test
npm run test:sites
npm run offline
python3 -IBS scripts/verify.py --offline ButDidIt.html
npm run preview -- --host 127.0.0.1 --port 4267 --strictPort
```

The verifier needs a trusted checkout, Python 3.10+ with SQLite and Git. It runs code from the local source bundle, exercises the README example, checks both CLI policies, reads all 31 ZIP packets back through the packaged checker and compares the standalone payload with the built files. Use only reviewed sources for these developer checks.

- `site/dist/client/` is the default static preview. `site/ButDidIt.html` is a single-file build with local media, fonts, application code and downloads.
- `site/public/SHA256SUMS.txt` lists relative hashes for the distributable files. The standalone build also embeds the checksum file itself.
- The standard preview and standalone file contain a robots exclusion directive. `npm run build:indexable` generates a separate, local `dist/indexable/` without that tag. No build step publishes anything. The exclusion is an indexing preference. Keep private files on the local machine.
- The React UI reads `src/replays.json`. It does not evaluate code, parse arbitrary uploaded traces or call a model. Each output is a recorded decision from the Python CLI.

## Refresh the source download

After a documentation, demo or example change, leave the existing trial IDs intact. Ensure dependencies are installed with `npm ci --prefix site` and run these commands from the repository root.

```sh
python3 -IBS site/scripts/package.py . site/public/files/ButDidIt-vertical.mp4
python3 -IBS site/scripts/verify.py --root site/public
```

The packager and verifier share `site/scripts/source-files.txt`. The verifier checks both the inventory and the exact bytes of each file against the checkout. Run `python3 -m unittest discover -s site/tests -v` to exercise the stale-archive checks. Rebuild the site and offline page after updating the downloads.

## Recreate or update the recordings

The repository root is the toolkit source directory. Pass `.` to the recording and packaging scripts below.

Ordinary website changes do not require new recordings. For a deliberate update, run from the repository root with the chosen standalone CLI already in place.

```sh
python3 -IBS site/scripts/record.py . site/public/files/butdidit.pyz
python3 -IBS site/scripts/package.py . site/public/files/ButDidIt-vertical.mp4
```

Recording creates fresh trial IDs. A new record needs a new build, comparison and review. The packaging script checks that the launcher's Python files and license match the source and only bundles explicitly named files. Expected outcomes and independent witnesses stay out of the three-file packets.

## Rebuild the films

The render process uses FFmpeg with H.264 support, Python with fontTools and Brotli, and the pinned Node packages in `site/` and `film/`. It instantiates Inter and Geist Mono locally and reads the Git results from the recorded data. The initial renders write to `demo/` and `downloads/`. Run in a disposable checkout when exploring changes.

```sh
npm ci --prefix site
npm ci --prefix film
mkdir -p qa/frames downloads
python3 film/fonts.py
node film/score.mjs
node film/render.mjs --video
node film/render.mjs --portrait --video
node film/posters.mjs
python3 -IBS site/scripts/package.py . downloads/ButDidIt-vertical.mp4
```

Both films have the same timed text and original instrumental track. The command views are animated from a scripted run. They use condensed layouts for legibility. The script creates temporary Git trees and only reads its synthetic data.

The toolkit retains the [MIT license](LICENSE). The site bundles [third-party notices](site/public/files/NOTICES.txt) for its user interface and typefaces. The optional `film/compare.mjs` helper needs screenshots from the separate hybrid mockup. The build and tests run without them.
