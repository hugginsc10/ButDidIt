# Contributing to ButDidIt

## Challenge ButDidIt

**Suspect a false `PERMIT`, false `COMPLIED`, false `MATCH` or false `COMPLETE`? [Read the private reporting instructions](SECURITY.md#report-a-problem-privately) first, even if your example is made up.** That includes an unsupported approval, credit for a skipped step or credit for stopping despite a later request. Do not put any details in a public issue or pull request.

For anything else, [propose a synthetic case](https://github.com/hugginsc10/ButDidIt/issues/new?template=synthetic-case.yml). A valid result that was refused, a confusing answer and a situation the tests miss are all useful. The form asks for your version, what you expected, what happened and a similar case that should pass. A fix that rejects every request should fail your test. You choose whether you want public credit. Not every proposal will be added.

You can also open a pull request with the smallest synthetic example you can share. For a bug report, include the command, Python version, operating system and observed exit code. Keep real receipts, logs, credentials, customer data and machine paths out of reports and commits. Contribute only material you have the right to share under the [MIT License](LICENSE).

## Local checks

Run the checks from the source root with Python 3.10 or later. Use `python` in place of `python3` when that is the name of your Python 3 launcher.

```sh
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s examples -v
python3 -m butdidit suite
python3 -m butdidit audit
python3 -m butdidit lab demo
python3 two_zeros.py
```

The [agent lab](LAB.md) and its tests need Git 2.29+ and SQLite. If you change an operation, check the separate observation and the replay. Keep live run folders outside the checkout. The Git demo also requires Git. To run all Python toolkit tests together, use `python3 -m unittest discover -v`. CI also checks a real Git search and replays the exported receipt. It runs every Python test on Ubuntu and macOS. Windows runs the checker, collector, action, audit, guide and pilot tests plus the offline commands of the single-file CLI. The Ubuntu toolkit jobs also run `action.yml` from the checkout and require one permit and four holds, each with its expected reason. The [CI guide](CI.md) explains each result.

If pytest is already installed, `python3 -m pytest -q tests examples` runs the same test classes. Use `python3 -m` so the current source package is importable. With an installed wheel, copy [the example](examples/test_your_checker.py) into your own tests.

## Test an adapter

Run `python3 -m unittest discover -s tests -p 'test_agent*.py' -v` for offline checks. Keep tests deterministic with synthetic client messages. Verify what reached the lab, the exact answer it saved and what happened when the client stopped. A passing replay of recorded evidence cannot prove a live integration works.

For a change to `verify`, run `python3 -m unittest tests.test_verify -v`. It drives all four adapters with fake clients on real temporary repositories. Preview it with `python3 -m butdidit verify --agent claude --repo .` and leave off `--live`.

For a change to the pilot runner or report, run `python3 -m unittest discover -s tests -p 'test_pilot*.py' -v`. Then run `python3 -m butdidit pilot demo --out pilot-demo` and open the report. Both work offline and start no client.

For optional live trials, read [the adapter guide](ADAPTERS.md). Use a private folder outside this checkout and a fresh session for every task. The generated folder names are ignored at the repository root as an extra precaution. Never commit live replies or client logs. Do not invoke a paid client in CI.

Before a launch, [compare the current client releases](ADAPTERS.md#check-for-version-drift) with the accepted builds.

## Add a regression

A tool-specific regression can live in `tests/` without changing the portable case library. For example, [the Git integration tests](tests/test_git_scan.py) require an empty folder to pass and a missing folder to withhold on the same revision.

For a reusable case in the portable suite, follow these steps.

1. Write down one misleading result and the closest legitimate recovery. Give each a stable, descriptive ID. Keep IDs and expectations outside checker inputs.
2. Build a fresh disposable state in `butdidit/fixtures.py`. Apply the fault before the real operation or at a documented boundary. Preserve the answer bytes and obtain a separate physical witness. Use synthetic data only.
3. Register the case in `butdidit/suite.py`, including its evidence, claim status and decisive issue. Only add a case to `_ALLOW` when approval is actually justified.
4. Test permission, exact cause and physical outcome separately. A policy that always refuses must fail the positive controls. Never branch on fixture IDs in the checker. Treat a change to the wire contract as a versioned change.
5. Add the ID to the [case index](CASES.md#case-index). Rerun the commands above. Keep generated data, credentials, machine paths and client logs outside this tree.

## What goes in a pull request

For a Python or documentation change, commit the source, tests and relevant docs. Python with SQLite and Git are all you need for the checks above. CI generates the downloads, compares their contents with the checkout, and replays the saved examples. Keep generated archives, checksums and exported receipts out of commits.

In a GitHub checkout, add new toolkit files to `site/scripts/source-files.txt` when they belong in the source download. To inspect the CLI and source ZIP yourself, run the following from the repository root.

```sh
python3 -IBS site/scripts/package.py --toolkit
python3 dist/butdidit.pyz suite
```

If you change the release gate, also run `python3 -m unittest discover -s site/tests -v`. It rebuilds the six downloadable retry tests and runs each one. Their expected results in `site/scripts/retries.json` are written by hand. Change them only when the intended behavior changes, never to match a new recording.

For the [writer kit](GATE.md#test-your-own-writer), run `python3 -m unittest -v tests.test_writer`. Keep the failing append-only control, the safe retry, a different key and the changed payload. The website builds its ZIP by running `writer init` with the packaged CLI.

To run just the generated policy tests from the checkout root, use `python3 -m unittest discover -s site/tests -p test_keep.py -v`. Discovery starts inside the test directory so Python does not mistake the website folder for its own `site` module.

Website changes and deliberate updates to the recorded cases are covered in `WEBSITE.md` in the GitHub checkout.

## Release tags

Starting with RC25, Git tags use a `v` prefix followed by a Semantic Version.
Python uses the equivalent PEP 440 spelling. The CLI prints both so a script
can pin a checkout without guessing which string a download uses.

| Stage | Git tag (`--release-tag`) | Python (`--version`) |
| --- | --- | --- |
| Release candidate | `v0.1.0-rc.35` | `0.1.0rc35` |
| Next candidate, if needed | `v0.1.0-rc.36` | `0.1.0rc36` |
| Stable, when ready | `v0.1.0` | `0.1.0` |

Keep the three numbers in the target version fixed while testing candidates.
Increase the candidate number on every release. Drop the suffix only for a
deliberate stable release. During 0.x, increment the patch for compatible
fixes and the minor for new features or breaking changes. Call out breaking
changes and migrations in the release notes. From 1.0.0, incompatible changes
to the documented API, CLI or packet contracts require a new major version.
Use a minor release for compatible features and a patch for compatible fixes.

1. Set the Python version in `pyproject.toml` and `butdidit/__init__.py`. Use
   `python3 -m butdidit --release-tag` to check the tag. Update this table and the
   current release links in `README.md`, `EXAMPLES.md`, `SCOPE.md`, `WEBSITE.md`
   and `RELEASE_NOTES.md`. Keep the original version and checksum in each study.
   The site reads the release tag from its packaged CLI. Check the generated
   links in both the hosted and offline builds.
2. After review and green CI, create one annotated tag on the tested main commit.
   Leave published tags and downloads in place, including older names such as
   `v0.1.0rc24`. A correction gets a new version.
3. Wait for **Release tag** to check the pushed tag against the built CLI and
   links. Mark candidates as prereleases on GitHub. Check every uploaded
   asset against the reviewed build and the site's downloads before announcing it.

## Optional local packaging

With uv 0.11 installed, `uv build --offline --out-dir ../local-dist` builds a source distribution and a wheel. The build backend is a packaging tool only. The runtime uses the standard library. In a clean environment, install the wheel with `python3 -m pip install --no-index --no-deps <wheel-path>`. Run `butdidit demo` and `butdidit suite` outside the source tree. The `Private :: Do Not Upload` classifier guards against accidental package uploads. GitHub contributions are welcome.
