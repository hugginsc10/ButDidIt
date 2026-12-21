"""Share the same three-file export between the Git and SQLite examples."""


def export(folder, plan, events, answer):
    folder.mkdir(mode=0o700)
    for name, data in (("plan.json", plan), ("events.jsonl", events), ("answer.txt", answer)):
        with (folder / name).open("xb") as stream:
            stream.write(data)
