# SPDX-License-Identifier: AGPL-3.0-only
"""Inspect exact face coverage and portable Latin outline evidence."""

import hashlib
import logging
from dataclasses import dataclass
from io import BytesIO
from math import isclose
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING

from fontTools.ttLib import TTFont, TTLibError

from analyze_fonts import MAX_BYTES, Inspection, identify, verified_bytes
from font_metrics import (
    COLOR_TABLES,
    FONT_ERRORS,
    default_glyphset,
    face_names,
    glyph_probe,
    outline_type,
    read_table,
    safe_name,
    variant_evidence,
)
from runtime_lookup import alias_key
from unicode_coverage import inspect_unicode
from unicode_repertoire import missing

if TYPE_CHECKING:
    from font_corpus_analyzer.renderer import RasterProfile, RasterRequest

BASES = (24, 36, 48)
BRIDGES = ("Wait for me by the old gate.", "THE HIDDEN ROOM 01", "Hnx0 lll mmm WWW")
STEMS = "HInoO"
SAMPLE = "".join(sorted(set("".join(BRIDGES) + STEMS + "Il1MWmw0123456789")))
NEEDED = set("".join(BRIDGES) + "x")
UNIT = 1_000_000


def classify(variant):
    major = (variant["ibm_family_class"] or 0) >> 8
    ibm = "serif" if major in {1, 2, 3, 4, 5, 7} else "sans" if major == 8 else None
    panose = variant["panose"] or {}
    serif = panose.get("bSerifStyle") or 0
    shape = None
    if panose.get("bFamilyType") == 2:
        if 2 <= serif <= 10 or serif in (14, 15):
            shape = "serif"
        elif 11 <= serif <= 13:
            shape = "sans"
    kind = None if ibm and shape and ibm != shape else ibm or shape
    decorative = major in {9, 10} or panose.get("bFamilyType") in {3, 4}
    return kind, decorative


def primary_family(table, names):
    if table is not None:
        for platform, encoding, language in ((3, 1, 0x409), (3, 10, 0x409), (1, 0, 0)):
            try:
                record = table.getName(1, platform, encoding, language)
                name = safe_name(record.toUnicode()) if record else None
            except FONT_ERRORS + (UnicodeError,):
                continue
            if name in names["family"] and ass_name(name):
                return name
    return next((name for name in names["family"] if ass_name(name)), None)


def ass_name(name):
    return isinstance(name, str) and bool(name) and not any(c in name for c in ",{}\\")


def round_unit(number):
    # Coarsen outline results before integer scoring. Native font tolerance is
    # much smaller than a thousandth of an ASS pixel at the tested sizes.
    return round(number * 100_000) * 10


def comparison_glyphset(font, kind):
    upem = font["head"].unitsPerEm
    if kind != "cff":
        return default_glyphset(font, kind, upem, set())
    top = font["CFF "].cff.topDictIndex[0]
    x, b, c, y, dx, dy = top.FontMatrix
    if (
        any((b, c, dx, dy))
        or not all(isclose(scale, 1 / upem, rel_tol=1e-6) for scale in (x, y))
        or any("FontMatrix" in fd.rawDict for fd in getattr(top, "FDArray", ()))
    ):
        return None
    return font.getGlyphSet()


def primitives(font, kind, win_height, ranges, gids, variant):
    if missing(ranges, NEEDED):
        return "missing_latin_bridges", None, None
    order = font.getGlyphOrder()
    glyphset = comparison_glyphset(font, kind)
    if glyphset is None:
        return (
            "unverified_cff_matrix" if kind == "cff" else "missing_outline_profile",
            None,
            None,
        )
    metrics = font["hmtx"].metrics
    glyphs = {}
    for c in SAMPLE:
        if missing(ranges, c):
            continue
        name = order[gids[ord(c)]]
        raw_advance = metrics[name][0]
        if not 0 <= raw_advance <= win_height * 8:
            return "implausible_latin_metrics", None, None
        glyph = glyph_probe(
            glyphset, name, raw_advance / win_height, win_height, c in STEMS, False
        )
        bounds = [round_unit(n) for n in glyph.bounds] if glyph.bounds else None
        area = round_unit(glyph.area) if glyph.area is not None else None
        stems = glyph.strokes.get("horizontal", [])
        glyphs[c] = [
            round_unit(glyph.advance),
            bounds,
            area,
            round_unit(median(stems)) if stems else None,
        ]
    if any(
        not glyphs[c][0] or c != " " and (not glyphs[c][1] or not glyphs[c][2])
        for c in NEEDED
    ):
        return "missing_outline_profile", None, None
    widths = [glyphs[c][0] for c in glyphs if c != " "]
    fixed = max(widths) - min(widths) <= 2
    if variant["declared_fixed_pitch"] is not fixed:
        return "indeterminate_pitch", None, None
    return "profiled", "mono" if fixed else "proportional", glyphs


def inspect_face(font, container):
    if font["head"].magicNumber != 0x5F0F3CF5:
        raise TTLibError("Invalid head")
    ranges, cmap, gids = inspect_unicode(font, SAMPLE)
    table = read_table(font, "name", set())
    names = face_names(table, set())
    os2 = read_table(font, "OS/2", set())
    variant = variant_evidence(font["head"], os2, read_table(font, "post", set()))
    kind = outline_type(font)
    font_class, decorative = classify(variant)
    height = (os2.usWinAscent + os2.usWinDescent) if os2 else 0
    upem = font["head"].unitsPerEm
    pitch = glyphs = None
    if ranges is None:
        status = "unknown_native_coverage"
    elif "fvar" in font or kind == "cff2":
        status = "variable_outline"
    elif kind not in {"glyf", "cff"} or any(
        tag in font for tag in COLOR_TABLES if tag not in {"EBDT", "EBLC"}
    ):
        status = "unsupported_outline"
    elif variant["weight"] is None or variant["italic"] is None:
        status = "unknown_variant"
    elif not 16 <= upem <= 16384 or not upem // 4 <= height <= 5 * upem:
        status = "missing_ass_win_metrics"
    else:
        try:
            status, pitch, glyphs = primitives(
                font, kind, height, ranges, gids, variant
            )
        except FONT_ERRORS:
            status = "unreadable_outline_profile"
    return {
        "aliases": sorted(
            {
                alias_key(n)
                for field in ("family", "full", "postscript")
                for n in names[field]
            }
            - {""}
        ),
        "family": primary_family(table, names),
        "postscript": names["postscript"],
        "weight": variant["weight"],
        "italic": variant["italic"],
        "class": font_class,
        "decorative": decorative,
        "pitch": pitch,
        "glyphs": glyphs,
        "profile_status": status,
        "cmap_status": cmap["status"],
        "ranges": ranges,
        "container": container,
    }


def read_font(source):
    if isinstance(source, bytes):
        data = source
    else:
        with Path(source).open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Input exceeds the 64 MiB container limit")
    return data


@dataclass(frozen=True)
class FontAnalysis:
    sha256: str
    faces: dict[str, dict]
    errors: tuple[tuple[int | None, str], ...]
    raster: "RasterProfile | None" = None


def analyze_font(
    source: bytes | str | Path,
    *,
    face_index: int | None = None,
    raster: "RasterRequest | None" = None,
) -> FontAnalysis:
    """Measure exact members and optionally run the calibrated ASS probes."""
    data = read_font(source)
    result = Inspection()
    count, offsets = identify(data, result)
    if face_index is not None and (
        type(face_index) is not int or not 0 <= face_index < count
    ):
        raise ValueError("Font member index is outside the payload")
    indices = range(count) if face_index is None else (face_index,)
    faces = {}
    for index in indices:
        try:
            if (
                offsets is not None
                and not 12 + 4 * count <= offsets[index] <= len(data) - 12
            ):
                raise TTLibError("Collection face directory is outside the input")
            with TTFont(BytesIO(data), fontNumber=index, lazy=True) as font:
                faces[str(index)] = inspect_face(font, result.format)
        except FONT_ERRORS as error:
            result.details.append((index, f"{type(error).__name__}: {error}"))
    digest = hashlib.sha256(data).hexdigest()
    measured_raster = None
    if raster is not None and not result.details:
        if len(faces) != 1:
            raise ValueError("Select one collection member for an ASS raster probe")
        member, row = next(iter(faces.items()))
        measured_raster = raster.measure(data, f"{digest}:{member}", row)
    return FontAnalysis(digest, faces, tuple(result.details), measured_raster)


def inspect_payload(source):
    try:
        data = verified_bytes(source)
    except FONT_ERRORS + (OSError,) as error:
        return None, [(None, f"{type(error).__name__}: {error}")]
    # CLI workers are isolated processes. Leave application logging alone.
    logger = logging.getLogger("fontTools")
    was_propagating = logger.propagate
    handler = logging.NullHandler()
    logger.addHandler(handler)
    logger.propagate = False
    try:
        analysis = analyze_font(data)
    except FONT_ERRORS as error:
        return None, [(None, f"{type(error).__name__}: {error}")]
    finally:
        logger.removeHandler(handler)
        logger.propagate = was_propagating
    return (
        {"size": source.size, "faces": analysis.faces} if not analysis.errors else None,
        analysis.errors,
    )
