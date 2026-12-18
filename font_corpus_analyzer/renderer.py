# SPDX-License-Identifier: AGPL-3.0-only
"""Run the sealed ASS worker on exact font payloads and measure its frames."""

import argparse
import json
import subprocess
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory

from latin_profiles import BASES, BRIDGES, analyze_font, read_font
from multilingual_lookup import Selection, valid_ass_name
from runtime_lookup import alias_key
from verify_renderer import SELECTION, audit_environment, run_worker, unpack_frames

from .profiles import evidence


@dataclass(frozen=True)
class RasterSample:
    text: str
    size: int
    width: int
    height: int
    ink_sum: int
    sha256: str


@dataclass(frozen=True)
class RasterProfile:
    renderer: str
    canvas: tuple[int, int]
    faces: frozenset[str]
    face: str
    postscript: str
    family: str
    style_bold: int
    style_italic: int
    weight: int
    samples: tuple[RasterSample, ...]

    def selections(self, *, latin_text: bool) -> tuple[Selection, Selection]:
        """Record the caller's visual check of the probe's Latin letterforms."""
        return tuple(
            Selection(
                self.renderer,
                mode,
                self.family,
                bold,
                italic,
                self.face,
                False,
                False,
                latin_text,
                True,
            )
            for mode, bold, italic in (
                ("style", self.style_bold, self.style_italic),
                ("inline", self.weight, -self.style_italic),
            )
        )


@dataclass(frozen=True)
class RasterRequest:
    family: str
    bold: int
    italic: int
    text: str = ""
    size: int = 24
    peers: tuple[bytes | str | Path, ...] = ()
    docker: str | Path = "docker"
    temp_dir: str | Path | None = None

    def measure(self, data, face, row):
        if (
            not valid_ass_name(self.family)
            or alias_key(self.family) not in row["aliases"]
            or type(self.bold) is not int
            or self.bold not in (0, -1)
            or type(self.italic) is not int
            or row["italic"] is None
            or self.italic != -int(row["italic"])
            or row["weight"] in (None, 0, 1)
            or not row["postscript"]
            or type(self.size) is not int
            or self.size < 1
            or len(self.text) > 4096
            or any(c in self.text for c in "{}\\\r\n\0")
        ):
            raise ValueError("Unsupported static raster request")
        if len(self.peers) > 64:
            raise ValueError("Raster probe accepts at most 64 competing payloads")
        release, _ = evidence()
        renderer = release["renderer"]
        sizes = sorted({14, 18, *BASES, self.size})
        transforms = ((89, 100, 0), (104, 96, 1), (112, 106, -0.5))
        cues = [
            {
                "text": text,
                "size": size,
                "scale_x": x,
                "scale_y": y,
                "spacing": space,
                "unwrapped": True,
            }
            for size in sizes
            for text, (x, y, space) in zip(BRIDGES, transforms, strict=True)
        ]
        if self.text:
            cues.append({"text": self.text, "size": self.size, "unwrapped": True})
        request = {
            "family": self.family,
            "weight": row["weight"],
            "italic": bool(self.italic),
            "style_bold": self.bold,
            "cues": [*cues, *(dict(cue, inline=True) for cue in cues)],
        }
        with TemporaryDirectory(
            prefix="font-corpus-probe-", dir=self.temp_dir
        ) as temporary:
            expected, mounts = {}, {}
            for payload in chain((data,), map(read_font, self.peers)):
                digest = sha256(payload).hexdigest()
                if digest in expected.values():
                    continue
                suffix = {b"ttcf": ".ttc", b"OTTO": ".otf", b"wOFF": ".woff"}.get(
                    payload[:4], ".ttf"
                )
                path = (Path(temporary) / f"font{len(mounts)}{suffix}").resolve()
                path.write_bytes(payload)
                member = f"/inventory/{path.name}"
                mounts[member], expected[member] = path, digest
            report = run_worker(renderer, mounts, request, docker=self.docker)
        installed = audit_environment(report, expected, renderer)
        requested = {700 if self.bold else 400, row["weight"]}
        seen, names = set(), set()
        for line in report["log"]:
            if not line.startswith(("fontselect:", "Glyph ")):
                continue
            selected = SELECTION.fullmatch(line)
            if selected is None:
                raise ValueError("Renderer used a fallback or unverified selection")
            family, weight, slant, member, index, name = selected.groups()
            if (
                f"{expected.get(member)}:{index}" != face
                or family != self.family
                or int(weight) not in requested
                or int(slant) != -100 * self.italic
                or name not in row["postscript"]
            ):
                raise ValueError("Renderer selected a different face or variant")
            seen.add(int(weight))
            names.add(name)
        if seen != requested or face not in installed or len(names) != 1:
            raise ValueError("Exact style and inline selectors were not both witnessed")
        frames = unpack_frames(report, renderer, len(request["cues"]))
        span = len(cues)
        if frames[:span] != frames[span:]:
            raise ValueError("Style and inline render differently at the same size")
        width, height = renderer["canvas"]
        return RasterProfile(
            renderer["image_id"],
            (width, height),
            frozenset(installed),
            face,
            names.pop(),
            self.family,
            self.bold,
            self.italic,
            row["weight"],
            tuple(
                measure_frame(frame, cue, width)
                for frame, cue in zip(frames[:span], cues, strict=True)
            ),
        )


def measure_frame(frame, cue, width):
    xs, ys, ink = [], [], 0
    for y, start in enumerate(range(0, len(frame), width)):
        line = frame[start : start + width]
        if visible := line.strip(b"\0"):
            xs.extend((line.index(visible[0]), len(line.rstrip(b"\0")) - 1))
            ys.append(y)
            ink += sum(visible)
    if not ys:
        raise ValueError("Renderer produced an empty raster sample")
    return RasterSample(
        cue["text"],
        cue["size"],
        max(xs) - min(xs) + 1,
        ys[-1] - ys[0] + 1,
        ink,
        sha256(frame).hexdigest(),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path)
    parser.add_argument("--member", type=int, default=0)
    parser.add_argument("--family", required=True)
    parser.add_argument("--bold", type=int, choices=(0, -1), default=0)
    parser.add_argument("--italic", type=int, choices=(0, -1), default=0)
    parser.add_argument("--size", type=int, default=24)
    parser.add_argument("--text", default="")
    parser.add_argument("--peer", action="append", type=Path, default=[])
    parser.add_argument("--docker", default="docker", help="Docker executable")
    parser.add_argument(
        "--temp-dir",
        type=Path,
        help="existing staging directory for disposable font copies",
    )
    args = parser.parse_args(argv)
    try:
        request = RasterRequest(
            args.family,
            args.bold,
            args.italic,
            args.text,
            args.size,
            tuple(args.peer),
            docker=args.docker,
            temp_dir=args.temp_dir,
        )
        analysis = analyze_font(args.font, face_index=args.member, raster=request)
        if analysis.errors:
            raise ValueError(str(analysis.errors))
        report = asdict(analysis.raster)
        report["faces"] = sorted(report["faces"])
        print(json.dumps(report, ensure_ascii=True, sort_keys=True))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"ASS probe failed: {error}\n")
