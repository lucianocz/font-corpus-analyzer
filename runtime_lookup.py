# SPDX-License-Identifier: AGPL-3.0-only
"""Read an indexed Font Corpus Analyzer lookup without analysis dependencies."""

import gzip
import json
import re
from collections import defaultdict
from decimal import Decimal
from math import isfinite
from pathlib import Path
from unicodedata import normalize

SCHEMA_VERSION = 1
MAX_JSON = 64 * 1024 * 1024
FACE_KEY = re.compile(r"[0-9a-f]{64}:(?:0|[1-9][0-9]{0,3})")
SHA256 = re.compile(r"[0-9a-f]{64}")
STATUSES = ("preserve", "replace", "unresolved")
DISPOSITIONS = (
    "frozen_row_independently_clear",
    "recovery_independently_clear",
    "owner_readability_exception",
)
FALLBACK = {
    "status": "unresolved",
    "reason": "unknown_face",
    "action": "leave_authored_style_for_manual_review",
}


def alias_key(name):
    """Normalize spelling without removing punctuation or variant suffixes."""
    return " ".join(normalize("NFKC", normalize("NFKC", name).casefold()).split())


def variant_key(weight, italic):
    return f"{weight}:{int(italic)}"


def valid_size(size):
    return (
        type(size) is int
        and size > 0
        or (type(size) is float and isfinite(size) and size > 0)
    )


def applied_size(size, ratio_milli):
    if not valid_size(size) or type(ratio_milli) is not int or ratio_milli < 1:
        raise ValueError("positive finite ASS size and positive integer ratio required")
    # ASS sizes are decimal. Use the caller's float spelling before flooring.
    numerator, denominator = (
        (size, 1) if type(size) is int else Decimal(str(size)).as_integer_ratio()
    )
    return max(1, numerator * ratio_milli // (1000 * denominator))


def build_indexes(sources):
    aliases = defaultdict(list)
    variants = defaultdict(lambda: defaultdict(list))
    for key, row in sorted(sources.items()):
        for alias in row["aliases"]:
            aliases[alias].append(key)
            if row["weight"] is not None and row["italic"] is not None:
                variants[alias][variant_key(row["weight"], row["italic"])].append(key)
    return dict(aliases), {alias: dict(values) for alias, values in variants.items()}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _check(condition, detail):
    if not condition:
        raise ValueError(f"Invalid runtime lookup: {detail}")


def _check_selectors(row, target):
    _check(
        type(row["style_bold"]) is int
        and row["style_bold"] in (0, -1)
        and type(row["style_italic"]) is int
        and row["style_italic"] == -int(target["italic"])
        and type(row["inline_b"]) is int
        and row["inline_b"] == target["weight"]
        and type(row["inline_i"]) is int
        and row["inline_i"] == int(target["italic"])
        and row["postscript"] in target["postscript"]
        and alias_key(row["family"]) in target["aliases"],
        "target request",
    )


def validate(data):
    """Check version, exact-face records and referential integrity once on load."""
    try:
        _check(
            type(data["schema_version"]) is int
            and data["schema_version"] == SCHEMA_VERSION,
            "schema version",
        )
        _check(data["fallback"] == FALLBACK, "fallback")
        _check(data["scope"]["source_size_range"] == [24, 48], "authored size scope")
        _check(data["scope"]["kind"] == "static_ass", "request scope")
        _check(
            data["renderer"]["image_id"].startswith("sha256:")
            and SHA256.fullmatch(data["renderer"]["image_id"][7:]),
            "renderer image ID",
        )
        for field in ("policy_sha256", "target_set_sha256"):
            _check(SHA256.fullmatch(data[field]), field)
        targets, sources = data["targets"], data["sources"]
        for key, row in targets.items():
            _check(
                FACE_KEY.fullmatch(key) and row["native_czech"] is True,
                "target identity or coverage",
            )
            _check(
                type(row["italic"]) is bool
                and type(row["weight"]) is int
                and 1 <= row["weight"] <= 1000,
                "target variant",
            )
            _check(
                row["pitch"] in ("mono", "proportional", None)
                and row["class"] in ("serif", "sans", None),
                "target class",
            )
        for key, row in sources.items():
            _check(FACE_KEY.fullmatch(key), "source face key")
            _check(
                row["weight"] is None
                or type(row["weight"]) is int
                and 1 <= row["weight"] <= 1000,
                "source weight",
            )
            _check(row["italic"] is None or type(row["italic"]) is bool, "source slant")
            _check(
                row["aliases"] == sorted(set(row["aliases"]))
                and all(a and a == alias_key(a) for a in row["aliases"]),
                "source aliases",
            )
            _check(row["status"] in STATUSES, "face status")
            if row["status"] != "replace":
                _check("replacement" not in row, "unexpected replacement")
                continue
            choice = row["replacement"]
            target = targets[choice["face"]]
            peers = choice["peer_faces"]
            _check(
                row["weight"] is not None and row["italic"] is target["italic"],
                "replacement source variant",
            )
            _check(
                peers == sorted(set(peers))
                and choice["face"] in peers
                and set(peers) <= targets.keys(),
                "target peers",
            )
            _check(
                type(choice["ratio_milli"]) is int
                and 650 <= choice["ratio_milli"] <= 1650,
                "size ratio",
            )
            _check(row["evidence"] in DISPOSITIONS, "replacement evidence")
            _check(
                choice["small_ass_size"] == applied_size(24, choice["ratio_milli"]),
                "small ASS size",
            )
            _check(
                type(choice["source_style_bold"]) is int
                and choice["source_style_bold"] in (0, -1),
                "source style Bold",
            )
            _check_selectors(choice, target)
        aliases, variants = build_indexes(sources)
        _check(
            data["aliases"] == aliases and data["variants"] == variants, "name indexes"
        )
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"Invalid runtime lookup structure: {error}") from error


def load_lookup(path):
    with gzip.open(Path(path), "rb") as stream:
        raw = stream.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError("Runtime lookup exceeds the decoded size limit")
    data = json.loads(raw, object_pairs_hook=_unique_pairs)
    validate(data)
    return data


def alias_candidates(data, name, *, weight=None, italic=None):
    """Return possible identities. A name match alone never authorizes a decision."""
    alias = alias_key(name)
    if type(weight) is int and type(italic) is bool:
        return tuple(
            data["variants"].get(alias, {}).get(variant_key(weight, italic), ())
        )
    return tuple(data["aliases"].get(alias, ()))


def resolve_static(
    data,
    face,
    *,
    weight=None,
    italic=None,
    size=None,
    style_bold=None,
    style_italic=None,
    renderer_id=None,
    canvas=None,
    peer_faces=(),
):
    """Resolve a verified source face for a static ASS style.

    Weight and italic describe the exact selected source member. The style
    arguments declare the authored source ASS flags. Peer faces include the
    target plus all competing members actually exposed to the renderer.
    """
    row = data["sources"].get(face)
    if row is None:
        return dict(FALLBACK)
    if row["status"] != "replace":
        return {key: row[key] for key in ("status", "reason", "evidence", "confidence")}
    choice = row["replacement"]
    if (
        type(weight) is not int
        or weight != row["weight"]
        or italic is not row["italic"]
    ):
        return dict(FALLBACK, reason="unverified_source_variant")
    if (
        type(style_bold) is not int
        or style_bold != choice["source_style_bold"]
        or type(style_italic) is not int
        or style_italic != -int(row["italic"])
    ):
        return dict(FALLBACK, reason="unverified_source_style")
    minimum, maximum = data["scope"]["source_size_range"]
    if type(size) is not int or not minimum <= size <= maximum:
        return dict(FALLBACK, reason="outside_tested_size_range")
    if (
        renderer_id != data["renderer"]["image_id"]
        or tuple(canvas or ()) != tuple(data["renderer"]["canvas"])
        or set(peer_faces) != set(choice["peer_faces"])
    ):
        return dict(FALLBACK, reason="renderer_or_peers_mismatch")
    result = {
        key: choice[key] for key in ("face", "family", "style_bold", "style_italic")
    }
    return dict(
        result,
        status="replace",
        size=applied_size(size, choice["ratio_milli"]),
        evidence=row["evidence"],
        confidence=row["confidence"],
    )
