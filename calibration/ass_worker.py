"""Run inside the pinned, network-free Debian image."""

import base64
import hashlib
import json
import os
import subprocess
import sys
import zlib
from pathlib import Path

WIDTH, HEIGHT = 960, 540
SCRATCH = Path("/scratch")
STYLE_FORMAT = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
    "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
    "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
)


def ass_document(request):
    styles = []
    events = []
    for index, cue in enumerate(request["cues"]):

        def timecode(second, hundredths):
            minutes, seconds = divmod(second, 60)
            return f"0:{minutes:02}:{seconds:02}.{hundredths:02}"

        outline = 2 if cue.get("styled") else 0
        weight = request["weight"]
        italic = int(request["italic"])
        styles.append(
            f"Style: s{index},{request['family']},{cue['size']},&H00FFFFFF,&H000000FF,"
            f"&H00000000,&H00000000,{int(weight >= 700) * -1},{-italic},0,0,100,100,0,0,1,{outline},0,"
            f"{cue.get('anchor', 2)},{cue.get('margin', 50)},{cue.get('margin', 50)},42,1"
        )
        tags = "{\\b" + str(weight) + "\\i" + str(italic)
        if "position" in cue:
            x, y = cue["position"]
            tags += f"\\pos({x},{y})"
        tags += "}"
        text = cue["text"]
        if any(c in text for c in "{}\\\r\n"):
            raise ValueError("unescaped text in fixture")
        events.append(
            f"Dialogue: 0,{timecode(index, 0)},{timecode(index, 80)},s{index},,0,0,0,,{tags}{text}"
        )
    return "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {WIDTH}",
            f"PlayResY: {HEIGHT}",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "[V4+ Styles]",
            f"Format: {STYLE_FORMAT}",
            *styles,
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            *events,
            "",
        ]
    )


def hashes():
    result = {}
    for font in sorted(Path("/inventory").glob("*")):
        with font.open("rb") as stream:
            result[str(font)] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def main():
    job = json.load(sys.stdin)
    config = SCRATCH / "fonts.conf"
    config.write_text(
        '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">'
        "<fontconfig><dir>/inventory</dir><cachedir>/scratch/cache</cachedir></fontconfig>",
        encoding="utf-8",
    )
    env = dict(
        os.environ,
        FONTCONFIG_FILE=str(config),
        FONTCONFIG_PATH=str(SCRATCH),
        HOME=str(SCRATCH),
        XDG_CACHE_HOME=str(SCRATCH),
    )
    before = hashes()
    font_list = subprocess.check_output(
        ["fc-list", "-f", "%{file}\t%{index}\t%{postscriptname}\n"],
        env=env,
        text=True,
        timeout=15,
    )
    script = ass_document(job)
    (SCRATCH / "probe.ass").write_text(script, encoding="utf-8")
    styled = [f"eq(n,{n})" for n, cue in enumerate(job["cues"]) if cue.get("styled")]
    background = (
        f",drawbox=color=0x505963:t=fill:enable='{'+'.join(styled)}'" if styled else ""
    )
    filters = "format=gray" + background + ",subtitles=/scratch/probe.ass"
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "verbose",
        "-filter_threads",
        "1",
        "-f",
        "lavfi",
        "-i",
        f"color=black:s={WIDTH}x{HEIGHT}:r=1",
        "-vf",
        filters,
        "-frames:v",
        str(len(job["cues"])),
        "-threads",
        "1",
        "-pix_fmt",
        "gray",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, check=True, capture_output=True, env=env, timeout=35)
    if len(proc.stdout) != WIDTH * HEIGHT * len(job["cues"]) or before != hashes():
        raise ValueError("unexpected frame bytes or font changed during render")
    logs = proc.stderr.decode("utf-8", errors="replace")
    indicators = ("fontselect:", "Glyph ", "libass ", "Shaper:", "font provider")
    print(
        json.dumps(
            {
                "fonts": before,
                "fontconfig": font_list.splitlines(),
                "ass": script,
                "command": cmd,
                "log": [
                    line.split("] ", 1)[-1]
                    for line in logs.splitlines()
                    if any(s in line for s in indicators)
                ],
                "frames": base64.b64encode(zlib.compress(proc.stdout, level=4)).decode(
                    "ascii"
                ),
            }
        )
    )


if __name__ == "__main__":
    main()
