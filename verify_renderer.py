# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the released small-Czech probes on the exact sealed renderer."""

import argparse
import base64
import csv
import hashlib
import io
import json
import re
import subprocess
import zlib
from pathlib import Path

from analyze_fonts import discover, fingerprint_inputs, reparse_directory

ROOT = Path(__file__).resolve().parent
RELEASE = ROOT / "evidence/qualified-faces-v1.json"

WORKERS = {
    "/ass_worker.py": ROOT / "calibration/ass_worker.py",
    "/ass_pair_worker.py": ROOT / "calibration/fc005/ass_pair_worker.py",
    "/revision_worker.py": ROOT / "calibration/fc005_revision/worker.py",
}
SELECTION = re.compile(
    r"fontselect: \((.*), (\d+), (\d+)\) -> (/inventory/[^,]+), (\d+), (.+)"
)
FIXTURE = {
    "text": "Řekni mi, až budeš u dveří. Čekám.",
    "margin": 50,
    "scale_x": 91,
    "spacing": 0.25,
}


def audit_environment(report, expected, renderer):
    if report["fonts"] != expected:
        raise ValueError("renderer observed different font bytes")
    version_lines = {
        f"libass source: tarball: {renderer['libass']}",
        f"Shaper: FriBidi {renderer['fribidi']} (SIMPLE) HarfBuzz-ng {renderer['harfbuzz']} (COMPLEX)",
        "Using font provider fontconfig",
    }
    if not version_lines <= set(report["log"]):
        raise ValueError("renderer versions or provider differ")
    return {
        expected[path] + ":" + index
        for line in report["fontconfig"]
        for path, index, _ in [line.split("\t")]
    }


def audit_selection(report, rule, member, expected, renderer):
    if audit_environment(report, expected, renderer) != set(rule["peers"]):
        raise ValueError("Fontconfig observed different peer faces")
    required = {700 if rule["target_bold"] == -1 else 400, rule["inline_b"]}
    seen = set()
    for line in report["log"]:
        if not line.startswith(("fontselect:", "Glyph ")):
            continue
        match = SELECTION.fullmatch(line)
        if match is None:
            raise ValueError(f"unverified selection or glyph fallback: {line}")
        family, weight, italic, path, index, ps = match.groups()
        if (
            family != rule["target_family"]
            or path != member
            or expected[path] + ":" + index != rule["target"]
            or ps != rule["target_postscript"]
            or int(weight) not in required
            or int(italic) != (100 if rule["italic"] else 0)
        ):
            raise ValueError(f"renderer selected a different face or variant: {line}")
        seen.add(int(weight))
    if seen != required:
        raise ValueError("style and inline weight requests were not both witnessed")


def run_worker(renderer, mounts, request, *, docker="docker"):
    command = [
        str(docker),
        "run",
        "--rm",
        "-i",
        "--pull",
        "never",
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/scratch:rw,size=32m,mode=1777",
    ]
    for member, path in (WORKERS | mounts).items():
        options = io.StringIO()
        csv.writer(options).writerow(
            ("type=bind", f"source={path}", f"target={member}", "readonly")
        )
        command.extend(("--mount", options.getvalue().removesuffix("\r\n")))
    command.extend(
        ("--entrypoint", "python", renderer["image_id"], "-B", "/revision_worker.py")
    )
    run = subprocess.run(
        command,
        input=json.dumps(request),
        encoding="utf-8",
        capture_output=True,
        check=False,
        timeout=65,
    )
    if run.returncode:
        raise ValueError(run.stderr.strip())
    return json.loads(run.stdout)


def unpack_frames(report, renderer, count):
    width, height = renderer["canvas"]
    extent = width * height
    decoder = zlib.decompressobj()
    frames = decoder.decompress(
        base64.b64decode(report["frames"], validate=True), count * extent + 1
    )
    if not decoder.eof or decoder.unused_data or len(frames) != count * extent:
        raise ValueError("unexpected renderer frame extent")
    return tuple(
        frames[start : start + extent] for start in range(0, len(frames), extent)
    )


def replay(rule, renderer, files, *, docker="docker"):
    mounts, expected = {}, {}
    primary = rule["target"]
    for i, face in enumerate(
        [primary, *(key for key in rule["peers"] if key != primary)]
    ):
        digest, index = face.split(":")
        if index != "0":
            raise ValueError(
                "renderer recipe only supports audited single-face targets"
            )
        path = files[digest].paths[0].resolve(strict=True)
        member = f"/inventory/font{i}{path.suffix.lower()}"
        mounts[member] = path
        expected[member] = digest
    cue = dict(FIXTURE, size=rule["small_ass_size"])
    request = {
        "family": rule["target_family"],
        "weight": rule["inline_b"],
        "italic": rule["italic"],
        "style_bold": rule["target_bold"],
        "cues": [cue, dict(cue, inline=True)],
    }
    report = run_worker(renderer, mounts, request, docker=docker)
    audit_selection(report, rule, next(iter(mounts)), expected, renderer)
    if any(
        hashlib.sha256(frame).hexdigest() != rule["small_frame_sha256"]
        for frame in unpack_frames(report, renderer, 2)
    ):
        raise ValueError("small Czech style or inline frame hash differs")
    print(
        f"{rule['source_family']} -> {rule['target_family']}: ASS {cue['size']}, two exact frame hashes"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--replacements",
        required=True,
        action="append",
        type=Path,
        help="replacement directory or file; repeat to add inputs",
    )
    parser.add_argument("--docker", default="docker", help="Docker executable")
    args = parser.parse_args(argv)
    try:
        if any(map(reparse_directory, args.replacements)):
            raise ValueError("Supply non-linked replacement directories or files")
        found, issues = discover([("windows", path) for path in args.replacements])
        files, errors = fingerprint_inputs(found)
        if issues or errors:
            raise ValueError("Fix replacement discovery and read errors first")
        release = json.loads(RELEASE.read_bytes())
        rules = release["rules"].values()
        unavailable = {
            face
            for rule in rules
            for face in rule["peers"]
            if face.split(":")[0] not in files
        }
        if unavailable:
            raise ValueError(
                "Missing audited target peer(s): " + ", ".join(sorted(unavailable))
            )
        for rule in rules:
            try:
                replay(rule, release["renderer"], files, docker=args.docker)
            except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
                raise ValueError(f"{rule['source_family']}: {error}") from error
        return 0
    except (OSError, ValueError) as error:
        print(f"Renderer replay failed: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
