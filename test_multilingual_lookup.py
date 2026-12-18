# SPDX-License-Identifier: AGPL-3.0-only
"""Multilingual lookup contracts through the normal standalone CLI."""

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from struct import pack, pack_into
from types import SimpleNamespace
from unittest.mock import patch

from fontTools.ttLib import TTFont

from font_policy import REQUIRED
from latin_profiles import comparison_glyphset
from latin_ranking import fit
from multilingual_catalog import build
from multilingual_lookup import (
    Selection,
    alias_candidates,
    coverage_status,
    load_lookup,
    recommendation,
    resolve_static,
    validate,
)
from test_analyze_fonts import collection, make_font, sha
from unicode_coverage import (
    format_4_mappings,
    format_12_ranges,
    inspect_unicode,
    merged,
)
from unicode_repertoire import PROFILES, missing, resolve_locale
from update_catalog import CORE, RELEASE, main, multilingual_cache_identity


def make_latin(path, family, *, omitted="", weight=400, italic=False, width_bump=0):
    make_font(
        path,
        family=family,
        postscript=family.replace(" ", ""),
        missing=omitted,
        weight=weight,
        italic=italic,
    )
    with TTFont(path, recalcTimestamp=False) as font:
        width, bearing = font["hmtx"].metrics["uni0057"]
        font["hmtx"].metrics["uni0057"] = (width + 25 + width_bump, bearing)
        chars = set("".join(p["required"] for p in PROFILES.values()) + "𐐷") - set(
            omitted
        )
        for cmap in font["cmap"].tables:
            for c in chars:
                if ord(c) <= 0xFFFF or cmap.format == 12:
                    cmap.cmap.setdefault(ord(c), "uni0061")
        # A supplementary cmap takes precedence when present.
        if not any(table.format == 12 for table in font["cmap"].tables):
            from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

            table = CmapSubtable.newSubtable(12)
            table.platformID, table.platEncID, table.language = 3, 10, 0
            table.cmap = dict(font.getBestCmap())
            table.cmap[0x10437] = "uni0061"
            font["cmap"].tables.append(table)
        font.save(path)
    return f"{sha(path)}:0"


class MultilingualTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.sources = self.root / "sources"
        self.targets = self.root / "targets"
        self.sources.mkdir()
        self.targets.mkdir()
        self.output = self.root / "multilingual.json.gz"
        self.args = [
            "--sources",
            str(self.sources),
            "--replacements",
            str(self.targets),
            "--output",
            str(self.output),
            "--cache-dir",
            str(self.root / "cache"),
            "--workers",
            "1",
        ]

    def cli(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main([*self.args, *args])
        self.assertEqual((code, stderr.getvalue()), (0, ""))
        return load_lookup(self.output), stdout.getvalue()

    def test_generator_requires_measurable_body_and_stem_at_fit_sizes(self):
        bridges = [(400_000, 500_000, 450_000, 120_000)] * 3
        source = (bridges, 420_000, 60_000)
        self.assertIsNotNone(fit(source, source, 0))
        self.assertIsNone(fit(source, (bridges, 150_000, 60_000), 0))
        self.assertIsNone(fit(source, (bridges, 420_000, 10_000), 0))

    def test_explicit_locale_policy_and_native_ranges(self):
        self.assertEqual(PROFILES["cs"]["required"], REQUIRED)
        self.assertEqual(resolve_locale("cze-Latn-CZ"), ("cs", None))
        self.assertEqual(resolve_locale("sk_SK"), ("sk", None))
        self.assertEqual(resolve_locale("de-AT"), (None, "unsupported_locale"))
        self.assertEqual(resolve_locale("en-Cyrl-US"), (None, "unsupported_script"))
        self.assertEqual(resolve_locale("zz"), (None, "unsupported_locale"))
        self.assertEqual(resolve_locale(None), (None, "unknown_locale"))
        self.assertIn("ß", PROFILES["de"]["required"])
        self.assertIn("ẞ", PROFILES["de"]["preferred"])
        source = make_latin(self.sources / "native.ttf", "Native", omitted="Ř")
        data, _ = self.cli()
        self.assertEqual(recommendation(data, source, "pl")["status"], "preserve")
        self.assertEqual(
            recommendation(data, source, "pl", text="Ř")["reason"],
            "native_repertoire_but_missing_text",
        )
        self.assertEqual(
            recommendation(data, source, "cs")["coverage"]["missing_required"], "Ř"
        )
        self.assertEqual(recommendation(data, source, "ja")["status"], "unresolved")
        self.assertEqual(
            coverage_status(data, source, "en", text="𐐷")["missing_text"], ""
        )
        self.assertEqual(
            recommendation(data, source, "cs", text="𐐷")["reason"],
            "unqualified_text_profile",
        )

    def test_fixed_pair_filters_repertoires_and_never_switches_target(self):
        source = make_latin(
            self.sources / "source.ttf", "Source", omitted="ŘŁ", italic=True
        )
        for i in range(7):
            make_latin(
                self.targets / f"decoy{i}.ttf", f"Decoy {i}", omitted="Ł", italic=True
            )
        right = make_latin(
            self.targets / "exact.ttf",
            "Valid Polish",
            omitted="Ř",
            italic=True,
            width_bump=250,
        )
        make_latin(self.targets / "upright.ttf", "Wrong Slant")
        data, _ = self.cli()
        row = data["sources"][source]
        self.assertNotIn("ranking", row)
        self.assertEqual(len(row["pairs"]), 2)
        self.assertEqual(row["decisions"]["cs"][0], "replace")
        self.assertEqual(row["decisions"]["pl"][0], "replace")
        availability = {t["face"] for t in data["targets"]}
        self.assertEqual(
            recommendation(data, source, "pl", available_faces=availability)["face"],
            right,
        )
        self.assertEqual(
            recommendation(data, source, "pl", available_faces=availability - {right})[
                "reason"
            ],
            "selected_target_unavailable",
        )
        self.assertEqual(
            recommendation(data, source, "cs", available_faces={right})["reason"],
            "selected_target_unavailable",
        )
        self.assertFalse(coverage_status(data, right, "cs")["compatible"])

    def test_literal_cue_coverage_prevents_punctuation_only_replacement(self):
        source = make_latin(self.sources / "source.ttf", "Writing", omitted="%")
        target = make_latin(self.targets / "target.ttf", "Text")
        data, _ = self.cli()
        unknown = recommendation(data, source, "en", available_faces={target})
        self.assertEqual(unknown["status"], "replace")
        self.assertEqual(data["counts"]["languages"]["en"]["support_gap_proposals"], 1)
        covered = recommendation(
            data, source, "en", available_faces={target}, text="The view."
        )
        self.assertEqual(covered["reason"], "cue_covered_with_repertoire_support_gap")
        self.assertEqual(covered["coverage"]["missing_required"], "%")
        required = recommendation(
            data, source, "en", available_faces={target}, text="100%"
        )
        self.assertEqual(required["status"], "replace")

    def test_fixed_pair_is_shared_and_sizes_are_floored_and_clamped(self):
        source = make_latin(self.sources / "source.ttf", "Writing", omitted="ŘŁ")
        target = make_latin(self.targets / "target.ttf", "Target")
        data, _ = self.cli()
        row = data["sources"][source]
        self.assertEqual(row["decisions"]["cs"], row["decisions"]["pl"])
        self.assertEqual(len(row["pairs"]), 1)
        row["pairs"][0][1] = 790
        validate(data)
        for size, expected in (
            (None, None),
            (1, 1),
            (12, 9),
            (24, 18),
            (36, 28),
            (120, 94),
        ):
            with self.subTest(size=size):
                resolved = recommendation(
                    data, source, "pl", available_faces={target}, size=size
                )
                self.assertEqual(resolved["status"], "replace")
                self.assertEqual(resolved["face"], target)
                self.assertEqual(resolved.get("size"), expected)
        for invalid in (0, -1, True, 2.5):
            self.assertEqual(
                recommendation(
                    data, source, "pl", available_faces={target}, size=invalid
                )["reason"],
                "invalid_authored_size",
            )

    def test_unavailable_cue_coverage_withholds_even_with_an_available_alternate(self):
        source = make_latin(self.sources / "source.ttf", "Writing", omitted="Ł")
        a = make_latin(self.targets / "a.ttf", "A", omitted="ẞ")
        make_latin(self.targets / "b.ttf", "B", width_bump=300)
        with TTFont(self.targets / "b.ttf", recalcTimestamp=False) as font:
            for cmap in font["cmap"].tables:
                cmap.cmap[ord("ẞ")] = "uni0061"
            font.save(self.targets / "b.ttf")
        b = f"{sha(self.targets / 'b.ttf')}:0"
        data, _ = self.cli()
        offered = recommendation(data, source, "pl", available_faces={a, b})
        self.assertEqual(offered["face"], a)
        self.assertEqual(coverage_status(data, b, "pl", text="ẞ")["missing_text"], "")
        blocked = recommendation(
            data, source, "pl", available_faces={a, b}, text="Ł i ẞ"
        )
        self.assertEqual(blocked["reason"], "selected_target_missing_native_coverage")
        self.assertEqual(blocked["missing_target"], "ẞ")
        self.assertEqual(blocked["action"], "leave_authored_style_for_manual_review")

    def test_historical_pair_applies_at_any_size_and_receipt_stays_bound(self):
        release = json.loads(RELEASE.read_bytes())
        key, rule = next(
            (key, rule)
            for key, rule in release["rules"].items()
            if rule["disposition"] == "owner_readability_exception"
        )
        common = {
            "cmap_status": "eligible",
            "profile_status": "missing_latin_bridges",
            "pitch": "proportional",
            "italic": rule["italic"],
            "glyphs": None,
        }
        source = dict(
            common,
            aliases=[rule["source_family"].casefold()],
            weight=rule["source_weight"],
            ranges=[],
        )
        target = dict(
            common,
            aliases=[rule["target_family"].casefold()],
            family=rule["target_family"],
            postscript=[rule["target_postscript"]],
            weight=rule["target_weight"],
            ranges=merged((ord(c), ord(c)) for c in REQUIRED),
        )
        data, _, _ = build(
            {key: source},
            {rule["target"]: target},
            {rule["target"].split(":")[0]},
            release,
            sha(RELEASE),
            {},
            {},
        )
        provider = data["renderer"]["image_id"]
        authored = Selection(
            provider,
            "style",
            rule["source_family"],
            rule["source_style_bold"],
            0,
            key,
            False,
            False,
            True,
        )
        target = rule["target"]
        observations = [
            Selection(
                provider,
                "style",
                rule["target_family"],
                0,
                0,
                target,
                False,
                False,
                True,
                True,
            ),
            Selection(
                provider,
                "inline",
                rule["target_family"],
                rule["inline_b"],
                0,
                target,
                False,
                False,
                True,
                True,
            ),
        ]
        for size, applied in ((1, 1), (24, 19), (25, 20), (36, 29)):
            with self.subTest(size=size):
                result = resolve_static(
                    data,
                    key,
                    "cs",
                    provider=provider,
                    canvas=[960, 540],
                    size=size,
                    source_selection=authored,
                    target_selections=observations,
                    available_faces={target},
                    historical_peers=rule["peers"],
                )
                self.assertEqual(result["status"], "replace")
                self.assertEqual(result["face"], target)
                self.assertEqual(result["size"], applied)
                self.assertEqual(result["fixture_context_matches"], size == 24)
                self.assertEqual(result["confidence"], "predicted")
                receipt = result["fixture_receipt"]
                self.assertEqual(receipt["small_ass_size"], 19)
                self.assertEqual(
                    receipt["independent_readability"]["czech-small"], "marginal"
                )
        without_target = recommendation(data, key, "cs", size=24)
        self.assertEqual(without_target["reason"], "selected_target_unavailable")

    def test_companion_cache_binds_unicode_and_shared_runtime(self):
        inputs = (
            *CORE,
            "runtime_lookup.py",
            "latin_profiles.py",
            "unicode_coverage.py",
            "unicode_repertoire.py",
        )
        for name in inputs:
            (self.root / name).write_text(name, encoding="utf-8")
        with patch("update_catalog.ROOT", self.root):
            original = multilingual_cache_identity()
            with patch("update_catalog.unidata_version", "future"):
                self.assertNotEqual(multilingual_cache_identity(), original)
            (self.root / "runtime_lookup.py").write_text(
                "patched shared code", encoding="utf-8"
            )
            self.assertNotEqual(multilingual_cache_identity(), original)

    def test_exact_style_and_inline_observations(self):
        source = make_latin(
            self.sources / "source.ttf", "Source", omitted="Ł", weight=700, italic=True
        )
        one = make_latin(self.targets / "target.ttf", "Target", weight=600, italic=True)
        two = make_latin(
            self.targets / "other.ttf", "Other", weight=700, italic=True, width_bump=250
        )
        data, _ = self.cli()
        provider = data["renderer"]["image_id"]
        available = {one, two}
        authored = Selection(
            provider, "style", "Source", -1, -1, source, False, False, True
        )
        witnesses = [
            Selection(
                provider, "style", "Target", -1, -1, one, False, False, True, True
            ),
            Selection(
                provider, "inline", "Target", 600, 1, one, False, False, True, True
            ),
        ]

        def resolve(observations, **options):
            args = {
                "size": 36,
                "provider": provider,
                "canvas": [960, 540],
                "source_selection": authored,
                "target_selections": observations,
                "available_faces": available,
            }
            args.update(options)
            return resolve_static(data, source, "pl", **args)

        self.assertEqual(
            resolve(witnesses[:1])["reason"], "unverified_target_selectors"
        )
        self.assertEqual(resolve(witnesses)["face"], one)
        self.assertEqual(resolve(witnesses)["confidence"], "predicted")
        self.assertEqual(resolve(witnesses)["inline_b"], 600)
        alternate_style = Selection(
            provider, "style", "Target", 0, -1, one, False, False, True, True
        )
        self.assertEqual(resolve([alternate_style, witnesses[1]])["style_bold"], 0)
        self.assertEqual(resolve(witnesses, size=1)["size"], 1)
        self.assertEqual(resolve(witnesses, size=0)["status"], "unresolved")
        self.assertEqual(
            resolve(witnesses, canvas=[1920, 1080])["status"], "unresolved"
        )
        bogus = Selection(provider, "style", "Target", -1, -1, two, False, False)
        self.assertEqual(resolve([*witnesses, bogus])["status"], "unresolved")
        fallback = Selection(
            provider, "style", "Target", -1, -1, one, False, False, True
        )
        self.assertEqual(
            resolve([fallback, witnesses[1]])["reason"], "unverified_target_selectors"
        )
        self.assertEqual(
            resolve(witnesses, available_faces={two})["reason"],
            "selected_target_unavailable",
        )
        wrong_inline = Selection(provider, "inline", "Target", -1, 1, one, False, False)
        self.assertEqual(resolve([witnesses[0], wrong_inline])["status"], "unresolved")
        synthesized = Selection(
            provider, "style", "Source", -1, -1, source, True, False
        )
        self.assertEqual(
            resolve(witnesses, source_selection=synthesized)["status"], "unresolved"
        )
        unknown = Selection(provider, "style", "Source", -1, -1, source, False, False)
        self.assertEqual(
            resolve(witnesses, source_selection=unknown)["reason"],
            "unverified_source_text_glyphs",
        )
        symbol = Selection(
            provider, "style", "Source", -1, -1, source, False, False, False
        )
        self.assertEqual(
            resolve(witnesses, source_selection=symbol)["reason"],
            "non_text_glyphs_observed",
        )

    def test_exact_non_text_evidence_separates_coverage_and_ranking(self):
        source_path = self.sources / "symbols.ttf"
        source = make_latin(source_path, "Drawings", omitted="Ł")
        make_latin(self.targets / "text.ttf", "Text")
        notes = self.root / "non-text.json"
        notes.write_text(
            json.dumps(
                {
                    "version": 1,
                    "faces": {
                        source: {
                            "family": "Drawings",
                            "reason": "non_text_glyphs_observed",
                            "bridge": "A test.",
                            "source_frame_sha256": "a" * 64,
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        with patch("update_catalog.NON_TEXT", notes):
            data, _ = self.cli("--replacements", str(source_path))
        self.assertFalse(coverage_status(data, source, "pl")["compatible"])
        self.assertEqual(coverage_status(data, source, "en")["compatible"], True)
        self.assertTrue(coverage_status(data, source, "en")["known_non_text"])
        self.assertTrue(
            recommendation(data, source, "en")["coverage"]["known_non_text"]
        )
        self.assertEqual(
            data["sources"][source]["decisions"]["en"],
            ["unresolved", "non_text_glyphs_observed"],
        )
        self.assertEqual(
            recommendation(data, source, "en")["reason"], "non_text_glyphs_observed"
        )
        # Older artifacts recorded a preserve row for this complete scalar map.
        data["sources"][source]["decisions"]["en"] = ["preserve"]
        validate(data)
        self.assertEqual(
            recommendation(data, source, "en")["reason"], "non_text_glyphs_observed"
        )
        self.assertEqual(
            recommendation(data, source, "pl")["reason"], "non_text_glyphs_observed"
        )
        self.assertFalse(
            next(t["rankable"] for t in data["targets"] if t["face"] == source)
        )

    def test_incremental_source_add_and_target_invalidation(self):
        path = self.sources / "source.ttf"
        source = make_latin(path, "Twin", omitted="Ř")
        make_latin(self.targets / "first.ttf", "First")
        input_snapshot = sha(path), path.stat().st_mtime_ns
        first, _ = self.cli()
        before = self.output.read_bytes(), self.output.stat().st_mtime_ns
        _, warm = self.cli()
        self.assertIn("0 analyzed, 2 cache hits", warm)
        self.assertIn("0 sources ranked, 1 rank cache hits", warm)
        self.assertEqual(
            (self.output.read_bytes(), self.output.stat().st_mtime_ns), before
        )
        second = make_latin(self.sources / "second.ttf", "Twin", omitted="Ł")
        added, output = self.cli()
        self.assertIn("1 analyzed, 2 cache hits", output)
        self.assertIn("1 sources ranked, 1 rank cache hits", output)
        self.assertEqual(first["sources"][source], added["sources"][source])
        self.assertEqual(first["target_set_sha256"], added["target_set_sha256"])
        self.assertEqual(
            {source, second},
            set(alias_candidates(added, "Ｔｗｉｎ", weight=400, italic=False)),
        )
        make_latin(self.targets / "second.ttf", "Second")
        newest, output = self.cli()
        self.assertNotEqual(newest["target_set_sha256"], added["target_set_sha256"])
        self.assertIn("2 sources ranked, 0 rank cache hits", output)
        self.assertEqual((sha(path), path.stat().st_mtime_ns), input_snapshot)
        changed = copy.deepcopy(newest)
        changed["sources"][source]["pairs"][0][0] = len(newest["targets"])
        with self.assertRaisesRegex(ValueError, "replacement pair identity or bounds"):
            validate(changed)

    def test_collections_last_resort_and_malformed_cmap(self):
        pair = self.sources / "twin.ttc"
        good, bad = self.root / "good.ttf", self.root / "bad.ttf"
        make_latin(good, "Twin", omitted="Ř")
        make_font(bad, family="Twin", last_resort=True)
        collection(pair, good, bad)
        # Corrupt the selected format-12 group count independently of its
        # table directory. The regular format-4 alternative must not rescue it.
        with TTFont(good) as font:
            cmap_offset = font.reader.tables["cmap"].offset
            core, evidence, glyphs = inspect_unicode(font, "𐐷")
            self.assertGreater(glyphs[0x10437], 0)
            self.assertEqual(evidence["format"], 12)
            self.assertEqual(missing(core, "𐐷"), "")
        broken = self.sources / "broken.ttf"
        raw = bytearray(good.read_bytes())
        count = int.from_bytes(raw[cmap_offset + 2 : cmap_offset + 4], "big")
        for i in range(count):
            directory = cmap_offset + 4 + 8 * i
            platform = int.from_bytes(raw[directory : directory + 2], "big")
            encoding = int.from_bytes(raw[directory + 2 : directory + 4], "big")
            if (platform, encoding) == (3, 10):
                selected = cmap_offset + int.from_bytes(
                    raw[directory + 4 : directory + 8], "big"
                )
                pack_into(">I", raw, selected + 12, 0xFFFFFFFF)
                break
        broken.write_bytes(raw)
        digest = sha(pair)
        data, _ = self.cli()
        self.assertEqual(coverage_status(data, f"{digest}:0", "pl")["compatible"], True)
        self.assertEqual(data["sources"][f"{digest}:1"]["cmap_status"], "last_resort")
        self.assertEqual(
            data["sources"][f"{sha(broken)}:0"]["cmap_status"], "unreadable"
        )
        self.assertEqual(
            recommendation(data, f"{sha(broken)}:0", "pl")["reason"],
            "unknown_native_coverage",
        )

    def test_large_valid_unicode_tables_and_legacy_terminal_offset(self):
        n = 4501
        length = 16 + 8 * n
        ends = [*range(1, n), 0xFFFF]
        deltas = [0] * n
        offsets = [0] * (n - 1) + [0xFFFF]
        table = (
            pack(">7H", 4, length, 0, 2 * n, 0, 0, 0)
            + pack(f">{n}H", *ends)
            + b"\x00\x00"
            + pack(f">{n}H", *ends)
            + pack(f">{n}h", *deltas)
            + pack(f">{n}H", *offsets)
        )
        self.assertEqual(
            list(format_4_mappings(table)), [(gid, gid) for gid in range(1, n)]
        )
        broken = bytearray(table)
        pack_into(">H", broken, 16 + 6 * n, 0xFFFF)
        with self.assertRaisesRegex(ValueError, "glyph array offset"):
            list(format_4_mappings(broken))
        n = 9000
        points = [0x10000 + 2 * i for i in range(n)]
        table = pack(">HHIII", 12, 0, 16 + 12 * n, 0, n) + b"".join(
            pack(">III", point, point, 1) for point in points
        )
        sample = {}
        self.assertEqual(
            list(format_12_ranges(table, 2, set(), {points[-1]}, sample)),
            [(point, point) for point in points],
        )
        self.assertEqual(sample, {points[-1]: 1})
        rejected = {}
        self.assertEqual(
            list(format_12_ranges(table, 2, {1}, {points[-1]}, rejected)), []
        )
        self.assertFalse(rejected)

    def test_cff_companion_uses_standard_scale_and_inherited_cid_matrix(self):
        class Fixture(dict):
            def getGlyphSet(self):
                return "outlines"

        top = SimpleNamespace(
            FontMatrix=[0.000488281, 0, 0, 0.000488281, 0, 0],
            FDArray=[SimpleNamespace(rawDict={})],
        )
        font = Fixture(
            {
                "head": SimpleNamespace(unitsPerEm=2048),
                "CFF ": SimpleNamespace(cff=SimpleNamespace(topDictIndex=[top])),
            }
        )
        self.assertEqual(comparison_glyphset(font, "cff"), "outlines")
        top.FDArray[0].rawDict["FontMatrix"] = top.FontMatrix
        self.assertIsNone(comparison_glyphset(font, "cff"))
        top.FDArray[0].rawDict.clear()
        top.FontMatrix[4] = 0.01
        self.assertIsNone(comparison_glyphset(font, "cff"))
