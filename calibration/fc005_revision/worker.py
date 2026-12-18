"""Extend the frozen ASS worker with separate style and static inline requests."""

import ass_pair_worker
import ass_worker

base_document = ass_worker.ass_document


def styled_document(request):
    lines = base_document(request).splitlines()
    for number, line in enumerate(lines):
        if line.startswith("Style: s"):
            fields = line.split(",")
            cue = request["cues"][int(fields[0][len("Style: s") :])]
            fields[7] = str(request["style_bold"])
            fields[11] = str(cue.get("scale_x", 100))
            fields[12] = str(cue.get("scale_y", 100))
            fields[13] = str(cue.get("spacing", 0))
            if cue.get("inline"):
                fields[2] = str(cue["size"] + 3)
            lines[number] = ",".join(fields)
        elif line.startswith("Dialogue: 0,"):
            fields = line.split(",", 9)
            cue = request["cues"][int(fields[3][1:])]
            tags, text = fields[9].split("}", 1)
            request_tags = (
                r"\b" + str(request["weight"]) + r"\i" + str(int(request["italic"]))
            )
            position = tags.removeprefix("{" + request_tags)
            if cue.get("inline"):
                position += (
                    r"\fn"
                    + request["family"]
                    + request_tags
                    + r"\fs"
                    + str(cue["size"])
                )
            elif request.get("historical"):
                position += request_tags
            if cue.get("unwrapped"):
                position += r"\q2"
            if cue.get("force_two"):
                text += r"\N" + cue["text"]
            fields[9] = ("{" + position + "}" if position else "") + text
            lines[number] = ",".join(fields)
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ass_pair_worker.base_document = styled_document
    ass_worker.ass_document = ass_pair_worker.ass_document
    ass_worker.main()
