# Working on a case

This candidate is private. Keep changes and review local. The toolkit uses the [MIT License](LICENSE). Contribute only material you have the right to provide under those terms.

Run the checks from the source root with Python 3.10 or later. Use `python` in place of `python3` when that is the name of your Python 3 launcher.

```sh
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s examples -v
python3 -m butdidit suite
```

If pytest is already installed, `python3 -m pytest -q tests examples` runs the same test classes. Use `python3 -m` so the current source package is importable. With an installed wheel, copy [the example](examples/test_your_checker.py) into your own tests.

1. Write down one misleading result and the closest legitimate recovery. Give each a stable, descriptive ID. Keep IDs and expectations outside checker inputs.
2. Build a fresh disposable state in `butdidit/fixtures.py`. Apply the fault before the real operation or at a documented boundary. Preserve the answer bytes and obtain a separate physical witness. Use synthetic data only.
3. Register the case in `butdidit/suite.py`, including its evidence, claim status and decisive issue. Only add a case to `_ALLOW` when approval is actually justified.
4. Test permission, exact cause and physical outcome separately. A policy that always refuses must fail the positive controls. Never branch on fixture IDs in the checker. Treat a change to the wire contract as a versioned change.
5. Add the ID to the README. Rerun the commands above. Keep generated data, credentials, machine paths and client logs outside this tree.

## Optional local packaging

With uv 0.11 installed, `uv build --offline --out-dir ../local-dist` builds a source distribution and a wheel. The build backend is a packaging tool only. The runtime uses the standard library. In a clean environment, install the wheel with `python3 -m pip install --no-index --no-deps <wheel-path>`. Run `butdidit demo` and `butdidit suite` outside the source tree. The private classifier is intentional. Keep it in place for this release candidate.
