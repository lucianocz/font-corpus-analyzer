"""Extend the unchanged FC-004 renderer with coincident positioned events."""

import re

import ass_worker

base_document = ass_worker.ass_document


def ass_document(request):
    document = base_document(request)
    events = [line for line in document.splitlines() if line.startswith("Dialogue: ")]
    for i, cue in enumerate(request["cues"]):
        previous = cue.get("also_show")
        if previous is None:
            continue
        reference = request["cues"][previous]
        if (
            not 0 <= previous < i
            or "position" not in cue
            or "position" not in reference
        ):
            raise ValueError("a companion needs two explicit positions")
        _, start, end, _ = events[i].split(",", 3)
        _, _, _, tail = events[previous].split(",", 3)
        if not re.match(r"s\d+,", tail):
            raise ValueError("unexpected companion event")
        document += f"Dialogue: 1,{start},{end},{tail}\n"
    return document


if __name__ == "__main__":
    ass_worker.ass_document = ass_document
    ass_worker.main()
