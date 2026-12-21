# ButDidIt? website and demo sources

This is the private workspace for the site and the two 30-second films. The developer-facing [toolkit README](toolkit/README.md) belongs to a separate local Git worktree. The exact source, including the README, Git example, tests and wide film, is also in [the source archive](site/public/files/ButDidIt-source.zip). The site can build entirely from this repository.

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

## Recreate or update the recordings

The toolkit checkout is intentionally ignored by this repository. When starting with only this repository, extract `site/public/files/ButDidIt-source.zip` to a fresh folder and use its `butdidit-source` directory as `toolkit` below. The `local/` directory contains the renderer and the original instrumental score.

Ordinary website changes do not require new recordings. For a deliberate update, run from the repository root with the chosen standalone CLI already in place.

```sh
python3 -IBS site/scripts/record.py toolkit site/public/files/butdidit.pyz
python3 -IBS site/scripts/package.py toolkit site/public/files/ButDidIt-vertical.mp4
```

Recording creates fresh trial IDs. A new record needs a new build, comparison and review. The packaging script checks that the launcher's Python files and license match the source and only bundles explicitly named files. Expected outcomes and independent witnesses stay out of the three-file packets.

## Rebuild the films

The render process uses FFmpeg with H.264 support, Python with fontTools and Brotli, and the pinned Node packages in `site/` and `local/`. It instantiates Inter and Geist Mono locally and reads the Git results from the recorded data. The initial renders write to `toolkit/demo/` and `downloads/`. Run in a disposable checkout when exploring changes.

```sh
npm ci --prefix local
mkdir -p qa/frames downloads
python3 local/fonts.py
node local/score.mjs
node local/render.mjs --video
node local/render.mjs --portrait --video
node local/posters.mjs
python3 -IBS site/scripts/package.py toolkit downloads/ButDidIt-vertical.mp4
```

Both films have the same timed text and original instrumental track. The command views are animated from a scripted run. They use condensed layouts for legibility. The script creates temporary Git trees and only reads its synthetic data.

The toolkit retains the [MIT license](site/public/files/LICENSE.txt). The site bundles [third-party notices](site/public/files/NOTICES.txt) for its user interface and typefaces. The private working directory also holds local QA, review and recovery materials outside the website build.
