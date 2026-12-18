# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the installed interface and cache semantics with generated inputs."""

import base64
import copy
import csv
import gzip
import io
import json
import tempfile
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from font_corpus_analyzer import (
    AssStyle,
    Catalog,
    RendererEvidence,
    Selection,
    TargetProfiles,
    analyze_font,
    decide,
)
from font_corpus_analyzer.cli import main
from multilingual_lookup import RENDERER_IMAGE, digest_json, validate
from runtime_lookup import applied_size
from test_analyze_fonts import collection
from test_multilingual_lookup import make_latin
from verify_renderer import unpack_frames


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.sources = self.root / "sources"
        self.targets = self.root / "targets"
        self.sources.mkdir()
        self.targets.mkdir()
        self.source = self.sources / "source.ttf"
        self.a = self.targets / "first.ttf"
        self.b = self.targets / "second.ttf"
        self.source_key = make_latin(self.source, "Original", omitted="Ł", italic=True)
        self.first = make_latin(self.a, "First", omitted="ẞ", weight=600, italic=True)
        make_latin(self.b, "Second", italic=True, width_bump=300)
        with TTFont(self.b, recalcTimestamp=False) as font:
            for cmap in font["cmap"].tables:
                cmap.cmap[ord("ẞ")] = "uni0061"
            font.save(self.b)
        self.second = f"{analyze_font(self.b).sha256}:0"
        self.available = frozenset((self.first, self.second))
        self.output = self.root / "decision-cache.json.gz"
        self.build()
        self.catalog = Catalog.load(self.output)
        self.profiles = self.catalog.target_profiles

    def build(self, *options):
        args = [
            "build",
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
        result = io.StringIO()
        with redirect_stdout(result):
            self.assertEqual(main([*args, *options]), 0)
        return result.getvalue()

    def observations(
        self,
        decision,
        *,
        source_face=None,
        family="Original",
        size=36,
        text="",
        available=None,
    ):
        candidate = decision.evidence.proposal
        self.assertIsNotNone(candidate)
        return RendererEvidence(
            RENDERER_IMAGE,
            (960, 540),
            Selection(
                RENDERER_IMAGE,
                "style",
                family,
                0,
                -1,
                source_face or self.source_key,
                False,
                False,
                True,
            ),
            tuple(
                Selection(
                    RENDERER_IMAGE,
                    mode,
                    candidate.family,
                    bold,
                    italic,
                    candidate.face,
                    False,
                    False,
                    True,
                    True,
                )
                for mode, bold, italic in (
                    ("style", candidate.style_bold_options[0], candidate.style_italic),
                    ("inline", candidate.inline_b, candidate.inline_i),
                )
            ),
            self.available if available is None else frozenset(available),
            text,
            size,
        )

    def decide(self, **choices):
        options = {
            "locale": "pl",
            "available_faces": self.available,
            "catalog": self.catalog,
            "size": 36,
            "text": "",
            **choices,
        }
        return decide(options.pop("font", self.source), **options)

    def test_generated_fixture_matches_qualified_decisions_and_profiles(self):
        data = json.loads(gzip.decompress(self.output.read_bytes()))
        self.assertEqual(
            data["compact_sha256"],
            "a8a3e83221d7746a715f175937591ca97d56694a9aaf7bb670f5b517550a8121",
        )
        self.assertEqual(
            digest_json(data["target_profiles"]["faces"]),
            "823f303998bc69afabb9f0bd2b47e65b69867b2febbad298997d7e4d4d3d9216",
        )

    def test_font_level_cache_and_fresh_skip_renderer_and_keep_numeric_variant(self):
        opts = {"size": 36.75, "style": AssStyle("Original", 0, -1, weight=400)}
        data = self.source.read_bytes()
        with (
            patch("font_corpus_analyzer.decision.verify_replacement") as verify,
            patch("font_corpus_analyzer.renderer.RasterRequest.measure") as raster,
        ):
            with patch("font_corpus_analyzer.decision.analyze_font") as analyze:
                cached = decide(self.source, "pl-PL", catalog=self.catalog, **opts)
                analyze.assert_not_called()
            fresh = decide(data, "pl-PL", target_profiles=self.profiles, **opts)
            verify.assert_not_called()
            raster.assert_not_called()
        self.assertEqual(cached, fresh)
        self.assertEqual(
            (cached.status, cached.target_face, cached.style_bold, cached.style_italic),
            ("replace", self.first, -1, -1),
        )
        self.assertEqual((cached.inline_b, cached.inline_i), (600, 1))
        self.assertEqual(cached.evidence.confidence, "predicted")
        self.assertIsNone(cached.evidence.renderer)
        self.assertEqual(cached.applied_size, applied_size(36.75, cached.ratio_milli))
        no_size = decide(data, "pl", catalog=self.catalog)
        self.assertEqual(no_size.ratio, cached.ratio)
        self.assertIsNone(no_size.applied_size)

    def test_fractional_size_is_floored_after_scaling(self):
        for size, milli, expected in (
            (27.9, 900, 25),
            (7.2, 1250, 9),
            (0.25, 650, 1),
            (1, 650, 1),
        ):
            with self.subTest(size=size, milli=milli):
                self.assertEqual(applied_size(size, milli), expected)
        source = self.source.read_bytes()
        preserved = decide(source, "en", catalog=self.catalog, size=1.75)
        self.assertEqual((preserved.status, preserved.applied_size), ("preserve", 1.75))
        for size in (0, -1.5, True, float("inf"), float("nan")):
            with self.subTest(size=size):
                self.assertEqual(
                    decide(source, "pl", catalog=self.catalog, size=size).reason,
                    "invalid_authored_size",
                )

    def test_font_level_requires_support_characters_and_filters_targets(self):
        font = self.root / "source-with-gap.ttf"
        make_latin(font, "Support gap", omitted="!", italic=True)
        font_level = decide(font, "pl", catalog=self.catalog)
        cue = decide(font, "pl", catalog=self.catalog, text="Ładny")
        self.assertEqual(font_level.status, "replace")
        self.assertEqual(font_level.evidence.missing_required, "!")
        self.assertEqual(cue.reason, "cue_covered_with_repertoire_support_gap")
        restricted = decide(
            font, "pl", catalog=self.catalog, available_faces=[self.second]
        )
        self.assertEqual(restricted.target_face, self.second)
        empty = decide(font, "pl", catalog=self.catalog, available_faces=())
        self.assertEqual(empty.reason, "no_available_target_profiles")
        self.assertEqual(
            decide(font, "pl", catalog=self.catalog, available_faces=["First"]).reason,
            "invalid_target_identity",
        )

    def test_font_level_abstains_for_mismatched_style_and_unsupported_locale(self):
        for style in (
            AssStyle("Original", 0, -1, weight=500),
            AssStyle("Original", -1, -1, weight=400),
            AssStyle("Original", 0, 0),
            AssStyle("Another", 0, -1),
        ):
            with self.subTest(style=style):
                self.assertEqual(
                    decide(self.source, "pl", catalog=self.catalog, style=style).reason,
                    "authored_source_style_mismatch",
                )
        self.assertEqual(
            decide(self.source, "fr-FR", catalog=self.catalog).reason,
            "unsupported_locale",
        )

    def test_font_level_withholds_unrankable_target_with_native_coverage(self):
        compressed = self.root / "target.woff"
        with TTFont(self.a, recalcTimestamp=False) as font:
            font.flavor = "woff"
            font.save(compressed)
        profiles = TargetProfiles.from_fonts([compressed])
        result = decide(self.source, "pl", target_profiles=profiles)
        self.assertEqual(result.status, "unresolved")
        self.assertEqual(result.reason, "no_suitable_typographic_candidate")
        self.assertIsNone(result.target_face)

    def test_font_level_withholds_observed_pictograms_despite_native_mappings(self):
        with patch(
            "font_corpus_analyzer.decision.evidence",
            return_value=({}, {self.source_key: {}}),
        ):
            result = decide(self.source, "en", target_profiles=self.profiles)
        self.assertEqual(result.status, "unresolved")
        self.assertEqual(result.reason, "non_text_glyphs_observed")
        self.assertEqual(result.evidence.missing_required, "")

    def test_probe_mounts_disposable_copy_with_configured_docker(self):
        staging = self.root / "probe files, temporary"
        staging.mkdir()
        executable = self.root / "tools with spaces" / "docker"
        original = self.source.read_bytes()

        def verify_command(command, **options):
            self.assertEqual(command[0], str(executable))
            self.assertTrue(options["capture_output"])
            mounts = [
                next(csv.reader([command[i + 1]]))
                for i, arg in enumerate(command)
                if arg == "--mount"
            ]
            (font_mount,) = [
                row for row in mounts if "target=/inventory/font0.ttf" in row
            ]
            self.assertIn("readonly", font_mount)
            payload = Path(font_mount[1].removeprefix("source="))
            self.assertTrue(payload.is_relative_to(staging.resolve()))
            self.assertEqual(payload.read_bytes(), original)
            return CompletedProcess(command, 1, stderr="test renderer failure")

        errors = io.StringIO()
        with (
            patch(
                "verify_renderer.subprocess.run", side_effect=verify_command
            ) as renderer,
            redirect_stderr(errors),
            self.assertRaises(SystemExit) as failure,
        ):
            main(
                [
                    "probe",
                    str(self.source),
                    "--family",
                    "Original",
                    "--italic",
                    "-1",
                    "--docker",
                    str(executable),
                    "--temp-dir",
                    str(staging),
                ]
            )
        renderer.assert_called_once()
        self.assertEqual(failure.exception.code, 2)
        self.assertIn("test renderer failure", errors.getvalue())
        self.assertEqual(list(staging.iterdir()), [])
        self.assertEqual(self.source.read_bytes(), original)

    def test_empty_post_names_preserve_coverage_and_geometry(self):
        original = analyze_font(self.source).faces["0"]
        proposal = self.decide().evidence.proposal
        with TTFont(self.source, recalcTimestamp=False) as font:
            font.getGlyphOrder()
            post = DefaultTable("post")
            post.data = (
                b"\x00\x02\x00\x00" + font.getTableData("post")[4:32] + b"\x00\x00"
            )
            font["post"] = post
            font.save(self.source)
        self.build()
        catalog = Catalog.load(self.output)
        inspected = analyze_font(self.source).faces["0"]
        for field in ("ranges", "glyphs"):
            self.assertTrue(original[field])
            self.assertEqual(inspected[field], original[field])
        cached = self.decide(catalog=catalog)
        fresh = self.decide(catalog=None, target_profiles=catalog.target_profiles)
        self.assertEqual(cached, fresh)
        self.assertEqual(fresh.reason, "missing_renderer_evidence")
        self.assertEqual(fresh.evidence.proposal, proposal)
        self.assertEqual(self.decide(catalog=catalog, locale="en").status, "preserve")

    def test_exact_cache_hit_matches_independent_analysis_and_typed_decision(self):
        with patch(
            "font_corpus_analyzer.decision.analyze_font",
            side_effect=AssertionError("cache miss"),
        ):
            pending = self.decide()
            renderer = self.observations(pending)
            cached = self.decide(renderer=renderer)
        computed = self.decide(
            catalog=None, target_profiles=self.profiles, renderer=renderer
        )
        self.assertEqual(cached, computed)
        self.assertEqual(cached.evidence.confidence, "renderer_verified")
        self.assertEqual(
            (
                cached.status,
                cached.target_face,
                cached.style_bold,
                cached.style_italic,
                cached.inline_b,
                cached.inline_i,
            ),
            ("replace", self.first, -1, -1, 600, 1),
        )
        for size in (1, 8, 24, 36, 120):
            with self.subTest(size=size):
                concrete = self.decide(size=size, renderer=replace(renderer, size=size))
                ratio = self.decide(size=None, renderer=renderer)
                self.assertEqual(
                    concrete.applied_size, applied_size(size, ratio.ratio_milli)
                )
                self.assertIsNone(ratio.applied_size)
                self.assertEqual(concrete.ratio, ratio.ratio)

    def test_unavailable_cached_target_and_cue_gap_use_same_matcher(self):
        for available, text in (({self.second}, ""), (self.available, "Ł i ẞ")):
            with self.subTest(available=available, text=text):
                options = {"available_faces": available, "text": text}
                pending = self.decide(**options)
                self.assertEqual(pending.evidence.proposal.face, self.second)
                observed = self.observations(pending, text=text, available=available)
                expected = self.decide(
                    **options,
                    renderer=observed,
                    catalog=None,
                    target_profiles=self.profiles,
                )
                self.assertEqual(self.decide(**options, renderer=observed), expected)
                self.assertEqual(expected.status, "replace")
        self.assertEqual(self.decide(available_faces=()).status, "unresolved")

    def test_stale_match_cache_and_different_configured_profiles(self):
        data = json.loads(gzip.decompress(self.output.read_bytes()))
        data["algorithm_sha256"] = "0" * 64
        stale = Catalog(data)
        with patch(
            "font_corpus_analyzer.decision.analyze_font", wraps=analyze_font
        ) as analyze:
            self.assertEqual(self.decide(catalog=stale), self.decide())
        self.assertEqual(analyze.call_count, 1)
        narrowed = TargetProfiles.from_fonts([self.b])
        result = self.decide(target_profiles=narrowed)
        self.assertEqual(result.evidence.proposal.face, self.second)
        self.assertEqual(result, self.decide(catalog=None, target_profiles=narrowed))
        changed = copy.deepcopy(data["compact"])
        changed["policy"]["small_stem_px100"] = 1
        changed["policy_sha256"] = digest_json(changed["policy"])
        with self.assertRaisesRegex(ValueError, "policy"):
            validate(changed)
        changed = copy.deepcopy(data)
        changed["target_profiles"]["faces"][self.first]["fit"][1] += 1
        with self.assertRaisesRegex(ValueError, "target profile evidence"):
            Catalog(changed)

    def test_held_out_collection_member_and_missing_inputs(self):
        native = self.root / "native.ttf"
        make_latin(native, "Native", italic=True)
        held = self.root / "held-out.ttc"
        collection(held, native, self.source)
        self.assertEqual(self.decide(font=held).reason, "missing_collection_face_index")
        self.assertEqual(self.decide(font=held, face_index=0).status, "preserve")
        pending = self.decide(font=held.read_bytes(), face_index=1)
        self.assertEqual(pending.reason, "missing_renderer_evidence")
        self.assertEqual(pending.evidence.proposal.face, self.first)
        observed = self.observations(pending, source_face=pending.source_face)
        self.assertEqual(
            self.decide(font=held, face_index=1, renderer=observed).status, "replace"
        )
        self.assertEqual(
            self.decide(font=held, face_index=2).reason, "unreadable_source_face"
        )
        self.assertEqual(self.decide(font=None).reason, "missing_source_font")
        self.assertEqual(self.decide(font=b"invalid").reason, "unreadable_source_face")
        self.assertEqual(
            self.decide(font=self.root / "absent.ttf").reason, "unreadable_source_font"
        )
        self.assertEqual(self.decide(catalog=None).reason, "missing_target_profiles")
        self.assertEqual(self.decide(locale="pl-Cyrl-PL").reason, "unsupported_script")
        self.assertEqual(self.decide(locale="en").ratio, 1.0)
        self.assertEqual(
            self.decide(locale="en", text="Ł").reason,
            "native_repertoire_but_missing_text",
        )

    def test_renderer_and_authored_style_are_required_for_replacement(self):
        observed = self.observations(self.decide())
        scenarios = (
            (
                {"renderer": replace(observed, available_faces=frozenset())},
                "inapplicable_renderer_evidence",
            ),
            (
                {"renderer": replace(observed, canvas=(1920, 1080))},
                "unqualified_renderer_or_canvas",
            ),
            (
                {
                    "renderer": replace(
                        observed, source=replace(observed.source, latin_text=None)
                    )
                },
                "unverified_source_text_glyphs",
            ),
            (
                {"renderer": replace(observed, targets=observed.targets[:1])},
                "unverified_target_selectors",
            ),
            (
                {"renderer": observed, "style": AssStyle("Original", -1, -1)},
                "authored_source_style_mismatch",
            ),
        )
        for options, reason in scenarios:
            with self.subTest(reason=reason):
                self.assertEqual(self.decide(**options).reason, reason)
        self.assertEqual(self.decide(size=0).reason, "invalid_authored_size")

    def test_cli_warm_build_keeps_bytes_and_input_times(self):
        files = [self.source, self.a, self.b, self.output]
        before = [(item.read_bytes(), item.stat().st_mtime_ns) for item in files]
        self.assertIn("0 analyzed, 3 cache hits", self.build())
        self.assertEqual(
            before, [(item.read_bytes(), item.stat().st_mtime_ns) for item in files]
        )

    def test_renderer_rejects_wrong_frame_extent_and_trailing_streams(self):
        renderer = {"canvas": [2, 2]}
        frames = zlib.compress(b"12345678")
        payload = {"frames": base64.b64encode(frames)}
        self.assertEqual(unpack_frames(payload, renderer, 2), (b"1234", b"5678"))
        for invalid in (frames[:-1], frames + zlib.compress(b"more")):
            with self.assertRaisesRegex(ValueError, "frame extent"):
                unpack_frames({"frames": base64.b64encode(invalid)}, renderer, 2)
        with self.assertRaisesRegex(ValueError, "frame extent"):
            unpack_frames(payload, renderer, 1)
