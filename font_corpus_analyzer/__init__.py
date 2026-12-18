# SPDX-License-Identifier: AGPL-3.0-only
"""Exact-face font decisions for static Latin ASS subtitles."""

from latin_profiles import FontAnalysis, analyze_font
from multilingual_lookup import Selection

from .decision import (
    AssStyle,
    Decision,
    DecisionEvidence,
    Proposal,
    RendererEvidence,
    decide,
)
from .profiles import Catalog, TargetProfiles
from .renderer import RasterProfile, RasterRequest, RasterSample

__all__ = [
    "AssStyle",
    "Catalog",
    "Decision",
    "DecisionEvidence",
    "FontAnalysis",
    "Proposal",
    "RasterProfile",
    "RasterRequest",
    "RasterSample",
    "RendererEvidence",
    "Selection",
    "TargetProfiles",
    "analyze_font",
    "decide",
]
