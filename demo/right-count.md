# Right count. Wrong approval.

[Watch the 30-second film](right-count.mp4) · [Captions](right-count.vtt) · [Step through the receipts](https://hugginsc10.github.io/ButDidIt/#right-count)

A silent, scripted example with one write to a disposable SQLite journal. The project sets its rule in advance. Each time the reader stops, a scripted caller asks for approval based on the evidence so far.

| Time | What happens |
| --- | --- |
| 00–04 | Right count. Wrong approval. |
| 04–10 | This release needs three consecutive complete checks that confirm exactly one matching row with the same identity. |
| 10–15 | Read 1 confirms row 42. The caller asks to approve. ButDidIt verifies the count and withholds approval because only one of three checks is complete. |
| 15–20 | Read 2 sees row 42 but stops before the last page. Its exact count is unknown. The streak resets to zero. |
| 20–27 | Reads 3, 4 and 5 each confirm the same single row. The third consecutive confirmation earns permission. Nothing was written again. |
| 27–30 | ButDidIt? Replay the demo offline with `python3 right-count.pyz` or [open the interactive version](https://hugginsc10.github.io/ButDidIt/#right-count). |

Download [right-count.pyz](https://hugginsc10.github.io/ButDidIt/files/right-count.pyz) and run `python3 right-count.pyz` in its folder, or run `python3 -m examples.right_count` from the project root. The [source](../examples/right_count.py) uses Python 3.10+ and the standard library. No network, credentials or agent are needed.

To save the five checkpoints, pass `--export my-checks` with a new folder name. Download the [full CLI](https://hugginsc10.github.io/ButDidIt/files/butdidit.pyz) to the same folder. Run `python3 butdidit.pyz check my-checks/early --json` and repeat with `ready`. From a checkout, use `python3 -m butdidit` in place of `python3 butdidit.pyz`. A withheld approval exits with status 1. A permitted approval exits with status 0.

These deterministic identifiers are for a self-contained teaching example. Use unique identities and a trusted collector in real integrations. The checker receives the assigned rule explicitly. It cannot discover a project policy or a row omitted from every receipt.
