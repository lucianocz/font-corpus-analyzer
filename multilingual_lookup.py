# SPDX-License-Identifier: AGPL-3.0-only
"""Load and resolve exact-face recommendations for static Latin ASS styles."""

import gzip
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from runtime_lookup import (
    FACE_KEY,
    MAX_JSON,
    SHA256,
    _check,
    _unique_pairs,
    alias_candidates,
    alias_key,
    applied_size,
    build_indexes,
)
from unicode_repertoire import (
    ASCII_SUPPORT,
    CLDR_REVISION,
    PROFILES,
    REPERTOIRE_VERSION,
    missing,
    resolve_locale,
)

SCHEMA_VERSION = 3
POLICY_ID = "latin-static-outline-width-first-2"
POLICY_SHA256 = "6b610d77b7ac8b806d74baf381da79e9dee897c46e5a00134a956b51e91864f4"
REPRESENTATIVE_SIZES = (24, 36, 48)
MIN_RATIO, MAX_RATIO, RATIO_STEP = 650, 1650, 5
PRESERVE, REPLACE, UNRESOLVED = "preserve", "replace", "unresolved"
RENDERER_IMAGE = (
    "sha256:ebbe18b02b0100316253a6821949a78f863f834fc5edf98a87477c1a70ec2194"
)
HISTORICAL_RECEIPT = "02dc8bd9d111792b33242462339a03353306d068de1a0a43c22cc244cd53c2d3"
# Bind each compact receipt projection to the original exact source identity,
# including in catalogs generated from only a subset of the historical inputs.
HISTORICAL_ROWS = {
    "214c2bbd6f7d1a9787413a01dccdf6134fd1ed7934e425d07c2ad32b1568979a:0": "58555ec097496bb3a1cc4aa8953ead48f3d780c6d31e21bf07a304b6ca59cded",
    "3b183ecf4d15326c564a74503ce295fca3f67bf2e4cf18c727440f3b3cce6741:0": "06ba68ed8866630872170715ec34e5f54e0c2de8ccfdba3e088e00737276fff1",
    "45cae0e212fe851264aaedcc1502a46b5869d20c39bcffb7fd204789c5a291ea:0": "92d0b622e3275b47b964ab534845885b1d48d72c8981741dddd20fe037eeabd5",
    "535ca8337a2dfb0a663fa8c3700db01df1b4c54e0e8a7aa7d1ebfce167788d6c:0": "58657e3938262537cf121c09104bc00b27a58c6bcd4263d469bfe847044724b6",
    "9cadcd0ab3d549446b51001d9896773d87ad012d93d842532f321eca514bffd8:0": "ebae8785e18228b3a07d648ed1f3e36cdc37f50fd6a9d44851ec40d2b5f378a0",
    "9d58847eda4278362b4f558a13b83597225c5d2850b3c5f1f4a398a9424b45c7:0": "f34bd4d418adca8af164a161b5d7d5f9d346800f5f4cb72ab501134dc3f99ba1",
    "cb2558d77e20d71e15feb17151bfeba603b98b77c55e590e640ada9fce9bdd11:0": "284a87e59630a4eac4e201465e915715c14d275fe3061d21b9dea4b082882bc8",
    "e3a88a18c85bfa8c08577abb07e3d490e9264fc09c3c690c6de382c8628901ff:0": "abf815c1adc546e7420d79fde9c58dd4f49809354dc2c748acbaafa47a337fcd",
    "fc72bf855e084b79d11d022648f0b25d05afea053c22431c6792c69049549ca5:0": "e58a0f4d478b5e1c232d929fc8dd1cbbd02377b94a9788662367701988ddea95",
}
DISPOSITIONS = {
    "frozen_row_independently_clear",
    "recovery_independently_clear",
    "owner_readability_exception",
}
LATIN_COMMON = set("".join(p["required"] + p["preferred"] for p in PROFILES.values()))


def digest_json(value):
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


def unresolved(reason, **details):
    return dict(
        details,
        status=UNRESOLVED,
        reason=reason,
        action="leave_authored_style_for_manual_review",
        manual_layout_review=True,
    )


def valid_identity(key):
    return (
        isinstance(key, str)
        and FACE_KEY.fullmatch(key)
        and int(key.rsplit(":", 1)[1]) < 1024
    )


def valid_ass_name(name):
    return (
        isinstance(name, str)
        and name.isprintable()
        and all(c not in name for c in ",{}\\")
    )


def validate_face(row, coverage):
    _check(
        set(row) >= {"metrics", "profile_status", "pitch"}
        and row["pitch"] in (None, "mono", "proportional")
        and isinstance(row["profile_status"], str)
        and (
            row["metrics"] is None
            or len(row["metrics"]) == 5
            and all(type(value) is int and value > 0 for value in row["metrics"])
        ),
        "portable fallback metrics",
    )
    _check(
        row["weight"] is None
        or type(row["weight"]) is int
        and 1 <= row["weight"] <= 1000,
        "face weight",
    )
    _check(row["italic"] is None or type(row["italic"]) is bool, "face slant")
    _check(
        row["aliases"] == sorted(set(row["aliases"]))
        and all(a and a == alias_key(a) for a in row["aliases"]),
        "face aliases",
    )
    _check(
        (row["coverage"] is None and row["cmap_status"] != "eligible")
        or (row["coverage"] in coverage and row["cmap_status"] == "eligible"),
        "face coverage reference",
    )


def validate_ranges(coverage):
    for key, ranges in coverage.items():
        previous = -2
        for start, end in ranges:
            _check(
                type(start) is int
                and type(end) is int
                and previous + 1 < start <= end <= 0x10FFFF
                and (end < 0xD800 or 0xDFFF < start)
                and (end < 0xFDD0 or 0xFDEF < start)
                and start >> 16 == end >> 16
                and (end & 0xFFFF) < 0xFFFE,
                "Unicode scalar range",
            )
            previous = end
        _check(key == digest_json(ranges), "coverage range digest")


def validate_exact(row, exact, targets, coverage):
    target = targets[exact["target"]]
    _check(
        exact["disposition"] in DISPOSITIONS
        and exact["target_weight"] == target["weight"]
        and row["weight"] == exact["source_weight"]
        and type(exact["italic"]) is bool
        and row["italic"] is target["italic"] is exact["italic"]
        and valid_ass_name(exact["target_family"])
        and alias_key(exact["target_family"]) in target["aliases"]
        and exact["target_postscript"] in target["postscript"]
        and exact["target"] in exact["peers"]
        and exact["inline_b"] == target["weight"]
        and exact["inline_i"] == int(target["italic"])
        and exact["target_italic"] == -int(target["italic"])
        and all(
            type(exact[k]) is int and exact[k] in (0, -1)
            for k in ("target_bold", "source_style_bold")
        )
        and type(exact["ratio_milli"]) is int
        and MIN_RATIO <= exact["ratio_milli"] <= MAX_RATIO
        and exact["small_ass_size"]
        == applied_size(REPRESENTATIVE_SIZES[0], exact["ratio_milli"])
        and target["coverage"] is not None
        and not missing(coverage[target["coverage"]], PROFILES["cs"]["required"]),
        "exact historical selection",
    )
    if exact["disposition"] == "owner_readability_exception":
        _check(
            exact["independent_readability"]["czech-small"] == "marginal",
            "owner exception grade",
        )


SOURCE_FIELDS = {
    "aliases",
    "weight",
    "italic",
    "pitch",
    "cmap_status",
    "profile_status",
    "coverage",
    "metrics",
    "decisions",
    "pairs",
}
TARGET_FIELDS = (SOURCE_FIELDS - {"decisions", "pairs"}) | {
    "face",
    "family",
    "postscript",
    "rankable",
}
CATALOG_FIELDS = {
    "schema_version",
    "policy",
    "policy_sha256",
    "target_set_sha256",
    "historical_receipt_sha256",
    "non_text_evidence",
    "renderer",
    "repertoire",
    "coverage",
    "sources",
    "targets",
    "aliases",
    "variants",
    "counts",
}


def validate_source(source, key, targets, exact_targets, coverage, non_text, native):
    _check(
        set(source) in (SOURCE_FIELDS, SOURCE_FIELDS | {"exact_czech"}),
        "source fields",
    )
    validate_face(source, coverage)
    _check(
        (source["profile_status"] == "non_text_glyphs_observed") == (key in non_text),
        "non-text source disposition",
    )
    exact = source.get("exact_czech")
    if "exact_czech" in source:
        _check(digest_json(exact) == HISTORICAL_ROWS.get(key), "receipt row identity")
        validate_exact(source, exact, exact_targets, coverage)

    pairs = source["pairs"]
    previous = (-1, -1)
    for reference, ratio in pairs:
        _check(
            type(reference) is int
            and type(ratio) is int
            and 0 <= reference < len(targets)
            and MIN_RATIO <= ratio <= MAX_RATIO
            and ratio % RATIO_STEP == 0
            and previous < (reference, ratio),
            "replacement pair identity or bounds",
        )
        previous = reference, ratio
    decisions = source["decisions"]
    _check(decisions.keys() == PROFILES.keys(), "source repertoire decisions")
    used = set()
    for language, decision in decisions.items():
        status, *detail = decision
        source_native = source["coverage"] in native[language]
        if status == PRESERVE:
            _check(source_native and not detail, "native preservation")
        elif status == UNRESOLVED:
            expected = unresolved_reason(source)
            if expected == "no_suitable_typographic_candidate":
                _check(
                    not source_native
                    and detail
                    in (
                        [expected],
                        ["no_repertoire_compatible_candidate"],
                    ),
                    "unresolved candidate evidence",
                )
            else:
                _check(
                    (not source_native or key in non_text) and detail == [expected],
                    "unresolved evidence",
                )
        else:
            _check(
                status == REPLACE
                and not source_native
                and len(detail) == 1
                and type(detail[0]) is int
                and 0 <= detail[0] < len(pairs),
                "replacement decision",
            )
            used.add(detail[0])
            reference, ratio = pairs[detail[0]]
            target = targets[reference]
            bound = language == "cs" and exact is not None
            _check(
                target["coverage"] in native[language]
                and source["coverage"] is not None
                and key not in non_text
                and target["face"] not in non_text
                and target["face"] != key
                and (
                    bound
                    and (target["face"], ratio)
                    == (exact["target"], exact["ratio_milli"])
                    or not bound
                    and target["rankable"]
                    and target["italic"] is source["italic"]
                    and target["pitch"] == source["pitch"]
                    and alias_key(target["family"]) not in source["aliases"]
                    and source["profile_status"] == "profiled"
                    and source["metrics"] is not None
                ),
                "replacement exact metadata or coverage",
            )
    _check(used == set(range(len(pairs))), "unreferenced replacement pair")
    _check(exact is None or decisions["cs"][0] == REPLACE, "unused historical receipt")


def validate(data):
    """Check all face, coverage and decision references before use."""
    try:
        _check(
            type(data["schema_version"]) is int
            and data["schema_version"] == SCHEMA_VERSION,
            "schema version",
        )
        _check(data.keys() == CATALOG_FIELDS, "catalog fields")
        _check(
            data["repertoire"]
            == {
                "version": REPERTOIRE_VERSION,
                "cldr_revision": CLDR_REVISION,
                "profiles": PROFILES,
            },
            "repertoire version or content",
        )
        _check(
            data["policy"]["id"] == POLICY_ID
            and data["policy"]["script"] == "Latn"
            and data["policy"]["base_sizes"] == list(REPRESENTATIVE_SIZES)
            and data["policy"]["ratio"] == [MIN_RATIO, MAX_RATIO, RATIO_STEP]
            and data["policy_sha256"] == digest_json(data["policy"]) == POLICY_SHA256,
            "policy",
        )
        _check(
            data["renderer"]["image_id"] == RENDERER_IMAGE
            and data["renderer"]["canvas"] == [960, 540],
            "renderer",
        )
        _check(
            data["historical_receipt_sha256"] == HISTORICAL_RECEIPT,
            "historical receipt ID",
        )
        coverage, targets, sources = data["coverage"], data["targets"], data["sources"]
        validate_ranges(coverage)
        exact_targets = {}
        non_text = data["non_text_evidence"]
        _check(
            all(
                valid_identity(key)
                and witness["reason"] == "non_text_glyphs_observed"
                and SHA256.fullmatch(witness["source_frame_sha256"])
                for key, witness in non_text.items()
            ),
            "non-text evidence",
        )
        for target in targets:
            key = target["face"]
            _check(valid_identity(key) and key not in exact_targets, "target identity")
            exact_targets[key] = target
            _check(set(target) == TARGET_FIELDS, "target fields")
            validate_face(target, coverage)
            _check(type(target["rankable"]) is bool, "target eligibility")
            _check(
                isinstance(target["postscript"], list)
                and all(
                    isinstance(name, str) and name.isprintable()
                    for name in target["postscript"]
                ),
                "target PostScript names",
            )
            if target["rankable"]:
                _check(
                    key not in non_text
                    and target["coverage"] is not None
                    and target["pitch"] in ("mono", "proportional")
                    and target["metrics"] is not None
                    and target["profile_status"] == "profiled"
                    and valid_ass_name(target["family"])
                    and alias_key(target["family"]) in target["aliases"]
                    and bool(target["postscript"])
                    and target["weight"] not in (0, 1, None)
                    and type(target["italic"]) is bool,
                    "rankable target metadata",
                )
        _check(list(exact_targets) == sorted(exact_targets), "target order")
        _check(
            data["target_set_sha256"]
            == digest_json(sorted({key.split(":")[0] for key in exact_targets})),
            "target input identity",
        )
        native = {
            language: {
                ref
                for ref, ranges in coverage.items()
                if not missing(ranges, profile["required"])
            }
            for language, profile in PROFILES.items()
        }
        for key, source in sources.items():
            _check(valid_identity(key), "source identity")
            validate_source(
                source, key, targets, exact_targets, coverage, non_text, native
            )
        _check(
            build_indexes(sources) == (data["aliases"], data["variants"]),
            "name indexes",
        )
    except (AttributeError, IndexError, KeyError, TypeError) as error:
        raise ValueError(f"Invalid multilingual lookup structure: {error}") from error


def load_lookup(path):
    with gzip.open(Path(path), "rb") as stream:
        raw = stream.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError("Runtime lookup exceeds the decoded size limit")
    data = json.loads(raw, object_pairs_hook=_unique_pairs)
    validate(data)
    return data


def coverage_status(data, face, locale, *, text=""):
    """Describe native coverage independently from typography."""
    language, reason = resolve_locale(locale)
    if reason:
        return {"compatible": None, "reason": reason}
    row = data["sources"].get(face)
    if row is None:
        row = next(
            (target for target in data["targets"] if target["face"] == face), None
        )
    if row is None or row["coverage"] is None:
        return {
            "compatible": None,
            "reason": "unknown_face" if row is None else "unknown_native_coverage",
        }
    return dict(
        compare_repertoire(data["coverage"][row["coverage"]], language, text),
        known_non_text=face in data["non_text_evidence"],
    )


def compare_repertoire(ranges, language, text=""):
    profile = PROFILES[language]
    required = missing(ranges, profile["required"])
    return {
        "compatible": not required,
        "missing_required": required,
        "missing_preferred": missing(ranges, profile["preferred"]),
        "missing_text": missing(ranges, text),
    }


def only_support_characters(characters):
    return bool(characters) and set(characters) <= set(ASCII_SUPPORT)


def unresolved_reason(source):
    if source["profile_status"] == "non_text_glyphs_observed":
        return "non_text_glyphs_observed"
    if source["coverage"] is None:
        return "unknown_native_coverage"
    if source["profile_status"] != "profiled":
        return source["profile_status"]
    return "no_suitable_typographic_candidate"


def proposal(target, ratio, exact):
    weight, italic = target["weight"], target["italic"]
    family = exact["target_family"] if exact else target["family"]
    style_bold = exact["target_bold"] if exact else -int(weight >= 600)
    return {
        "face": target["face"],
        "family": family,
        "postscript": [exact["target_postscript"]] if exact else target["postscript"],
        "ratio_milli": ratio,
        "style_bold_options": [style_bold] if exact else [style_bold, -1 - style_bold],
        "style_italic": -int(italic),
        "inline_b": weight,
        "inline_i": int(italic),
        "manual_layout_review": True,
    }


def recommendation(data, face, locale, *, available_faces=(), text="", size=None):
    """Look up one pair and check live face availability and literal coverage."""
    language, reason = resolve_locale(locale)
    if reason:
        return unresolved(reason)
    source = data["sources"].get(face)
    if source is None:
        return unresolved("unknown_face")
    coverage = data["coverage"]
    result, check = assess_source(
        coverage.get(source["coverage"]),
        language,
        text,
        size,
        face in data["non_text_evidence"],
    )
    if result is not None:
        return result
    status, detail = source["decisions"][language]
    if status == UNRESOLVED:
        return unresolved(detail, coverage=check)

    reference, ratio = source["pairs"][detail]
    target = data["targets"][reference]
    if target["face"] not in available_faces:
        return unresolved(
            "selected_target_unavailable", coverage=check, target_face=target["face"]
        )
    target_ranges = coverage[target["coverage"]]
    missing_target = missing(target_ranges, PROFILES[language]["required"] + text)
    if missing_target:
        return unresolved(
            "selected_target_missing_native_coverage",
            coverage=check,
            target_face=target["face"],
            missing_target=missing_target,
        )
    exact = source.get("exact_czech") if language == "cs" else None
    return replacement(target, ratio, exact, size, check)


def assess_source(ranges, language, text, size, known_non_text):
    """Apply the cue and coverage rules shared by read and compute paths."""
    if ranges is None:
        reason = (
            "non_text_glyphs_observed" if known_non_text else "unknown_native_coverage"
        )
        return unresolved(reason), None
    check = compare_repertoire(ranges, language, text)
    check["known_non_text"] = known_non_text
    if known_non_text:
        return unresolved("non_text_glyphs_observed", coverage=check), check
    covered_support_gap = (
        text
        and not check["missing_text"]
        and only_support_characters(check["missing_required"])
    )
    if check["compatible"] or covered_support_gap:
        if check["missing_text"]:
            return unresolved(
                "native_repertoire_but_missing_text", coverage=check
            ), check
        return {
            "status": PRESERVE,
            "reason": "cue_covered_with_repertoire_support_gap"
            if covered_support_gap
            else "native_repertoire",
            "confidence": "native_coverage",
            "coverage": check,
        }, check
    if size is not None and (type(size) is not int or size < 1):
        return unresolved("invalid_authored_size", coverage=check), check
    if any(
        c not in LATIN_COMMON and not (c.isascii() and c.isprintable())
        for c in set(text)
    ):
        return unresolved("unqualified_text_profile", coverage=check), check
    return None, check


def replacement(target, ratio, exact, size, check):
    choice = proposal(target, ratio, exact)
    if exact:
        choice["fixture_receipt"] = exact
    if size is not None:
        choice["size"] = applied_size(size, ratio)
    return dict(
        choice,
        status=REPLACE,
        action="verify_renderer_before_applying",
        coverage=check,
        confidence="predicted",
    )


@dataclass(frozen=True)
class Selection:
    """One exact renderer observation after resolving an ASS font request."""

    provider: str
    mode: str
    family: str
    bold: int
    italic: int
    face: str
    synthetic_bold: bool
    synthetic_italic: bool
    latin_text: bool | None = None
    fallback_free: bool = False

    def unsynthesized(self):
        return self.synthetic_bold is False and self.synthetic_italic is False


def resolve_static(
    data,
    face,
    locale,
    *,
    size,
    provider,
    canvas,
    source_selection,
    target_selections,
    available_faces,
    historical_peers=(),
    text="",
):
    """Resolve the single available, native and observed replacement."""
    available = set(available_faces)
    choice = recommendation(
        data, face, locale, available_faces=available, text=text, size=size
    )
    if choice["status"] != REPLACE:
        return choice
    if type(size) is not int or size < 1:
        return unresolved("invalid_authored_size")
    return verify_replacement(
        choice,
        face,
        data["sources"][face],
        data["renderer"],
        size=size,
        provider=provider,
        canvas=canvas,
        source_selection=source_selection,
        target_selections=target_selections,
        available=available,
        historical_peers=historical_peers,
    )


def verify_replacement(
    choice,
    face,
    source,
    renderer,
    *,
    size,
    provider,
    canvas,
    source_selection,
    target_selections,
    available,
    historical_peers=(),
):
    if (
        not isinstance(source_selection, Selection)
        or source_selection.face != face
        or source_selection.provider != provider
        or source_selection.mode != "style"
        or not valid_ass_name(source_selection.family)
        or alias_key(source_selection.family) not in source["aliases"]
        or type(source_selection.bold) is not int
        or source_selection.bold not in (0, -1)
        or type(source["italic"]) is not bool
        or type(source_selection.italic) is not int
        or source_selection.italic != -int(source["italic"])
        or type(source_selection.synthetic_bold) is not bool
        or type(source_selection.synthetic_italic) is not bool
    ):
        return unresolved("unverified_source_selection")
    if provider != renderer["image_id"] or tuple(canvas or ()) != tuple(
        renderer["canvas"]
    ):
        return unresolved("unqualified_renderer_or_canvas")
    if not source_selection.unsynthesized():
        return unresolved("synthesized_source_style")
    if source_selection.latin_text is not True:
        reason = (
            "non_text_glyphs_observed"
            if source_selection.latin_text is False
            else "unverified_source_text_glyphs"
        )
        return unresolved(reason)
    exact = choice.get("fixture_receipt")
    if exact and source_selection.bold != exact["source_style_bold"]:
        return unresolved("historical_pair_source_style_mismatch")

    # Conflicting observations withhold the selector even when one matches.
    selectors = {}
    for selected in target_selections:
        if (
            isinstance(selected, Selection)
            and selected.provider == provider
            and valid_ass_name(selected.family)
            and type(selected.bold) is int
            and type(selected.italic) is int
        ):
            key = selected.mode, selected.family, selected.bold, selected.italic
            selectors.setdefault(key, set()).add(
                (
                    selected.face,
                    selected.unsynthesized(),
                    selected.latin_text is True,
                    selected.fallback_free is True,
                )
            )

    expected = {(choice["face"], True, True, True)}
    family = choice["family"]
    inline = ("inline", family, choice["inline_b"], choice["inline_i"])
    if selectors.get(inline) == expected:
        for bold in choice["style_bold_options"]:
            style = ("style", family, bold, choice["style_italic"])
            if selectors.get(style) == expected:
                return dict(
                    choice,
                    action="apply_verified_replacement",
                    style_bold=bold,
                    fixture_context_matches=bool(
                        exact
                        and set(historical_peers) == set(exact["peers"])
                        and set(exact["peers"]) <= available
                        and size
                        in (
                            REPRESENTATIVE_SIZES[:1]
                            if exact["disposition"] == "owner_readability_exception"
                            else REPRESENTATIVE_SIZES
                        )
                    ),
                )
    return unresolved("unverified_target_selectors", target_face=choice["face"])


__all__ = [
    "Selection",
    "alias_candidates",
    "coverage_status",
    "load_lookup",
    "recommendation",
    "resolve_static",
]
