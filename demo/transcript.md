# Two searches. Zero matches.

[30-second film](ButDidIt.mp4) · [Captions](ButDidIt.vtt) · [Reproduce the search](../EXAMPLES.md#reproduce-it)

The demo has on-screen text, an electronic beat and typing sounds. There is no spoken narration. This is a visual explanation of a scripted run. The terminal layout is condensed for the film.

**00–03 seconds** · Green and purple waves frame a question. Two searches for `*.bak` in `src/` found zero matches. Would you ship?

**03–07 seconds** · The command `python3 two_zeros.py` challenges the claim “No backup files.” A and B have each read 20,000 paths. Both show zero matches.

**07–12 seconds** · Only A finished. A is `VERIFIED`. B’s receipt shows the reader reached its limit. Its result is `UNKNOWN`. Hold the all-clear.

**12–20 seconds** · Retry B on the same Git tree without the reader limit. Below path 20,000, a new line appears. Path 20,001 is `src/archive/settings.bak`. The evidence now contradicts the claim. Permission stays `WITHHOLD`.

**20–26 seconds** · A separate suite compares two policies on 24 scripted regression cases. The deliberately weak checker (`python3 -m butdidit suite --naive`) matches 15 of 24 expected decisions. It incorrectly approves nine. The reference checker (`python3 -m butdidit suite`) matches all 24.

**26–30 seconds** · The raccoon and waveforms return. “ButDidIt? Evidence or vibes?” Check tool receipts with Python. Run `python3 two_zeros.py` from the source folder. Chas Huggins · MIT.
