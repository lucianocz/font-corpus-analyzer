# SPDX-License-Identifier: AGPL-3.0-only
"""Project existing face evidence and emit the reviewed static selections."""

import hashlib
import json

from font_policy import REQUIRED
from runtime_lookup import (
    FALLBACK,
    SCHEMA_VERSION,
    STATUSES,
    alias_key,
    build_indexes,
    validate,
)


def canonical_json(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def classify(variant):
    major = (variant["ibm_family_class"] or 0) >> 8
    ibm = "serif" if major in {1, 2, 3, 4, 5, 7} else "sans" if major == 8 else None
    panose = variant["panose"] or {}
    serif = panose.get("bSerifStyle") or 0
    shape = None
    if panose.get("bFamilyType") == 2:
        if 2 <= serif <= 10:
            shape = "serif"
        elif 11 <= serif <= 13:
            shape = "sans"
    return None if ibm and shape and ibm != shape else ibm or shape


def pitch(face):
    groups = [
        (face["groups"][name] or {}).get("advance_em")
        for name in ("wide_and_narrow", "digits", "czech_lowercase")
    ]
    declared = face["variant"]["declared_fixed_pitch"]
    if declared is None or any(not group or group["count"] < 4 for group in groups):
        return None
    fixed = max(g["max"] for g in groups) - min(g["min"] for g in groups) <= 0.000002
    if fixed != declared:
        return None
    return "mono" if fixed else "proportional"


def project(face):
    variant = face["variant"]
    names = face["names"]
    aliases = {
        alias_key(name)
        for field in ("family", "full", "postscript")
        for name in names[field]
    }
    h_runs = (face["stroke_fill_runs_em"] or {}).get("H") or {}
    stroke = h_runs.get("horizontal") or {}
    return {
        "aliases": sorted(aliases - {""}),
        "postscript": names["postscript"],
        "weight": variant["weight"],
        "italic": variant["italic"],
        "class": classify(variant),
        "pitch": pitch(face),
        "native_czech": face["coverage"]["compatible"],
        "missing_preferred": face["coverage"]["missing_preferred"],
        "metrics": {
            "mean_hnx0_advance_em": face["fst_size_evidence"]["mean_hnx0_advance_em"],
            "x_ink_em": face["heights"]["x_height"]["measured_ink_height_em"],
            "h_stroke_em": stroke.get("median"),
        },
    }


def decision(key, source, release, targets):
    row = {field: source[field] for field in ("aliases", "weight", "italic")}
    native = source["native_czech"]
    if native is True:
        return dict(
            row,
            status="preserve",
            reason="native_czech_coverage",
            evidence="exact_face_cmap",
            confidence="native_coverage",
        )
    if native is None:
        return dict(
            row,
            status="unresolved",
            reason="unknown_native_coverage",
            evidence="exact_face_cmap_inconclusive",
            confidence="insufficient",
        )
    rule = release["rules"].get(key)
    if rule is None:
        return dict(
            row,
            status="unresolved",
            reason="no_reviewed_match",
            evidence="outside_reviewed_replacement_rows",
            confidence="insufficient",
        )
    if not set(rule["peers"]) <= targets.keys():
        return dict(
            row,
            status="unresolved",
            reason="required_targets_or_peers_missing",
            evidence=rule["disposition"],
            confidence="insufficient",
        )
    if (
        source["weight"] != rule["source_weight"]
        or source["italic"] is not rule["italic"]
        or source["pitch"] not in ("mono", "proportional")
        or source["pitch"] != targets[rule["target"]]["pitch"]
    ):
        return dict(
            row,
            status="unresolved",
            reason="source_variant_or_pitch_mismatch",
            evidence=rule["disposition"],
            confidence="insufficient",
        )
    choice = {
        "face": rule["target"],
        "family": rule["target_family"],
        "postscript": rule["target_postscript"],
        "ratio_milli": rule["ratio_milli"],
        "style_bold": rule["target_bold"],
        "source_style_bold": rule["source_style_bold"],
        "style_italic": rule["target_italic"],
        "inline_b": rule["inline_b"],
        "inline_i": rule["inline_i"],
        "peer_faces": rule["peers"],
        "small_ass_size": rule["small_ass_size"],
        "source_class": rule["source_class"],
        "target_class": rule["target_class"],
        "pitch": source["pitch"],
        "manual_layout_review": True,
    }
    owner = rule["disposition"] == "owner_readability_exception"
    return dict(
        row,
        status="replace",
        reason="exact_reviewed_selection",
        evidence=rule["disposition"],
        confidence="owner_exception" if owner else "fixture_reviewed",
        replacement=choice,
    )


def build_catalog(source_faces, target_faces, target_digests, release):
    # The audited target pool is a set of exact bytes. Additional files may be
    # input, but only members of this pool can be offered for the sealed renderer.
    audited = set(release["native_audit_faces"])
    targets = {
        key: face
        for key, face in target_faces.items()
        if key in audited and face["native_czech"] is True
    }
    sources = {
        key: decision(key, face, release, targets) for key, face in source_faces.items()
    }
    aliases, variants = build_indexes(sources)
    result = {
        "schema_version": SCHEMA_VERSION,
        "policy": release["policy"],
        "policy_sha256": sha256(canonical_json(release)),
        "target_set_sha256": sha256(canonical_json(sorted(target_digests))),
        "renderer": release["renderer"],
        "evidence": release["evidence"],
        "coverage": {"language": "cs", "required_count": len(REQUIRED)},
        "scope": {
            "kind": "static_ass",
            "source_size_range": release["source_size_range"],
        },
        "fallback": FALLBACK,
        "sources": sources,
        "targets": targets,
        "aliases": aliases,
        "variants": variants,
        "counts": {
            **{
                status: sum(r["status"] == status for r in sources.values())
                for status in STATUSES
            },
            "source_faces": len(sources),
            "target_faces_scanned": len(target_faces),
            "target_faces_audited": len(targets),
        },
    }
    validate(result)
    return result
