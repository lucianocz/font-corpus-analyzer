# SPDX-License-Identifier: AGPL-3.0-only
"""Resolve static ASS typography using the qualified fixed-pair policy."""

from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

from font_metrics import FONT_ERRORS
from latin_profiles import analyze_font, read_font
from latin_ranking import POLICY, profile, rank
from multilingual_catalog import face_row, historical_rule, match_repertoire
from multilingual_lookup import (
    REPLACE,
    Selection,
    assess_source,
    recommendation,
    replacement,
    unresolved,
    valid_identity,
    verify_replacement,
)
from runtime_lookup import alias_key
from unicode_repertoire import missing, resolve_locale

from .profiles import (
    Catalog,
    TargetProfiles,
    algorithm_identity,
    evidence,
    profile_identity,
)


@dataclass(frozen=True)
class AssStyle:
    family: str
    bold: int
    italic: int


@dataclass(frozen=True)
class RendererEvidence:
    """Trusted observations for the same text, size, and available inventory."""

    provider: str
    canvas: tuple[int, int]
    source: Selection
    targets: tuple[Selection, ...]
    available_faces: frozenset[str]
    text: str
    size: int | None
    historical_peers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Proposal:
    face: str
    family: str
    postscript: tuple[str, ...]
    style_bold_options: tuple[int, ...]
    style_italic: int
    inline_b: int
    inline_i: int
    ratio_milli: int
    applied_size: int | None


@dataclass(frozen=True)
class DecisionEvidence:
    confidence: str | None
    missing_required: str = ""
    missing_preferred: str = ""
    missing_text: str = ""
    proposal: Proposal | None = None
    renderer: str | None = None
    historical_disposition: str | None = None
    historical_context_matches: bool = False
    manual_layout_review: bool = False
    diagnostic: str | None = None


@dataclass(frozen=True)
class Decision:
    status: Literal["preserve", "replace", "unresolved"]
    reason: str
    source_face: str | None
    target_face: str | None
    target_family: str | None
    style_bold: int | None
    style_italic: int | None
    inline_b: int | None
    inline_i: int | None
    ratio_milli: int | None
    applied_size: int | None
    evidence: DecisionEvidence

    @property
    def ratio(self) -> float | None:
        return None if self.ratio_milli is None else self.ratio_milli / 1000


def _decision(result, face=None, *, coverage=None, proposed=None, provider=None):
    coverage = coverage or result.get("coverage") or {}
    receipt = result.get("fixture_receipt", {})
    return Decision(
        status=result["status"],
        reason=result.get("reason", "historical_pair" if receipt else "predicted"),
        source_face=face,
        target_face=result.get("face"),
        target_family=result.get("family"),
        style_bold=result.get("style_bold"),
        style_italic=result.get("style_italic"),
        inline_b=result.get("inline_b"),
        inline_i=result.get("inline_i"),
        ratio_milli=result.get("ratio_milli"),
        applied_size=result.get("size"),
        evidence=DecisionEvidence(
            confidence=result.get("confidence"),
            missing_required=coverage.get("missing_required", ""),
            missing_preferred=coverage.get("missing_preferred", ""),
            missing_text=coverage.get("missing_text", ""),
            proposal=proposed,
            renderer=provider,
            historical_disposition=receipt.get("disposition"),
            historical_context_matches=result.get("fixture_context_matches", False),
            manual_layout_review=result.get("manual_layout_review", False),
            diagnostic=result.get("diagnostic"),
        ),
    )


def _compute(data, index, face, language, text, size, profiles, available):
    try:
        analysis = analyze_font(data, face_index=index)
    except FONT_ERRORS as error:
        return unresolved("unreadable_source_face", diagnostic=str(error)), None
    if analysis.errors:
        return unresolved(
            "unreadable_source_face", diagnostic=analysis.errors[0][1]
        ), None
    source = analysis.faces[str(index)]
    release, excluded = evidence()
    early, check = assess_source(
        source["ranges"], language, text, size, face in excluded
    )
    if early is not None:
        return early, source
    if face in excluded:
        return unresolved("non_text_glyphs_observed", coverage=check), source
    if profiles is None:
        return unresolved("missing_target_profiles", coverage=check), source
    if profiles._data["algorithm_sha256"] != profile_identity():
        return unresolved("stale_target_profiles", coverage=check), source
    if profiles.faces and profiles.faces.isdisjoint(available):
        return unresolved("no_available_target_profiles", coverage=check), source

    metrics = profile(source)
    coverage = dict(profiles._coverage)
    row = face_row(source, coverage, metrics)
    if row["profile_status"] == "profiled" and metrics is None:
        row["profile_status"] = "missing_stem_or_body_profile"
    eligible = {
        item["face"]: item
        for item, native in zip(profiles._rows, profiles._native, strict=True)
        if item["face"] in available
        and item["face"] not in excluded
        and language in native
        and not missing(coverage[item["coverage"]], text)
    }
    exact = (
        historical_rule(face, row, release, eligible, coverage)
        if language == "cs"
        else None
    )
    candidates = (item for item in profiles._rankable if item[1] in available)
    ranking = [] if exact else rank(face, source, candidates, metrics)
    native = [
        ({language} if target["face"] in eligible else set())
        for target in profiles._rows
    ]
    status, detail = match_repertoire(
        row, language, (), native, ranking, exact, profiles._ids
    )
    if status != REPLACE:
        return unresolved(detail, coverage=check), row
    reference, ratio = detail
    return replacement(profiles._rows[reference], ratio, exact, size, check), row


def _choose(
    data, index, face, locale, language, text, size, catalog, profiles, available
):
    if (
        catalog is not None
        and profiles is not None
        and catalog._target_profiles._identity == profiles._identity
        and catalog._algorithm == algorithm_identity()
        and profiles._data["algorithm_sha256"] == profile_identity()
        and catalog._compact["policy"] == POLICY
        and profiles.faces <= available
        and face in catalog._compact["sources"]
    ):
        choice = recommendation(
            catalog._compact,
            face,
            locale,
            available_faces=available,
            text=text,
            size=size,
        )
        if choice.get("reason") != "selected_target_missing_native_coverage":
            return choice, catalog._compact["sources"][face]
    return _compute(data, index, face, language, text, size, profiles, available)


def decide(
    font: bytes | str | Path | None,
    locale: str,
    *,
    available_faces: Iterable[str],
    face_index: int | None = None,
    style: AssStyle | None = None,
    size: int | None = None,
    text: str = "",
    catalog: Catalog | None = None,
    target_profiles: TargetProfiles | None = None,
    renderer: RendererEvidence | None = None,
) -> Decision:
    """Return a typed decision for one exact source face and static ASS request."""
    language, reason = resolve_locale(locale)
    if reason:
        return _decision(unresolved(reason))
    if size is not None and (type(size) is not int or size < 1):
        return _decision(unresolved("invalid_authored_size"))
    if font is None:
        return _decision(unresolved("missing_source_font"))
    try:
        data = read_font(font)
    except (OSError, ValueError) as error:
        return _decision(unresolved("unreadable_source_font", diagnostic=str(error)))
    if face_index is None and data.startswith(b"ttcf"):
        return _decision(unresolved("missing_collection_face_index"))
    index = 0 if face_index is None else face_index
    if type(index) is not int or not 0 <= index < 1024:
        return _decision(unresolved("invalid_source_face_index"))
    face = f"{sha256(data).hexdigest()}:{index}"
    available = frozenset(available_faces)
    if not all(valid_identity(key) for key in available):
        return _decision(unresolved("invalid_target_identity"), face)
    profiles = (
        target_profiles
        if target_profiles is not None
        else (catalog.target_profiles if catalog else None)
    )
    choice, source = _choose(
        data, index, face, locale, language, text, size, catalog, profiles, available
    )
    if choice["status"] != REPLACE:
        if choice["status"] == "preserve":
            choice = dict(choice, ratio_milli=1000, size=size)
        return _decision(choice, face)

    coverage = choice["coverage"]
    proposed = Proposal(
        choice["face"],
        choice["family"],
        tuple(choice["postscript"]),
        tuple(choice["style_bold_options"]),
        choice["style_italic"],
        choice["inline_b"],
        choice["inline_i"],
        choice["ratio_milli"],
        choice.get("size"),
    )
    if renderer is None:
        return _decision(
            unresolved("missing_renderer_evidence"),
            face,
            coverage=coverage,
            proposed=proposed,
        )
    if (
        renderer.available_faces != available
        or renderer.text != text
        or size is not None
        and renderer.size != size
    ):
        return _decision(
            unresolved("inapplicable_renderer_evidence"),
            face,
            coverage=coverage,
            proposed=proposed,
        )
    observed = renderer.source
    if style is not None and (
        alias_key(style.family) != alias_key(observed.family)
        or (style.bold, style.italic) != (observed.bold, observed.italic)
    ):
        return _decision(
            unresolved("authored_source_style_mismatch"),
            face,
            coverage=coverage,
            proposed=proposed,
        )
    release, _ = evidence()
    verified = verify_replacement(
        choice,
        face,
        source,
        release["renderer"],
        size=size,
        provider=renderer.provider,
        canvas=renderer.canvas,
        source_selection=observed,
        target_selections=renderer.targets,
        available=available,
        historical_peers=renderer.historical_peers,
    )
    return _decision(
        verified, face, coverage=coverage, proposed=proposed, provider=renderer.provider
    )
