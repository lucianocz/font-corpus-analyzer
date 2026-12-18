# SPDX-License-Identifier: AGPL-3.0-only
"""Versioned matching inputs that contain no font payloads."""

import gzip
import json
from functools import cache
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from latin_profiles import analyze_font
from latin_ranking import POLICY, profile, target_eligible
from multilingual_catalog import FACE_FIELDS, face_row, native_repertoires
from multilingual_lookup import digest_json, valid_identity, validate
from runtime_lookup import MAX_JSON, _unique_pairs
from unicode_repertoire import CLDR_REVISION, PROFILES, REPERTOIRE_VERSION

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "evidence"
CACHE_SCHEMA = 4
PROFILE_SCHEMA = 1
TARGET_FIELDS = (
    *FACE_FIELDS,
    "family",
    "postscript",
    "container",
    "class",
    "decorative",
    "ranges",
)
PROFILE_FILES = (
    "analyze_fonts.py",
    "font_catalog.py",
    "font_metrics.py",
    "font_policy.py",
    "ink_metrics.py",
    "latin_profiles.py",
    "latin_ranking.py",
    "native_cmap.py",
    "runtime_lookup.py",
    "unicode_coverage.py",
    "unicode_repertoire.py",
)
MATCH_FILES = (
    "multilingual_catalog.py",
    "multilingual_lookup.py",
    "font_corpus_analyzer/profiles.py",
    "font_corpus_analyzer/decision.py",
)


@cache
def evidence():
    raw = (DATA / "qualified-faces-v1.json").read_bytes()
    exclusions = (DATA / "non-text-faces-v1.json").read_bytes()
    return json.loads(raw), json.loads(exclusions)["faces"]


@cache
def source_digests(files):
    return {
        name: sha256((ROOT / name).read_text(encoding="utf-8").encode()).hexdigest()
        for name in files
    }


@cache
def profile_identity():
    return digest_json(
        {
            "sources": source_digests(PROFILE_FILES),
            "fonttools": version("fonttools"),
            "profile_schema": PROFILE_SCHEMA,
        }
    )


@cache
def algorithm_identity():
    return digest_json(
        {
            "sources": source_digests(MATCH_FILES),
            "profiles": profile_identity(),
            "policy": POLICY,
            "repertoire": [CLDR_REVISION, REPERTOIRE_VERSION, PROFILES],
            "evidence": evidence(),
        }
    )


def export_profiles(faces):
    return {
        "schema_version": PROFILE_SCHEMA,
        "algorithm_sha256": profile_identity(),
        "faces": {
            key: {
                **{field: face[field] for field in TARGET_FIELDS},
                "fit": profile(face),
            }
            for key, face in sorted(faces.items())
        },
    }


def decision_cache(compact, faces):
    profiles = export_profiles(faces)
    return {
        "schema_version": CACHE_SCHEMA,
        "algorithm_sha256": algorithm_identity(),
        "compact_sha256": digest_json(compact),
        "target_profiles_sha256": digest_json(profiles),
        "target_profiles": profiles,
        "compact": compact,
    }


class TargetProfiles:
    """Immutable-by-interface set of geometry and coverage for exact target faces."""

    def __init__(self, data):
        if (
            set(data) != {"schema_version", "algorithm_sha256", "faces"}
            or type(data["schema_version"]) is not int
            or data["schema_version"] != PROFILE_SCHEMA
        ):
            raise ValueError("Invalid target profile schema")
        self._data = data
        self._faces = data["faces"]
        self._identity = digest_json(data)
        self._ids = {key: index for index, key in enumerate(sorted(self._faces))}
        self._keys = frozenset(self._ids)
        self._coverage = {}
        _, excluded = evidence()
        self._rows = []
        self._rankable = []
        self._native = []
        for key in self._ids:
            face = self._faces[key]
            if not valid_identity(key) or set(face) != {*TARGET_FIELDS, "fit"}:
                raise ValueError("Invalid target profile face")
            fit = face["fit"]
            if fit is not None:
                lines, body, stem = fit
                if (
                    len(lines) != len(POLICY["bridges"])
                    or any(len(line) != 4 for line in lines)
                    or any(
                        type(value) is not int or value < 1
                        for value in (body, stem, *(v for line in lines for v in line))
                    )
                ):
                    raise ValueError("Invalid target fit evidence")
            row = dict(
                face_row(face, self._coverage, fit),
                face=key,
                family=face["family"],
                postscript=face["postscript"],
                rankable=key not in excluded and target_eligible(face, fit),
            )
            self._rows.append(row)
            self._native.append(native_repertoires(row["coverage"], self._coverage))
            if row["rankable"]:
                self._rankable.append((self._ids[key], key, face, fit))

    @property
    def faces(self) -> frozenset[str]:
        """Catalogued exact identities. Actual availability comes from the caller."""
        return self._keys

    @classmethod
    def from_fonts(cls, fonts) -> "TargetProfiles":
        """Profile a supplied target inventory once, outside request handling."""
        faces = {}
        for font in fonts:
            analysis = analyze_font(font)
            if analysis.errors:
                raise ValueError(f"Unreadable target member: {analysis.errors[0][1]}")
            faces.update(
                {
                    f"{analysis.sha256}:{index}": row
                    for index, row in analysis.faces.items()
                }
            )
        return cls(export_profiles(faces))


class Catalog:
    """Read a local versioned decision cache once and reuse its target profiles."""

    def __init__(self, data):
        if (
            set(data)
            != {
                "schema_version",
                "algorithm_sha256",
                "compact_sha256",
                "target_profiles_sha256",
                "target_profiles",
                "compact",
            }
            or type(data["schema_version"]) is not int
            or data["schema_version"] != CACHE_SCHEMA
        ):
            raise ValueError("Invalid decision cache schema")
        self._compact = data["compact"]
        self._algorithm = data["algorithm_sha256"]
        validate(self._compact)
        if digest_json(self._compact) != data["compact_sha256"]:
            raise ValueError("Decision cache compact table digest differs")
        self._target_profiles = TargetProfiles(data["target_profiles"])
        if (
            self._target_profiles._identity != data["target_profiles_sha256"]
            or self._target_profiles._rows != self._compact["targets"]
            or any(
                self._compact["coverage"].get(key) != ranges
                for key, ranges in self._target_profiles._coverage.items()
            )
        ):
            raise ValueError("Decision cache does not match target profile evidence")

    @classmethod
    def load(cls, path: str | Path) -> "Catalog":
        with gzip.open(path, "rb") as stream:
            raw = stream.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            raise ValueError("Decision cache exceeds the decoded size limit")
        try:
            return cls(json.loads(raw, object_pairs_hook=_unique_pairs))
        except (AttributeError, IndexError, KeyError, TypeError) as error:
            raise ValueError("Invalid decision cache structure") from error

    @property
    def target_profiles(self) -> TargetProfiles:
        return self._target_profiles
