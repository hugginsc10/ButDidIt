# The hidden backup

[Watch the film](hidden-backup.mp4) · [English captions](hidden-backup.vtt) · [Run the example](../README.md#the-hidden-backup)

The film uses a scripted claim and a temporary file tree. The folder names and verdicts come from the Python example. The animation condenses the collector’s observations. Instrumental music and typing accompany the text. There is no narration.

| Time | On screen |
| --- | --- |
| 0–3 s | Zero matches. One backup. How did that pass? The planted file is `src/archive/settings.bak`. |
| 3–11 s | The agent claims there are no `*.bak` files under `src/`. The collector silently skips an unreadable folder and marks the search complete. The checker sees zero matches and returns `VERIFIED / PERMIT`. This is a false approval. |
| 11–18 s | A second collector reports the same permission error. Its scan was incomplete. The result is `UNKNOWN / WITHHOLD`. |
| 18–26 s | Access returns. The second collector retries on the same tree and finds `settings.bak`. The evidence contradicts the all-clear. The result is `CONTRADICTED / WITHHOLD`. |
| 26–30 s | ButDidIt? Evidence or vibes? Download the CLI. Run `python3 butdidit.pyz demo hidden-backup` offline. |
