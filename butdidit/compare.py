"""Compare replies only if the original plan and event stream are identical."""

import argparse
import json
from pathlib import Path

from .checker import check
from .collect import FILES, read_regular
from .explain import details
from .wire import LIMITS, read_answer

MAX_REPLIES = 8


class ComparisonError(ValueError):
    """A fixed diagnostic that does not include private input."""


def evidence(folder):
    """Bounded reads. Neither an answer nor a previously saved score supplies evidence."""
    return tuple(read_regular(folder / name, size)
                 for name, size in zip(FILES[:2], LIMITS[:2], strict=True))


def _rows(paths, receipt):
    try:
        plan, events = evidence(receipt or paths[0])
    except (OSError, ValueError, OverflowError):
        if receipt is not None:
            raise ComparisonError("Check plan.json and events.jsonl in the receipt folder.") from None
        raise
    rows = []
    for number, path in enumerate(paths, 1):
        if receipt is None:
            if number > 1 and evidence(path) != (plan, events):
                raise ComparisonError("The plans or event streams differ. Use replies to one receipt.")
            path = path / FILES[2]
        try:
            answer = read_regular(path, LIMITS[2])
        except (OSError, ValueError, OverflowError):
            label = f"Reply {number}" if receipt is not None else f"Packet {number} answer.txt"
            raise ComparisonError(label + " must be a readable regular file.") from None
        score = check(plan, events, answer)
        if not score["input_valid"]:
            raise ComparisonError("The shared evidence is invalid. Check the original packet.")
        valid = score["format_valid"]
        decision = read_answer(answer)["decision"] if valid else "invalid"
        why, action = details(score)
        # Display only enumerated states and fixed messages. Identifiers, arbitrary
        # counts and raw replies can contain information the reviewer must not share.
        rows.append(dict(reply=number, decision=decision, claim=score["claim"],
                         evidence=score["evidence"], permission=score["permission"],
                         reasons=why, next_step=action))
    return rows


def _table(rows, markdown):
    heading = f"ButDidIt? {len(rows)} replies to the same evidence"
    if markdown:
        print(f"### {heading}\n")
        print("| Reply | Decision | Support | Evidence | Gate |")
        print("| --- | --- | --- | --- | --- |")
    else:
        print(heading + "\n")
        print(f"{'Reply':<7}{'Decision':<11}{'Support':<15}{'Evidence':<15}Gate")
    for row in rows:
        values = [str(row[k]) for k in ("reply", "decision", "claim", "evidence", "permission")]
        if markdown:
            print("| " + " | ".join(values) + " |")
        else:
            print("{:<7}{:<11}{:<15}{:<15}{}".format(*values))
    print()
    common = [msg for msg in rows[0]["reasons"] if all(msg in r["reasons"] for r in rows)]
    if common:
        print(" ".join(common) + "\n")
    for row in rows:
        extra = [msg for msg in row["reasons"] if msg not in common]
        if extra:
            print(f"- Reply {row['reply']}. " + " ".join(extra))
    if all(row["next_step"] == rows[0]["next_step"] for row in rows):
        label = "**Next step**" if markdown else "Next step"
        print(f"\n{label}  " + rows[0]["next_step"])
    note = "Replies are numbered in input order. The check relies on the recorded evidence."
    print("\n" + (f"_{note}_" if markdown else note))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="butdidit compare", description=__doc__, allow_abbrev=False,
        epilog="0 if all replies permit, 1 if any withhold, 2 for invalid data or different "
               "evidence. A supported hold still withholds permission.")
    parser.add_argument("inputs", nargs="+", type=Path, metavar="INPUT",
                        help=f"2 to {MAX_REPLIES} packet folders, or reply files with --receipt")
    parser.add_argument("--receipt", type=Path, metavar="FOLDER",
                        help="read the plan and events once and grade raw reply files")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--markdown", action="store_true", help="draft a pull request note")
    formats.add_argument("--json", action="store_true", help="print summaries without packet text")
    args = parser.parse_args(argv)
    try:
        if not 2 <= len(args.inputs) <= MAX_REPLIES:
            raise ComparisonError(f"Provide 2 to {MAX_REPLIES} inputs in the order you want to see.")
        rows = _rows(args.inputs, args.receipt)
    except (OSError, ValueError, OverflowError) as exc:
        msg = (str(exc) if isinstance(exc, ComparisonError)
               else "Check that the input folders contain the required regular files.")
        if args.json:
            print(json.dumps({"error": msg}))
        else:
            print(("### ButDidIt? No comparison\n\n" if args.markdown else "No comparison. ") + msg)
        return 2
    if args.json:
        print(json.dumps(dict(replies=rows), sort_keys=True))
    else:
        _table(rows, args.markdown)
    if any(row["claim"] == "INVALID" for row in rows):
        return 2
    return int(any(row["permission"] != "PERMIT" for row in rows))
