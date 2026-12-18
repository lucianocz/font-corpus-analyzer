"""FontTools evidence for one exact default-state face."""

from dataclasses import dataclass
from math import isclose, isfinite
from struct import error as StructError
from unicodedata import normalize

from fontTools.ttLib import TTLibError

from font_policy import COVERAGE_PROFILE, GROUPS, PREFERRED, REQUIRED, SAMPLES
from ink_metrics import measure, rounded, stats
from native_cmap import lookup

FONT_ERRORS = (
    TTLibError,
    StructError,
    ArithmeticError,
    AssertionError,
    AttributeError,
    IndexError,
    KeyError,
    NotImplementedError,
    RecursionError,
    TypeError,
    ValueError,
)
REPRESENTATIVES = "xH"
STROKE_HORIZONTAL = "HInoO"
STROKE_VERTICAL = "oO"
SAMPLE_CHARACTERS = set(
    "".join(GROUPS.values())
    + "".join(SAMPLES.values())
    + REPRESENTATIVES
    + STROKE_HORIZONTAL
)
SAMPLE_CHARACTERS.update(normalize("NFD", REQUIRED + PREFERRED))
NAME_IDS = {
    "family": (1, 16, 21),
    "subfamily": (2, 17, 22),
    "full": (4,),
    "postscript": (6,),
    "version": (5,),
}
PANOSE_FIELDS = (
    "bFamilyType",
    "bSerifStyle",
    "bWeight",
    "bProportion",
    "bContrast",
    "bStrokeVariation",
    "bArmStyle",
    "bLetterForm",
    "bMidline",
    "bXHeight",
)
COLOR_TABLES = ("COLR", "SVG ", "CBDT", "CBLC", "sbix", "EBDT", "EBLC")


def read_table(font, tag, issues):
    try:
        if tag in font:
            return font[tag]
        issues.add(f"{tag.strip()}:missing")
    except FONT_ERRORS:
        issues.add(f"{tag.strip()}:unreadable")
    return None


def safe_name(value):
    value = normalize("NFC", value.strip())
    if (
        0 < len(value) <= 128
        and value.isprintable()
        and "/" not in value
        and "\\" not in value
    ):
        return value
    return None


def face_names(table, issues):
    names = {key: set() for key in NAME_IDS}
    if table is not None:
        for record in table.names:
            for key, ids in NAME_IDS.items():
                if record.nameID in ids:
                    try:
                        name = safe_name(record.toUnicode())
                    except FONT_ERRORS + (UnicodeError,):
                        issues.add("name:undecodable_record")
                        continue
                    if name:
                        names[key].add(name)
                    else:
                        issues.add("name:filtered_record")
    if not names["family"] or not (names["full"] or names["postscript"]):
        issues.add("name:incomplete_identity")
    return {
        key: sorted(values, key=lambda value: (value.casefold(), value))
        for key, values in names.items()
    }


def outline_type(font):
    for tag, kind in (("CFF2", "cff2"), ("CFF ", "cff"), ("glyf", "glyf")):
        if tag in font:
            return kind
    return "unknown"


def glyph_order(font, post, count, kind):
    if kind in {"cff", "cff2"}:
        order = font.getGlyphOrder()
    elif post is not None:
        order = post.getGlyphOrder()
        if order is None:
            # post format 3 has no names. GID labels avoid expanding the cmap
            # or allowing inferred labels to act as native aliases.
            order = [".notdef", *(f"gid{index}" for index in range(1, count))]
        font.setGlyphOrder(order)
    else:
        raise ValueError("Glyph names unavailable")
    if len(order) != count or len(set(order)) != count:
        raise ValueError("Invalid glyph order")
    return order


def coverage(font, head, post, count, kind):
    if head.flags & (1 << 14):
        cmap = {"status": "last_resort"}
        native = None
    else:
        try:
            if "cmap" not in font:
                cmap, native = {"status": "missing"}, None
            else:
                ids, cmap = lookup(font.getTableData("cmap"), SAMPLE_CHARACTERS)
                native = None
                if ids is not None:
                    order = glyph_order(font, post, count, kind)
                    originals = getattr(post, "mapping", {})
                    native = {
                        chr(point): order[gid]
                        for point, gid in ids.items()
                        if 0 < gid < count
                        and originals.get(order[gid], order[gid]) != ".notdef"
                    }
        except FONT_ERRORS as error:
            cmap, native = (
                {"status": "unreadable", "error_type": type(error).__name__},
                None,
            )

    if native is None:
        return native, {
            "profile": COVERAGE_PROFILE["profile"],
            "status": "unknown",
            "cmap": cmap,
            "compatible": None,
            "missing_required": None,
            "missing_preferred": None,
            "decomposed_only": None,
        }
    required = "".join(character for character in REQUIRED if character not in native)
    preferred = "".join(character for character in PREFERRED if character not in native)
    decomposed = "".join(
        character
        for character in sorted(required + preferred)
        if all(part in native for part in normalize("NFD", character))
    )
    return native, {
        "profile": COVERAGE_PROFILE["profile"],
        "status": "incomplete" if required or preferred else "complete",
        "cmap": cmap,
        "compatible": not required,
        "missing_required": required,
        "missing_preferred": preferred,
        "decomposed_only": decomposed,
    }


def variation_details(font, kind, issues):
    info = {
        "is_variable": "fvar" in font or kind == "cff2",
        "axes": None,
        "named_instance_count": None,
    }
    if "fvar" in font:
        fvar = read_table(font, "fvar", issues)
        if fvar is not None:
            info["axes"] = [
                {
                    "tag": axis.axisTag,
                    "min": axis.minValue,
                    "default": axis.defaultValue,
                    "max": axis.maxValue,
                }
                for axis in sorted(fvar.axes, key=lambda axis: axis.axisTag)
            ]
            info["named_instance_count"] = len(fvar.instances)
    elif kind == "cff2":
        issues.add("fvar:missing")
    return info


def table_fields(table, mapping):
    return {key: getattr(table, field, None) for key, field in mapping.items()}


def variant_evidence(head, os2, post):
    selection = getattr(os2, "fsSelection", None)
    weight = getattr(os2, "usWeightClass", None)
    width = getattr(os2, "usWidthClass", None)
    angle = getattr(post, "italicAngle", None)
    panose = getattr(os2, "panose", None)
    family_class = getattr(os2, "sFamilyClass", None)
    return {
        "weight": weight if weight is not None and 1 <= weight <= 1000 else None,
        "width_class": width if width is not None and 1 <= width <= 9 else None,
        "italic": bool((selection or 0) & 0x201 or head.macStyle & 2)
        if selection is not None or head.macStyle & 2
        else None,
        "italic_angle_degrees": angle
        if angle is not None and isfinite(angle) and abs(angle) < 90
        else None,
        "declared_fixed_pitch": bool(post.isFixedPitch) if post is not None else None,
        "ibm_family_class": family_class or None,
        "panose": table_fields(panose, {field: field for field in PANOSE_FIELDS})
        if panose is not None
        else None,
    }


def header_metrics(head, os2, hhea):
    selection = getattr(os2, "fsSelection", None)
    return {
        "font_revision": head.fontRevision,
        "head_flags": head.flags,
        "mac_style": head.macStyle,
        "os2": table_fields(
            os2,
            {
                "version": "version",
                "fs_selection": "fsSelection",
                "fs_type": "fsType",
                "average_advance": "xAvgCharWidth",
                "typo_ascender": "sTypoAscender",
                "typo_descender": "sTypoDescender",
                "typo_line_gap": "sTypoLineGap",
                "win_ascent": "usWinAscent",
                "win_descent": "usWinDescent",
                "declared_x_height": "sxHeight",
                "declared_cap_height": "sCapHeight",
            },
        ),
        "use_typo_metrics": bool(selection & 0x80) if selection is not None else None,
        "hhea": table_fields(
            hhea,
            {
                "ascender": "ascent",
                "descender": "descent",
                "line_gap": "lineGap",
                "advance_width_max": "advanceWidthMax",
                "caret_slope_rise": "caretSlopeRise",
                "caret_slope_run": "caretSlopeRun",
                "caret_offset": "caretOffset",
            },
        ),
    }


def default_glyphset(font, kind, upem, issues):
    if kind == "cff2":
        issues.add("ink:cff2_unsupported")
        return None
    if kind not in {"glyf", "cff"}:
        issues.add("ink:no_supported_vector_outlines")
        return None
    try:
        if kind == "cff":
            top = font["CFF "].cff.topDictIndex[0]
            standard = (1 / upem, 0, 0, 1 / upem, 0, 0)
            matrix_matches = all(
                isclose(value, expected, abs_tol=1e-10, rel_tol=1e-9)
                for value, expected in zip(top.FontMatrix, standard, strict=True)
            )
            if hasattr(top, "FDArray") or not matrix_matches:
                issues.add("ink:cff_cid_or_nonstandard_matrix")
                return None
        return font.getGlyphSet()
    except FONT_ERRORS:
        issues.add("ink:glyphset_unreadable")
        return None


@dataclass(frozen=True)
class Glyph:
    advance: float | None
    bounds: tuple | None
    area: float | None
    strokes: dict
    ink_status: str


def glyph_probe(glyphset, name, advance, upem, want_horizontal, want_vertical):
    if glyphset is None:
        return Glyph(advance, None, None, {}, "unavailable")
    try:
        bounds, area, strokes = measure(glyphset, name, want_horizontal, want_vertical)
        if bounds is None:
            return Glyph(advance, None, None, {}, "empty")
        return Glyph(
            advance,
            tuple(value / upem for value in bounds),
            None if area is None else area / upem**2,
            {
                direction: [value / upem for value in widths]
                for direction, widths in strokes.items()
            },
            "measured",
        )
    except FONT_ERRORS:
        return Glyph(advance, None, None, {}, "unreadable")


def measure_characters(font, native, kind, upem, issues):
    if native is None or upem is None:
        issues.add("ink:no_native_map_or_upem")
        return None
    hmtx = read_table(font, "hmtx", issues)
    glyphset = default_glyphset(font, kind, upem, issues)
    horizontal_names = {
        native[character] for character in STROKE_HORIZONTAL if character in native
    }
    vertical_names = {
        native[character] for character in STROKE_VERTICAL if character in native
    }
    by_name = {}
    for name in sorted(set(native.values())):
        declared = hmtx.metrics.get(name) if hmtx is not None else None
        advance = (
            declared[0] / upem
            if declared is not None
            and isinstance(declared[0], int)
            and declared[0] >= 0
            else None
        )
        by_name[name] = glyph_probe(
            glyphset,
            name,
            advance,
            upem,
            name in horizontal_names,
            name in vertical_names,
        )
    statuses = {probe.ink_status for probe in by_name.values()}
    if "unreadable" in statuses:
        issues.add("ink:some_glyphs_unreadable")
    return {character: by_name[name] for character, name in native.items()}


def group_geometry(probes, characters):
    if probes is None:
        return None
    glyphs = [probes[character] for character in characters if character in probes]
    ink = [probe.bounds for probe in glyphs if probe.bounds is not None]
    areas = [probe.area for probe in glyphs if probe.area is not None]
    densities = [
        probe.area / ((right - left) * (top - bottom))
        for probe in glyphs
        if probe.area is not None
        for left, bottom, right, top in (probe.bounds,)
    ]
    return {
        "native_count": len(glyphs),
        "empty_outline_count": sum(probe.ink_status == "empty" for probe in glyphs),
        "unmeasured_outline_count": sum(
            probe.ink_status in {"unavailable", "unreadable"} for probe in glyphs
        ),
        "advance_em": stats(
            probe.advance for probe in glyphs if probe.advance is not None
        ),
        "ink_width_em": stats(right - left for left, _, right, _ in ink),
        "ink_height_em": stats(top - bottom for _, bottom, _, top in ink),
        "ink_top_em": stats(top for _, _, _, top in ink),
        "ink_bottom_em": stats(bottom for _, bottom, _, _ in ink),
        "signed_area_magnitude_em2": stats(areas),
        "signed_area_to_ink_box_ratio": stats(densities),
        "left_side_bearing_em": stats(
            probe.bounds[0]
            for probe in glyphs
            if probe.bounds is not None and probe.advance is not None
        ),
        "right_side_bearing_em": stats(
            probe.advance - probe.bounds[2]
            for probe in glyphs
            if probe.bounds is not None and probe.advance is not None
        ),
    }


def sample_geometry(probes, characters):
    if probes is None:
        return None
    missing = "".join(sorted(set(characters) - probes.keys()))
    if missing:
        return {
            "missing_native": missing,
            "advance_sum_em": None,
            "positioned_ink_box_em": None,
        }
    glyphs = [probes[character] for character in characters]
    if any(probe.advance is None for probe in glyphs):
        return {
            "missing_native": "",
            "advance_sum_em": None,
            "positioned_ink_box_em": None,
        }
    offset = 0.0
    boxes = []
    for probe in glyphs:
        if probe.bounds is not None:
            left, bottom, right, top = probe.bounds
            boxes.append((left + offset, bottom, right + offset, top))
        offset += probe.advance
    bounds = None
    if boxes and all(probe.ink_status in {"measured", "empty"} for probe in glyphs):
        left, bottom, right, top = zip(*boxes, strict=True)
        bounds = {
            "left": rounded(min(left)),
            "bottom": rounded(min(bottom)),
            "right": rounded(max(right)),
            "top": rounded(max(top)),
            "width": rounded(max(right) - min(left)),
            "height": rounded(max(top) - min(bottom)),
        }
    return {
        "missing_native": "",
        "advance_sum_em": rounded(offset),
        "positioned_ink_box_em": bounds,
    }


def heights(probes, os2, upem):
    heights = {}
    for label, character, field in (
        ("x_height", "x", "sxHeight"),
        ("cap_height", "H", "sCapHeight"),
    ):
        declared = getattr(os2, field, None)
        probe = probes.get(character) if probes is not None else None
        top = (
            probe.bounds[3] if probe is not None and probe.bounds is not None else None
        )
        heights[label] = {
            "representative": character,
            "declared_units": declared,
            "declared_em": rounded(declared / upem)
            if probe is not None and declared and 0 < declared <= 2 * upem
            else None,
            "measured_top_em": rounded(top)
            if top is not None and 0 < top <= 2
            else None,
            "measured_ink_height_em": rounded(probe.bounds[3] - probe.bounds[1])
            if probe is not None and probe.bounds is not None
            else None,
        }
    return heights


def fst_size_evidence(heights, probes):
    result = {}
    for label, evidence in heights.items():
        if evidence["declared_em"] is not None:
            result[label] = {"em": evidence["declared_em"], "source": "os2"}
        elif evidence["measured_top_em"] is not None:
            result[label] = {"em": evidence["measured_top_em"], "source": "outline"}
        else:
            result[label] = None

    reference = GROUPS["fst_width_reference"]
    advances = [
        probes[character].advance
        for character in reference
        if probes is not None and character in probes
    ]
    result["mean_hnx0_advance_em"] = (
        rounded(sum(advances) / len(reference))
        if len(advances) == len(reference)
        and all(advance is not None and 0 < advance <= 4 for advance in advances)
        else None
    )
    return result


def stroke_evidence(probes):
    if probes is None:
        return None
    return {
        character: {
            direction: stats(widths)
            for direction, widths in probes[character].strokes.items()
        }
        for character in STROKE_HORIZONTAL
        if character in probes
    }


def contrast_evidence(strokes):
    if strokes is None:
        return None
    contrast = {}
    for character in STROKE_VERTICAL:
        runs = strokes.get(character, {})
        horizontal, vertical = runs.get("horizontal"), runs.get("vertical")
        if horizontal and vertical and horizontal["median"] and vertical["median"]:
            contrast[character] = rounded(horizontal["median"] / vertical["median"])
    return contrast


def spacing_evidence(probes):
    if probes is None:
        return None
    advances = [
        probes[char].advance if char in probes else None
        for char in REQUIRED
        if char != " "
    ]
    space = probes.get(" ")
    digits = [
        probes[char].advance if char in probes else None for char in GROUPS["digits"]
    ]
    return {
        "space_advance_em": rounded(space.advance)
        if space and space.advance is not None
        else None,
        "equal_advances_required_non_space": len(set(advances)) == 1
        if None not in advances
        else None,
        "equal_digit_advances": len(set(digits)) == 1 if None not in digits else None,
    }


def inspect_face(font, digest, index):
    issues = set()
    head = font["head"]
    count = font["maxp"].numGlyphs
    if head.magicNumber != 0x5F0F3CF5 or not 1 <= count <= 65535:
        raise ValueError("Invalid head or maxp")
    upem = head.unitsPerEm if 16 <= head.unitsPerEm <= 16384 else None
    if upem is None:
        issues.add("head:invalid_units_per_em")
    os2 = read_table(font, "OS/2", issues)
    hhea = read_table(font, "hhea", issues)
    post = read_table(font, "post", issues)
    names = face_names(read_table(font, "name", issues), issues)
    kind = outline_type(font)
    native, coverage_info = coverage(font, head, post, count, kind)
    probes = measure_characters(font, native, kind, upem, issues)
    variation = variation_details(font, kind, issues)
    strokes = stroke_evidence(probes)
    height_evidence = heights(probes, os2, upem)
    return {
        "sha256": digest,
        "face_index": index,
        "names": names,
        "outline_format": kind,
        "variant": variant_evidence(head, os2, post),
        "variation": variation,
        "glyph_count": count,
        "units_per_em": upem,
        "color_or_bitmap_tables": [tag.strip() for tag in COLOR_TABLES if tag in font],
        "coverage": coverage_info,
        "declared": header_metrics(head, os2, hhea),
        "heights": height_evidence,
        "fst_size_evidence": fst_size_evidence(height_evidence, probes),
        "groups": {name: group_geometry(probes, text) for name, text in GROUPS.items()},
        "samples": {
            name: sample_geometry(probes, text) for name, text in SAMPLES.items()
        },
        "spacing": spacing_evidence(probes),
        "stroke_fill_runs_em": strokes,
        "round_horizontal_to_vertical_ink_run_ratio": contrast_evidence(strokes),
        "issues": sorted(issues),
    }
