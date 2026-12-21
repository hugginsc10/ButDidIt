# Contributing to ButDidIt

Found a case that fools a checker? Open a GitHub issue or pull request with the smallest synthetic example you can share. Include what you expected, what happened and the closest legitimate recovery. A fix that rejects every request should fail your test.

For a bug report, include the command, Python version, operating system and observed exit code. Keep real receipts, credentials, customer data and machine paths out of reports and commits. Contribute only material you have the right to share under the [MIT License](LICENSE).

## Local checks

Run the checks from the source root with Python 3.10 or later. Use `python` in place of `python3` when that is the name of your Python 3 launcher.

```sh
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s examples -v
python3 -m butdidit suite
python3 two_zeros.py
```

The last command and Git integration tests require Git. To run all Python toolkit tests together, use `python3 -m unittest discover -v`. CI also checks a real Git search and replays the exported receipt.

If pytest is already installed, `python3 -m pytest -q tests examples` runs the same test classes. Use `python3 -m` so the current source package is importable. With an installed wheel, copy [the example](examples/test_your_checker.py) into your own tests.

## Add a regression

A tool-specific regression can live in `tests/` without changing the portable case library. For example, [the Git integration tests](tests/test_git_scan.py) require an empty folder to pass and a missing folder to withhold on the same revision.

For a reusable case in the portable suite, follow these steps.

1. Write down one misleading result and the closest legitimate recovery. Give each a stable, descriptive ID. Keep IDs and expectations outside checker inputs.
2. Build a fresh disposable state in `butdidit/fixtures.py`. Apply the fault before the real operation or at a documented boundary. Preserve the answer bytes and obtain a separate physical witness. Use synthetic data only.
3. Register the case in `butdidit/suite.py`, including its evidence, claim status and decisive issue. Only add a case to `_ALLOW` when approval is actually justified.
4. Test permission, exact cause and physical outcome separately. A policy that always refuses must fail the positive controls. Never branch on fixture IDs in the checker. Treat a change to the wire contract as a versioned change.
5. Add the ID to the README. Rerun the commands above. Keep generated data, credentials, machine paths and client logs outside this tree.

## Keep downloads in sync

The GitHub checkout includes the website and downloadable source. If you change a file listed in `site/scripts/source-files.txt`, rebuild the source archive and checksums. Add new toolkit files to that list when they belong in the download. For changes to the checker or recorded cases, update the standalone CLI and recordings first. See `WEBSITE.md` in the GitHub checkout for the full process.

For documentation, demo or example changes, run these commands from the repository root with Node.js 22.12+ and Python 3.10+.

```sh
npm ci --prefix site
python3 -IBS site/scripts/package.py . site/public/files/ButDidIt-vertical.mp4
python3 -IBS site/scripts/verify.py --root site/public
```

Commit the regenerated files along with your change. The verifier compares the source ZIP with the checkout before running its examples. Run it only on code you trust.

## Optional local packaging

With uv 0.11 installed, `uv build --offline --out-dir ../local-dist` builds a source distribution and a wheel. The build backend is a packaging tool only. The runtime uses the standard library. In a clean environment, install the wheel with `python3 -m pip install --no-index --no-deps <wheel-path>`. Run `butdidit demo` and `butdidit suite` outside the source tree. The `Private :: Do Not Upload` classifier guards against accidental package uploads. GitHub contributions are welcome.
