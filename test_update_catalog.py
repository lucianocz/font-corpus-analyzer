# SPDX-License-Identifier: AGPL-3.0-only
"""Integration checks with generated fonts and deterministic review fixtures."""

import copy
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from catalog_release import build_catalog, project
from font_catalog import CatalogError, output_lock
from runtime_lookup import (
    alias_candidates,
    applied_size,
    load_lookup,
    resolve_static,
    validate,
)
from test_analyze_fonts import collection, make_font, sha
from update_catalog import RELEASE, gzip_bytes, main, write_output


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sources = self.root / "fonts/sources"
        self.targets = self.root / "fonts/replacements"
        self.sources.mkdir(parents=True)
        self.targets.mkdir()
        self.output = self.root / "font-lookup.json.gz"
        self.cache = self.root / ".font-cache"
        self.options = [
            "--historical-v1",
            "--sources",
            str(self.sources),
            "--replacements",
            str(self.targets),
            "--output",
            str(self.output),
            "--cache-dir",
            str(self.cache),
        ]

    def cli(self, workers=1, *args):
        std, err = io.StringIO(), io.StringIO()
        with redirect_stdout(std), redirect_stderr(err):
            code = main([*self.options, "--workers", str(workers), *args])
        return code, std.getvalue(), err.getvalue()

    def test_incremental_cache_order_and_same_name_collision(self):
        one = self.sources / "01.ttf"
        make_font(one, family="Twin", missing="Ř")
        make_font(self.targets / "target.ttf", family="Any Target")
        original_source = sha(one), one.stat().st_mtime_ns
        self.assertEqual(self.cli(2)[0], 0)
        first = load_lookup(self.output)
        old_bytes, old_mtime = self.output.read_bytes(), self.output.stat().st_mtime_ns
        with patch(
            "update_catalog.inspect_payload", side_effect=AssertionError("cache missed")
        ):
            code, summary, errors = self.cli()
        self.assertEqual((code, errors), (0, ""))
        self.assertIn("0 analyzed, 2 cache hits", summary)
        self.assertEqual(
            (self.output.read_bytes(), self.output.stat().st_mtime_ns),
            (old_bytes, old_mtime),
        )
        two = self.sources / "02.ttf"
        make_font(two, family="Twin", version=2)
        code, summary, errors = self.cli()
        self.assertEqual((code, errors), (0, ""))
        self.assertIn("1 analyzed, 2 cache hits", summary)
        changed = load_lookup(self.output)
        self.assertEqual(
            changed["sources"][f"{sha(one)}:0"], first["sources"][f"{sha(one)}:0"]
        )
        self.assertEqual(changed["target_set_sha256"], first["target_set_sha256"])
        self.assertEqual(
            len(alias_candidates(changed, "  Ｔｗｉｎ ", weight=400, italic=False)), 2
        )
        self.assertEqual(resolve_static(changed, None)["status"], "unresolved")
        one_key, two_key = f"{sha(one)}:0", f"{sha(two)}:0"
        self.assertEqual(
            resolve_static(changed, one_key)["reason"], "no_reviewed_match"
        )
        self.assertEqual(resolve_static(changed, two_key)["status"], "preserve")
        warm = self.output.read_bytes()
        self.assertEqual(self.cli(2, "--cache-dir", str(self.root / "cold"))[0], 0)
        self.assertEqual(self.output.read_bytes(), warm)
        self.assertEqual((sha(one), one.stat().st_mtime_ns), original_source)

    def test_distinct_inputs_can_share_payload_bytes(self):
        source = self.sources / "original.ttf"
        make_font(source)
        (self.targets / "same-bytes.ttf").write_bytes(source.read_bytes())
        code, summary, errors = self.cli()
        self.assertEqual((code, errors), (0, ""))
        self.assertIn("1 analyzed", summary)
        config = load_lookup(self.output)
        self.assertEqual(config["counts"]["source_faces"], 1)
        self.assertEqual(config["counts"]["target_faces_scanned"], 1)

    def test_explicit_file_in_other_role_tree(self):
        container = self.targets / "dual-role.ttf"
        make_font(container)
        code, _, errors = self.cli(1, "--sources", str(container))
        self.assertEqual((code, errors), (0, ""))
        config = load_lookup(self.output)
        self.assertEqual(config["counts"]["source_faces"], 1)
        self.assertEqual(config["counts"]["target_faces_scanned"], 1)

    def test_collections_with_unknown_coverage(self):
        one, two = self.root / "good.ttf", self.root / "last-resort.ttf"
        make_font(one, family="Twin")
        make_font(two, family="Twin", last_resort=True)
        pack = self.sources / "multi.ttc"
        collection(pack, one, two)
        self.assertEqual(self.cli()[0], 0)
        indexed = load_lookup(self.output)
        self.assertEqual(
            resolve_static(indexed, f"{sha(pack)}:0")["status"], "preserve"
        )
        self.assertEqual(
            resolve_static(indexed, f"{sha(pack)}:1")["reason"],
            "unknown_native_coverage",
        )
        self.assertEqual(len(alias_candidates(indexed, "Twin")), 2)

    def test_bad_input_and_recovery_preserve_prior_output(self):
        first = self.sources / "first.ttf"
        make_font(first)
        self.assertEqual(self.cli()[0], 0)
        before = self.output.read_bytes()
        second = self.sources / "second.ttf"
        make_font(second, family="Second")
        broken = self.targets / "bad.otf"
        broken.write_bytes(b"not a font")
        code, _, errors = self.cli(2)
        self.assertEqual(code, 2)
        self.assertIn("bad.otf", errors)
        self.assertEqual(self.output.read_bytes(), before)
        broken.unlink()
        code, summary, errors = self.cli()
        self.assertEqual((code, errors), (0, ""))
        self.assertIn("0 analyzed, 2 cache hits", summary)
        self.assertEqual(load_lookup(self.output)["counts"]["preserve"], 2)

    def test_replace_failure_and_locked_output(self):
        make_font(self.sources / "one.ttf")
        self.assertEqual(self.cli()[0], 0)
        before = self.output.read_bytes()
        with (
            patch(
                "update_catalog.os.replace", side_effect=OSError("test replace failure")
            ),
            self.assertRaisesRegex(OSError, "test replace failure"),
        ):
            write_output(self.output, b"new")
        self.assertEqual(self.output.read_bytes(), before)
        self.assertEqual(list(self.root.glob("*.tmp")), [])
        with output_lock(self.output):
            code, _, error = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("Could not lock output", error)

    def test_cache_identity_change_and_rejected_seed(self):
        make_font(self.sources / "one.ttf")
        self.assertEqual(self.cli()[0], 0)
        bad = self.root / "bad-seed.json"
        bad.write_text("{}", encoding="utf-8")
        before = self.output.read_bytes()
        with patch("update_catalog.cache_identity", return_value="a" * 64):
            code, _, errors = self.cli(1, "--seed-analysis", str(bad))
            self.assertEqual(code, 2)
            self.assertIn("differs from the sealed version", errors)
            self.assertEqual(self.output.read_bytes(), before)
            code, summary, errors = self.cli()
        self.assertEqual((code, errors), (0, ""))
        self.assertIn("1 analyzed, 0 cache hits", summary)
        self.assertEqual(self.output.read_bytes(), before)

    def test_rejects_output_or_cache_inside_inputs(self):
        code, _, error = self.cli(1, "--output", str(self.sources / "x.json.gz"))
        self.assertEqual(code, 2)
        self.assertIn("outside both input", error)
        nested = self.targets / "cache"
        code, _, error = self.cli(1, "--cache-dir", str(nested))
        self.assertEqual(code, 2)
        self.assertFalse(nested.exists())

    def test_rejects_missing_inputs_and_cross_role_overlap_before_writing(self):
        original = self.sources / "original.ttf"
        make_font(original)
        nested = self.sources / "subdirectory"
        nested.mkdir()
        before = original.read_bytes(), original.stat().st_mtime_ns
        for extra, message in (
            (("--sources", str(self.root / "missing")), "existing"),
            (("--replacements", str(self.sources)), "overlap"),
            (("--replacements", str(nested)), "overlap"),
            (("--sources", str(self.sources.parent)), "overlap"),
            (("--cache-dir", str(self.output)), "cache directory"),
        ):
            with self.subTest(extra=extra):
                code, _, error = self.cli(1, *extra)
                self.assertEqual(code, 2)
                self.assertIn(message, error)
                self.assertFalse(self.output.exists())
                self.assertFalse(self.cache.exists())
        self.assertEqual((original.read_bytes(), original.stat().st_mtime_ns), before)

    def test_sealed_output_is_protected_after_rename(self):
        self.output.write_bytes(b"sealed fixture")
        with (
            patch("update_catalog.SEALED_OUTPUTS", {sha(self.output)}),
            self.assertRaisesRegex(CatalogError, "preserved historical"),
        ):
            write_output(self.output, b"other bytes")
        self.assertEqual(self.output.read_bytes(), b"sealed fixture")

    def test_refuses_output_hard_link_to_input(self):
        source = self.sources / "source.ttf"
        make_font(source)
        before = source.read_bytes()
        os.link(source, self.output)
        code, _, error = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("without links", error)
        self.assertEqual(source.read_bytes(), before)
        self.assertTrue(source.samefile(self.output))

    def test_requires_output_parent_and_usable_cache_directory(self):
        missing = self.root / "absent" / "x.json.gz"
        occupied = self.root / "existing file"
        occupied.write_text("keep", encoding="utf-8")
        for extra, message in (
            (("--output", str(missing)), "Output parent must be an existing directory"),
            (("--cache-dir", str(occupied)), "Supply a non-linked cache directory"),
            (
                ("--cache-dir", str(self.output) + ".lock"),
                "cannot be used as a cache directory",
            ),
        ):
            with self.subTest(extra=extra):
                code, _, error = self.cli(1, *extra)
                self.assertEqual(code, 2)
                self.assertIn(message, error)
        self.assertFalse(missing.parent.exists())
        self.assertFalse(self.output.exists())
        self.assertEqual(occupied.read_text(encoding="utf-8"), "keep")


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.release = json.loads(RELEASE.read_bytes())
        self.face, self.rule = next(
            (key, rule)
            for key, rule in self.release["rules"].items()
            if rule["disposition"] == "owner_readability_exception"
        )
        rule = self.rule
        self.target_faces = {
            key: {
                "aliases": [rule["target_family"].casefold()],
                "weight": rule["target_weight"],
                "italic": rule["italic"],
                "native_czech": True,
                "postscript": [rule["target_postscript"]],
                "class": "sans",
                "pitch": "proportional",
            }
            for key in rule["peers"]
        }
        self.sources = {
            self.face: {
                "aliases": [rule["source_family"].casefold()],
                "weight": rule["source_weight"],
                "italic": rule["italic"],
                "native_czech": False,
                "pitch": "proportional",
            }
        }

    def build(self):
        return build_catalog(
            self.sources, self.target_faces, self.target_faces, self.release
        )

    def test_owner_disposition_and_exact_request_checks(self):
        index = self.build()
        rule = self.rule
        self.assertEqual(rule["independent_readability"]["czech-small"], "marginal")
        self.assertFalse(rule["native_source_small_czech"])
        self.assertEqual(self.release["historical_release"], "withheld")
        request = {
            "weight": rule["source_weight"],
            "italic": rule["italic"],
            "size": 24,
            "style_bold": rule["source_style_bold"],
            "style_italic": -int(rule["italic"]),
            "renderer_id": self.release["renderer"]["image_id"],
            "canvas": self.release["renderer"]["canvas"],
            "peer_faces": rule["peers"],
        }
        decision = resolve_static(index, self.face, **request)
        self.assertEqual(decision["size"], 19)
        self.assertEqual(decision["evidence"], "owner_readability_exception")
        self.assertNotIn("scale_x", decision)
        self.assertNotIn("scale_y", decision)
        self.assertNotIn("spacing", decision)
        for override in (
            {"weight": 700},
            {"italic": True},
            {"size": 23},
            {"style_bold": -1},
            {"style_italic": -1},
            {"renderer_id": ""},
            {"canvas": (1920, 1080)},
            {"peer_faces": ()},
            {"peer_faces": [*rule["peers"], "a" * 64 + ":0"]},
        ):
            with self.subTest(override=override):
                self.assertEqual(
                    resolve_static(index, self.face, **(request | override))["status"],
                    "unresolved",
                )
        self.assertEqual(applied_size(1, 650), 1)
        self.assertEqual(applied_size(24, 830), 19)
        self.assertEqual(gzip_bytes(index)[:10].hex(), "1f8b08000000000002ff")

    def test_target_absence_and_recipe_consistency(self):
        before = self.build()
        self.target_faces.clear()
        index = self.build()
        self.assertNotEqual(index["target_set_sha256"], before["target_set_sha256"])
        self.assertEqual(
            index["sources"][self.face]["reason"], "required_targets_or_peers_missing"
        )
        self.assertEqual(len(self.release["rules"]), 9)
        for row in self.release["rules"].values():
            self.assertIn(row["target"], row["peers"])
            self.assertGreaterEqual(row["small_body_px"], 8)
            self.assertGreaterEqual(row["small_stroke_px"], 0.65)
            if row["disposition"] == "recovery_independently_clear":
                self.assertEqual(
                    set(row["independent_readability"].values()), {"clear"}
                )
        sweet = next(
            row
            for row in self.release["rules"].values()
            if row["source_family"] == "SweetLove"
        )
        self.assertEqual((sweet["target_bold"], sweet["inline_b"]), (-1, 900))
        self.assertGreater(len(sweet["peers"]), 1)

    def test_schema_refuses_invalid_selectors_and_stale_indexes(self):
        index = self.build()
        broken = copy.deepcopy(index)
        broken["sources"][self.face]["replacement"]["ratio_milli"] = 0
        with self.assertRaisesRegex(ValueError, "size ratio"):
            validate(broken)
        broken = copy.deepcopy(index)
        broken["schema_version"] = 2
        with self.assertRaisesRegex(ValueError, "schema version"):
            validate(broken)
        index["aliases"].clear()
        with self.assertRaisesRegex(ValueError, "name indexes"):
            validate(index)

    def test_unavailable_outline_metrics_remain_unknown(self):
        row = project(
            {
                "variant": {
                    "weight": 400,
                    "italic": False,
                    "ibm_family_class": None,
                    "panose": None,
                    "declared_fixed_pitch": None,
                },
                "names": {"family": [], "full": [], "postscript": []},
                "groups": dict.fromkeys(
                    ("wide_and_narrow", "digits", "czech_lowercase")
                ),
                "stroke_fill_runs_em": None,
                "coverage": {"compatible": None, "missing_preferred": None},
                "heights": {"x_height": {"measured_ink_height_em": None}},
                "fst_size_evidence": {"mean_hnx0_advance_em": None},
            }
        )
        self.assertIsNone(row["pitch"])
        self.assertIsNone(row["metrics"]["h_stroke_em"])
