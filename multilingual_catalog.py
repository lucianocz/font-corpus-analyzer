# SPDX-License-Identifier: AGPL-3.0-only
"""Project generator-only Latin ranks into fixed repertoire decisions."""

from collections import Counter

from latin_ranking import POLICY, profile, rank, target_eligible, typical
from multilingual_lookup import (
    CLDR_REVISION,
    PRESERVE,
    PROFILES,
    REPERTOIRE_VERSION,
    REPLACE,
    SCHEMA_VERSION,
    UNRESOLVED,
    digest_json,
    only_support_characters,
    unresolved_reason,
    validate,
)
from runtime_lookup import alias_key, build_indexes
from unicode_repertoire import missing

FACE_FIELDS = ("aliases", "weight", "italic", "pitch", "cmap_status", "profile_status")
RECEIPT_FIELDS = (
    "target",
    "target_family",
    "target_postscript",
    "target_weight",
    "target_bold",
    "target_italic",
    "source_weight",
    "source_style_bold",
    "italic",
    "inline_b",
    "inline_i",
    "peers",
    "ratio_milli",
    "small_ass_size",
    "disposition",
    "independent_readability",
)


def face_row(face, coverage, metrics):
    ranges = face["ranges"]
    key = digest_json(ranges) if ranges is not None else None
    if key is not None:
        coverage.setdefault(key, ranges)
    fallback = None
    if metrics is not None:
        lines, body, stem = metrics
        fallback = [typical(sorted(values)) for values in zip(*lines, strict=True)][:3]
        fallback.extend((body, stem))
    return dict(
        {name: face[name] for name in FACE_FIELDS}, coverage=key, metrics=fallback
    )


def historical_rule(key, source, release, target_by_face, coverage):
    rule = release["rules"].get(key)
    if rule is None or rule["target"] not in target_by_face:
        return None
    target = target_by_face[rule["target"]]
    if (
        source["coverage"] is None
        or not missing(coverage[source["coverage"]], PROFILES["cs"]["required"])
        or target["coverage"] is None
        or missing(coverage[target["coverage"]], PROFILES["cs"]["required"])
        or rule["source_weight"] != source["weight"]
        or rule["target_weight"] != target["weight"]
        or rule["italic"] is not source["italic"]
        or rule["italic"] is not target["italic"]
        or alias_key(rule["target_family"]) not in target["aliases"]
        or rule["target_postscript"] not in target["postscript"]
    ):
        return None
    return {field: rule[field] for field in RECEIPT_FIELDS}


def native_repertoires(coverage_ref, coverage):
    if coverage_ref is None:
        return set()
    return {
        language
        for language, repertoire in PROFILES.items()
        if not missing(coverage[coverage_ref], repertoire["required"])
    }


def match_repertoire(
    source, language, native, native_targets, ranking, exact, target_ids
):
    """Select one fixed pair from the same ranked candidates for build and runtime."""
    if source["profile_status"] == "non_text_glyphs_observed":
        return UNRESOLVED, unresolved_reason(source)
    if language in native:
        return PRESERVE, None
    if exact and language == "cs":
        return REPLACE, (target_ids[exact["target"]], exact["ratio_milli"])
    for reference, ratio, *_ in ranking:
        if language in native_targets[reference]:
            return REPLACE, (reference, ratio)
    return UNRESOLVED, (
        "no_repertoire_compatible_candidate" if ranking else unresolved_reason(source)
    )


def project_decisions(source, native, native_targets, ranking, exact, target_ids):
    decisions, replacements = {}, {}
    for language in PROFILES:
        status, detail = match_repertoire(
            source, language, native, native_targets, ranking, exact, target_ids
        )
        if status == REPLACE:
            replacements[language] = detail
        elif status == PRESERVE:
            decisions[language] = [status]
        else:
            decisions[language] = [status, detail]
    pairs = sorted(set(replacements.values()))
    decisions.update(
        (language, [REPLACE, pairs.index(pair)])
        for language, pair in replacements.items()
    )
    source["pairs"] = [list(pair) for pair in pairs]
    source["decisions"] = decisions


def summarize(data, native_targets, language):
    counts, reasons = Counter(), Counter()
    coverage = data["coverage"]
    support = {
        key
        for key, ranges in coverage.items()
        if only_support_characters(missing(ranges, PROFILES[language]["required"]))
    }
    for source in data["sources"].values():
        status, *detail = source["decisions"][language]
        counts[status] += 1
        if status == PRESERVE:
            reason = "native_repertoire"
        elif status == REPLACE:
            exact = source.get("exact_czech") if language == "cs" else None
            reason = "historical_pair" if exact else "predicted"
            counts["support_gap_proposals"] += source["coverage"] in support
        else:
            reason = detail[0]
        reasons[reason] += 1
    return {
        **{status: counts[status] for status in (PRESERVE, REPLACE, UNRESOLVED)},
        "reasons": dict(reasons),
        "support_gap_proposals": counts["support_gap_proposals"],
        "repertoire_compatible_targets": sum(
            language in native for native in native_targets
        ),
        "rankable_compatible_targets": sum(
            target["rankable"] and language in native
            for target, native in zip(data["targets"], native_targets, strict=True)
        ),
    }


def build(
    source_faces,
    target_faces,
    target_digests,
    release,
    release_hash,
    non_text,
    cached_rankings,
):
    coverage, targets, rankable = {}, [], []
    for index, (key, face) in enumerate(sorted(target_faces.items())):
        metrics = profile(face)
        eligible = key not in non_text and target_eligible(face, metrics)
        targets.append(
            dict(
                face_row(face, coverage, metrics),
                face=key,
                family=face["family"],
                postscript=face["postscript"],
                rankable=eligible,
            )
        )
        if eligible:
            rankable.append((index, key, face, metrics))
    target_by_face = {target["face"]: target for target in targets}
    target_ids = {target["face"]: index for index, target in enumerate(targets)}
    native_targets = [
        native_repertoires(target["coverage"], coverage) for target in targets
    ]
    sources = {}
    fresh, hits = 0, 0
    for key, face in sorted(source_faces.items()):
        metrics = profile(face)
        row = sources[key] = face_row(face, coverage, metrics)
        native = native_repertoires(row["coverage"], coverage)
        exact, ranking = None, []
        if key in non_text:
            row["profile_status"] = "non_text_glyphs_observed"
        elif row["coverage"] is not None:
            exact = historical_rule(key, row, release, target_by_face, coverage)
            if exact:
                row["exact_czech"] = exact
            if row["profile_status"] == "profiled" and metrics is None:
                row["profile_status"] = "missing_stem_or_body_profile"
            if metrics is not None and len(native) < len(PROFILES):
                if key in cached_rankings:
                    hits += 1
                else:
                    cached_rankings[key] = rank(key, face, rankable, metrics)
                    fresh += 1
                ranking = cached_rankings[key]
        project_decisions(row, native, native_targets, ranking, exact, target_ids)
    aliases, variants = build_indexes(sources)
    result = {
        "schema_version": SCHEMA_VERSION,
        "policy": POLICY,
        "policy_sha256": digest_json(POLICY),
        "target_set_sha256": digest_json(sorted(target_digests)),
        "historical_receipt_sha256": release_hash,
        "non_text_evidence": {
            key: non_text[key]
            for key in sorted(
                non_text.keys() & (sources.keys() | target_by_face.keys())
            )
        },
        "renderer": release["renderer"],
        "repertoire": {
            "version": REPERTOIRE_VERSION,
            "cldr_revision": CLDR_REVISION,
            "profiles": PROFILES,
        },
        "coverage": coverage,
        "sources": sources,
        "targets": targets,
        "aliases": aliases,
        "variants": variants,
    }
    result["counts"] = {
        "source_faces": len(sources),
        "target_faces": len(targets),
        "rankable_target_faces": len(rankable),
        "replacement_pairs": sum(len(row["pairs"]) for row in sources.values()),
        "coverage_tables": len(coverage),
        "languages": {
            language: summarize(result, native_targets, language)
            for language in PROFILES
        },
    }
    validate(result)
    return result, fresh, hits
