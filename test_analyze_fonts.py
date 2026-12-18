"""Behavior checks using generated fonts and disposable checkpoint files."""

import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import warnings
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from math import sqrt
from pathlib import Path
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont, TTLibError, newTable
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

import analyze_fonts
from analyze_fonts import MAX_BYTES, inspect_face, main
from font_catalog import CatalogError, checkpoint, output_lock, read_catalog
from font_policy import CANDIDATES, PREFERRED, REQUIRED
from ink_metrics import OutlinePen, cut_widths, measure

SCRIPT = Path(analyze_fonts.__file__)


def add_rectangle(pen, x, y, width, height, reverse=False):
    points = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
    if reverse:
        points.reverse()
    pen.moveTo(points[0])
    for point in points[1:]:
        pen.lineTo(point)
    pen.closePath()


def make_font(
    path,
    *,
    family="Arial",
    postscript="ArialMT",
    weight=400,
    italic=False,
    version=1,
    missing="",
    last_resort=False,
    variable=False,
    cff=False,
    flavor=None,
    cmap_format=None,
    unsupported_priority=False,
):
    chars = sorted(set(REQUIRED + PREFERRED + "\u0301") - set(missing))
    cmap = {ord(char): f"uni{ord(char):04X}" for char in chars}
    order = [".notdef", *cmap.values()]
    builder = FontBuilder(1000, isTTF=not cff)
    builder.font.recalcTimestamp = False
    builder.font["head"].created = builder.font["head"].modified = 3_600_000_000
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(cmap)
    if cmap_format == 13:
        subtable = CmapSubtable.newSubtable(13)
        subtable.platformID, subtable.platEncID, subtable.language = 0, 6, 0
        subtable.cmap = cmap
        builder.font["cmap"].tables = [subtable]
    if unsupported_priority:
        subtable = CmapSubtable.newSubtable(13)
        subtable.platformID, subtable.platEncID, subtable.language = 0, 6, 0
        subtable.cmap = cmap
        builder.font["cmap"].tables.append(subtable)
    horizontal = {}
    glyphs = {}
    for name in order:
        advance = 300 if name == "uni0020" else 600
        top = 500 if name == "uni0078" else 700
        baseline = -150 if name in {"uni0067", "uni006A", "uni0079"} else 0
        pen = T2CharStringPen(advance, None) if cff else TTGlyphPen(None)
        if name == "uni0048":
            # A frame with a counter checks signed area, winding, and both ink runs.
            add_rectangle(pen, 50, baseline, 500, top - baseline)
            add_rectangle(pen, 150, 100, 300, 500, reverse=True)
        elif name not in {".notdef", "uni0020", "uni00A0"}:
            add_rectangle(pen, 50, baseline, 500, top - baseline)
        glyphs[name] = pen.getCharString() if cff else pen.glyph()
        horizontal[name] = (
            advance,
            50 if name not in {".notdef", "uni0020", "uni00A0"} else 0,
        )
    if cff:
        builder.setupCFF(
            postscript, {"FullName": family, "FamilyName": family}, glyphs, {}
        )
    else:
        builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(horizontal)
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable(
        {
            "familyName": family,
            "styleName": "Regular",
            "fullName": family,
            "version": f"Version {version}.0",
            "psName": postscript,
        }
    )
    builder.font["name"].setName("fixtures/filename.ttf", 4, 3, 1, 0x0405)
    builder.setupOS2(
        version=4,
        sTypoAscender=800,
        sTypoDescender=-200,
        sTypoLineGap=80,
        usWinAscent=900,
        usWinDescent=250,
        usWeightClass=weight,
        fsSelection=0x80 | (1 if italic else 0),
        sxHeight=510,
        sCapHeight=710,
    )
    builder.setupPost()
    if last_resort:
        builder.font["head"].flags |= 1 << 14
    if italic:
        builder.font["head"].macStyle |= 2
    if variable:
        builder.setupFvar(
            [("wght", 100, weight, 900, "Weight")],
            [{"location": {"wght": 700}, "stylename": "Bold"}],
        )
        gvar = newTable("gvar")
        gvar.version = 1
        gvar.reserved = 0
        gvar.variations = {name: [] for name in order}
        builder.font["gvar"] = gvar
    builder.font.flavor = flavor
    builder.save(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collection(path, *fonts):
    table = TTCollection()
    try:
        table.fonts = [TTFont(font) for font in fonts]
        table.save(path)
    finally:
        table.close()


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.fonts = self.root / "private-source"
        self.fonts.mkdir()
        self.output = self.root / "lookup.json"

    def run_cli(
        self, inputs, *, workers=1, output=None, expected=0, real_process=False
    ):
        command = ["--output", str(output or self.output), "--workers", str(workers)]
        for source, path in inputs:
            command.extend(("--input", source, str(path)))
        if real_process:
            result = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), *command],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            code, stderr = result.returncode, result.stderr
        else:
            stderr = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(stderr):
                code = main(command)
            stderr = stderr.getvalue()
        self.assertEqual(expected, code, stderr)
        return stderr

    def test_recursive_dedup_by_payload_and_deterministic_worker_output(self):
        first = self.fonts / "regular.ttf"
        make_font(first)
        sub = self.fonts / "nested"
        sub.mkdir()
        alias = sub / "duplicate.TTF"
        alias.write_bytes(first.read_bytes())
        alternate = sub / "same-name.ttf"
        make_font(alternate, version=2)
        original = {
            path: (sha(path), path.stat().st_mtime_ns)
            for path in (first, alias, alternate)
        }

        self.run_cli(
            [("anime", self.fonts), ("windows", first)], workers=2, real_process=True
        )
        other = self.root / "single.json"
        self.run_cli([("windows", first), ("anime", self.fonts)], output=other)
        self.assertEqual(other.read_bytes(), self.output.read_bytes())
        data = read(self.output)
        self.assertEqual(2, len(data["files"]))
        self.assertEqual(2, len(data["faces"]))
        self.assertEqual(
            ["anime", "windows"], data["files"][sha(first)]["source_kinds"]
        )
        self.assertTrue(data["faces"][f"{sha(first)}:0"]["replacement_candidate"])
        self.assertFalse(data["faces"][f"{sha(alternate)}:0"]["replacement_candidate"])
        self.assertEqual(
            original, {path: (sha(path), path.stat().st_mtime_ns) for path in original}
        )
        text = self.output.read_text(encoding="utf-8")
        for secret in (
            "private-source",
            "filename.ttf",
            "duplicate.TTF",
            "same-name.ttf",
        ):
            self.assertNotIn(secret, text)

    def test_incremental_reuses_records_and_updates_candidate_provenance(self):
        first = self.fonts / "first.ttf"
        second = self.fonts / "second.ttf"
        make_font(first)
        make_font(second, family="Uncurated", postscript="Uncurated")
        self.run_cli([("anime", first), ("anime", second)])
        before = read(self.output)["faces"]
        with patch(
            "analyze_fonts.inspect_container",
            side_effect=AssertionError("unexpected analysis"),
        ):
            self.run_cli([("windows", first)])
            current = self.output.read_bytes()
            self.run_cli([("windows", first)])
        self.assertEqual(current, self.output.read_bytes())
        after = read(self.output)["faces"]
        self.assertEqual(before[f"{sha(second)}:0"], after[f"{sha(second)}:0"])
        self.assertTrue(after[f"{sha(first)}:0"].pop("replacement_candidate"))
        self.assertFalse(before[f"{sha(first)}:0"].pop("replacement_candidate"))
        self.assertEqual(before[f"{sha(first)}:0"], after[f"{sha(first)}:0"])

    def test_last_scan_distinguishes_current_windows_inputs_from_historical_candidates(
        self,
    ):
        target = self.fonts / "replaced.ttf"
        make_font(target)
        old_key = f"{sha(target)}:0"
        self.run_cli([("windows", target)])
        self.assertEqual(
            [old_key], read(self.output)["last_scan"]["candidate_face_keys"]
        )

        make_font(target, version=2)
        new_key = f"{sha(target)}:0"
        self.run_cli([("windows", target)])
        catalog = read(self.output)
        self.assertTrue(catalog["faces"][old_key]["replacement_candidate"])
        self.assertTrue(catalog["faces"][new_key]["replacement_candidate"])
        self.assertEqual([new_key], catalog["last_scan"]["candidate_face_keys"])

        self.run_cli([("anime", target)])
        catalog = read(self.output)
        self.assertEqual([], catalog["last_scan"]["candidate_face_keys"])
        self.assertEqual(
            {sha(target): ["anime"]}, catalog["last_scan"]["source_kinds_by_sha256"]
        )
        self.assertTrue(catalog["faces"][new_key]["replacement_candidate"])

    def test_each_font_warning_is_evidence_independent_of_inherited_filter(self):
        for version in (1, 2):
            make_font(self.fonts / f"{version}.ttf", version=version)

        def warning_face(*args):
            warnings.warn("synthetic decoder warning", UserWarning, stacklevel=1)
            return inspect_face(*args)

        other = self.root / "warnings.json"
        with patch("analyze_fonts.inspect_face", side_effect=warning_face):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.run_cli([("anime", self.fonts)])
            with warnings.catch_warnings():
                warnings.simplefilter("once")
                self.run_cli([("anime", self.fonts)], output=other)

        self.assertEqual(self.output.read_bytes(), other.read_bytes())
        for face in read(self.output)["faces"].values():
            self.assertIn("fonttools:warning", face["issues"])

    def test_collection_invalid_face_and_malformed_file_are_isolated_and_retried(self):
        first = self.root / "regular.ttf"
        second = self.root / "bold.ttf"
        make_font(first)
        make_font(second, postscript="Arial-BoldMT", weight=700)
        complete = self.fonts / "two.ttc"
        collection(complete, first, second)
        broken = self.fonts / "partial.ttc"
        raw = bytearray(complete.read_bytes())
        struct.pack_into(">I", raw, 16, len(raw) + 32)
        broken.write_bytes(raw)
        damaged = self.fonts / "invalid.otf"
        damaged.write_bytes(b"corrupt")
        stderr = self.run_cli([("windows", self.fonts)], expected=1)
        self.assertIn("invalid.otf", stderr)
        self.assertIn("[face 1]", stderr)
        data = read(self.output)
        self.assertEqual(3, len(data["faces"]))
        one, two = (data["faces"][f"{sha(complete)}:{i}"] for i in range(2))
        self.assertEqual(
            (400, 700), (one["variant"]["weight"], two["variant"]["weight"])
        )
        self.assertFalse(one["replacement_candidate"] or two["replacement_candidate"])
        self.assertEqual([], data["last_scan"]["candidate_face_keys"])
        self.assertEqual([], data["files"][sha(complete)]["errors"])
        self.assertEqual("face", data["files"][sha(broken)]["errors"][0]["stage"])
        self.assertEqual("container", data["files"][sha(damaged)]["errors"][0]["stage"])
        original = data["faces"][f"{sha(broken)}:0"]
        from analyze_fonts import inspect_container

        with patch("analyze_fonts.inspect_container", wraps=inspect_container) as spy:
            self.run_cli([("windows", broken)], expected=1)
        self.assertEqual({0}, spy.call_args.args[0][1])
        self.assertEqual(original, read(self.output)["faces"][f"{sha(broken)}:0"])

    def test_coverage_reports_nfc_missing_preferred_and_unknown(self):
        absent = self.fonts / "missing.ttf"
        excluded = self.fonts / "last-resort.ttf"
        fmt13 = self.fonts / "format13.ttf"
        preferred13 = self.fonts / "preferred13.ttf"
        make_font(absent, missing="á\u2011")
        make_font(excluded, last_resort=True)
        make_font(fmt13, cmap_format=13)
        make_font(preferred13, unsupported_priority=True)
        self.run_cli([("windows", self.fonts)])
        data = read(self.output)
        self.assertEqual(
            (112, 11, 47), (len(REQUIRED), len(PREFERRED), len(CANDIDATES))
        )
        self.assertEqual(
            "unsupported_language", data["coverage_profile"]["other_language_status"]
        )
        record = data["faces"][f"{sha(absent)}:0"]
        self.assertEqual("á", record["coverage"]["missing_required"])
        self.assertEqual("\u2011", record["coverage"]["missing_preferred"])
        self.assertEqual("á", record["coverage"]["decomposed_only"])
        self.assertFalse(record["replacement_candidate"])
        for path, reason in (
            (excluded, "last_resort"),
            (fmt13, "ineligible_unicode_cmap"),
            (preferred13, "ineligible_unicode_cmap"),
        ):
            record = data["faces"][f"{sha(path)}:0"]
            self.assertEqual("unknown", record["coverage"]["status"])
            self.assertEqual(reason, record["coverage"]["cmap"]["status"])
            self.assertIsNone(record["coverage"]["compatible"])
            self.assertIsNone(record["groups"]["czech_lowercase"])

    def test_native_format_12_and_preferred_only_gap(self):
        target = self.fonts / "format12.ttf"
        make_font(target, missing="\u2011")
        with TTFont(target) as font:
            subtable = CmapSubtable.newSubtable(12)
            subtable.platformID, subtable.platEncID, subtable.language = 3, 10, 0
            subtable.cmap = dict(font.getBestCmap())
            subtable.cmap[0x1F600] = subtable.cmap[ord("H")]
            font["cmap"].tables.append(subtable)
            font.save(target)
        self.run_cli([("windows", target)])
        face = read(self.output)["faces"][f"{sha(target)}:0"]
        self.assertEqual(12, face["coverage"]["cmap"]["format"])
        self.assertEqual("\u2011", face["coverage"]["missing_preferred"])
        self.assertTrue(face["coverage"]["compatible"])
        self.assertTrue(face["replacement_candidate"])

    def test_format_12_out_of_range_glyph_does_not_count_as_native(self):
        target = self.fonts / "format12.ttf"
        make_font(target)
        with TTFont(target) as font:
            subtable = CmapSubtable.newSubtable(12)
            subtable.platformID, subtable.platEncID, subtable.language = 3, 10, 0
            subtable.cmap = {ord("H"): font.getBestCmap()[ord("H")]}
            font["cmap"].tables.append(subtable)
            buffer = BytesIO()
            font.save(buffer)
            raw = bytearray(buffer.getvalue())
        with TTFont(BytesIO(raw), lazy=True) as font:
            start = font.reader.tables["cmap"].offset
            count = struct.unpack_from(">H", raw, start + 2)[0]
            for i in range(count):
                platform, encoding, offset = struct.unpack_from(
                    ">HHI", raw, start + 4 + 8 * i
                )
                if (platform, encoding) == (3, 10):
                    struct.pack_into(">I", raw, start + offset + 24, 0xFFFF)
                    break
            else:
                self.fail("Synthetic format 12 table missing")
        target.write_bytes(raw)
        self.run_cli([("anime", target)])
        face = read(self.output)["faces"][f"{sha(target)}:0"]
        self.assertEqual(REQUIRED, face["coverage"]["missing_required"])

    def test_static_visual_evidence_and_cff_collection_woff_variable(self):
        ttf = self.fonts / "fixture.ttf"
        otf = self.fonts / "fixture.otf"
        otc = self.fonts / "fixture.otc"
        woff = self.fonts / "fixture.woff"
        variable = self.fonts / "variable.ttf"
        false_alias = self.fonts / "false-alias.ttf"
        make_font(ttf)
        make_font(otf, cff=True)
        collection(otc, otf)
        make_font(woff, flavor="woff")
        make_font(variable, variable=True)
        make_font(false_alias, postscript="Arial-Impostor")
        self.run_cli([("windows", self.fonts)])
        data = read(self.output)
        face = data["faces"][f"{sha(ttf)}:0"]
        self.assertEqual(0.51, face["heights"]["x_height"]["declared_em"])
        self.assertEqual(
            {"em": 0.51, "source": "os2"}, face["fst_size_evidence"]["x_height"]
        )
        self.assertEqual(0.6, face["fst_size_evidence"]["mean_hnx0_advance_em"])
        self.assertEqual(0.5, face["heights"]["x_height"]["measured_top_em"])
        self.assertEqual(0.7, face["heights"]["cap_height"]["measured_ink_height_em"])
        self.assertEqual(0.1, face["stroke_fill_runs_em"]["H"]["horizontal"]["median"])
        self.assertEqual(
            -0.15, face["groups"]["czech_lowercase"]["ink_bottom_em"]["min"]
        )
        self.assertAlmostEqual(
            0.2,
            face["groups"]["fst_width_reference"]["signed_area_magnitude_em2"]["min"],
        )
        self.assertEqual(0.3, face["spacing"]["space_advance_em"])
        self.assertTrue(face["spacing"]["equal_digit_advances"])
        self.assertGreater(
            face["samples"]["basic_dialogue"]["positioned_ink_box_em"]["width"], 2
        )
        self.assertEqual("unavailable", data["renderer_calibration"]["status"])
        for path in (otf, otc):
            record = data["faces"][f"{sha(path)}:0"]
            self.assertEqual("cff", record["outline_format"])
            self.assertEqual(0.7, record["heights"]["cap_height"]["measured_top_em"])
        self.assertEqual("woff", data["files"][sha(woff)]["format"])
        self.assertFalse(data["faces"][f"{sha(woff)}:0"]["replacement_candidate"])
        variable_face = data["faces"][f"{sha(variable)}:0"]
        self.assertTrue(variable_face["variation"]["is_variable"])
        self.assertEqual("wght", variable_face["variation"]["axes"][0]["tag"])
        self.assertEqual(1, variable_face["variation"]["named_instance_count"])
        self.assertEqual(0.7, variable_face["heights"]["cap_height"]["measured_top_em"])
        self.assertFalse(variable_face["replacement_candidate"])
        self.assertFalse(
            data["faces"][f"{sha(false_alias)}:0"]["replacement_candidate"]
        )

    def test_fst_size_proxies_reject_outliers_and_keep_outline_extents(self):
        target = self.fonts / "outliers.ttf"
        make_font(target)
        with TTFont(target) as font:
            for character, baseline, height in (("x", -500, 300), ("H", 0, 3000)):
                name = font.getBestCmap()[ord(character)]
                pen = TTGlyphPen(None)
                add_rectangle(pen, 50, baseline, 500, height)
                font["glyf"][name] = pen.glyph()
            font["OS/2"].sxHeight = 0
            font["OS/2"].sCapHeight = 3000
            font["hmtx"].metrics[font.getBestCmap()[ord("0")]] = (5000, 50)
            font.save(target)

        self.run_cli([("anime", target)])
        face = read(self.output)["faces"][f"{sha(target)}:0"]
        self.assertEqual(0.3, face["heights"]["x_height"]["measured_ink_height_em"])
        self.assertEqual(3.0, face["heights"]["cap_height"]["measured_ink_height_em"])
        for height in face["heights"].values():
            self.assertIsNone(height["measured_top_em"])
            self.assertIsNone(height["declared_em"])
        self.assertEqual(
            5.0, face["groups"]["fst_width_reference"]["advance_em"]["max"]
        )
        self.assertEqual(
            {"x_height": None, "cap_height": None, "mean_hnx0_advance_em": None},
            face["fst_size_evidence"],
        )

    def test_woff_directory_expansion_limit_is_checked_before_inflate(self):
        target = self.fonts / "oversize.woff"
        make_font(target, flavor="woff")
        raw = bytearray(target.read_bytes())
        struct.pack_into(">I", raw, 44 + 12, MAX_BYTES + 1)
        target.write_bytes(raw)

        with patch(
            "analyze_fonts.zlib.decompressobj",
            side_effect=AssertionError("unexpected inflate"),
        ):
            stderr = self.run_cli([("anime", target)], expected=1)
        self.assertIn("WOFF table directory exceeds the 64 MiB SFNT limit", stderr)
        self.assertEqual(
            "FontSizeError",
            read(self.output)["files"][sha(target)]["errors"][0]["error_type"],
        )

    def test_corrupt_woff_is_isolated(self):
        target = self.fonts / "damaged.woff"
        valid = self.fonts / "valid.ttf"
        make_font(target, flavor="woff")
        make_font(valid)
        raw = bytearray(target.read_bytes())
        count = struct.unpack_from(">H", raw, 12)[0]
        for index in range(count):
            _, offset, compressed, original, _ = struct.unpack_from(
                ">4sIIII", raw, 44 + 20 * index
            )
            if compressed < original:
                raw[offset] = 0
                break
        else:
            self.fail("Synthetic WOFF did not contain a compressed table")
        target.write_bytes(raw)
        stderr = self.run_cli([("anime", self.fonts)], expected=1)
        self.assertIn("Unreadable compressed WOFF table", stderr)
        data = read(self.output)
        self.assertEqual("container", data["files"][sha(target)]["errors"][0]["stage"])
        self.assertEqual({f"{sha(valid)}:0"}, data["faces"].keys())

    def test_curved_ink_and_transformed_components(self):
        class Arch:
            @staticmethod
            def draw(pen):
                pen.moveTo((0, 0))
                pen.curveTo((0, 100), (100, 100), (100, 0))
                pen.closePath()

        class Component:
            @staticmethod
            def draw(pen):
                pen.addComponent("arch", (2, 0, 0, 1, 25, -10))

        bounds, area, runs = measure(
            {"component": Component(), "arch": Arch()},
            "component",
            want_horizontal=True,
            want_vertical=True,
        )
        self.assertEqual((25, -10, 225, 65), bounds)
        self.assertEqual(12000, area)
        self.assertEqual(2, len(runs["horizontal"]))
        self.assertTrue(all(0 < width < 200 for width in runs["horizontal"]))
        self.assertTrue(all(70 < width < 75 for width in runs["vertical"]))

        recording = OutlinePen({})
        Arch.draw(recording)
        near_tangent = 74.995
        t = (1 - sqrt(1 - near_tangent / 75)) / 2
        expected = 100 - 2 * (300 * t**2 - 200 * t**3)
        widths = cut_widths(recording, axis=1, cuts=[75, near_tangent])
        self.assertEqual(1, len(widths))
        self.assertAlmostEqual(expected, widths[0], places=6)

    def test_checkpoint_recovers_when_later_replace_fails(self):
        paths = []
        for version in range(3):
            path = self.fonts / f"{version}.ttf"
            make_font(path, version=version)
            paths.append(path)
        count = 0
        from os import replace

        def fail_second(source, target):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError("simulated replace failure")
            return replace(source, target)

        with patch("font_catalog.os.replace", side_effect=fail_second):
            self.run_cli([("anime", self.fonts)], expected=2)
        saved = read(self.output)
        self.assertEqual(2, len(saved["faces"]))
        self.assertIsNone(saved["last_scan"])
        self.assertEqual([], list(self.root.glob("*.tmp")))
        self.run_cli([("anime", self.fonts)])
        self.assertEqual(
            {f"{sha(path)}:0" for path in paths}, read(self.output)["faces"].keys()
        )

    def test_intermediate_checkpoint_retains_previous_scan_through_recovery(self):
        for version in range(3):
            make_font(self.fonts / f"{version}.ttf", version=version)
        first = min(self.fonts.iterdir(), key=sha)
        first_key = f"{sha(first)}:0"
        with patch(
            "analyze_fonts.inspect_face", side_effect=TTLibError("simulated failure")
        ):
            self.run_cli([("windows", first)], expected=1)
        previous = read(self.output)["last_scan"]
        self.assertEqual([], previous["candidate_face_keys"])

        from os import replace

        # Fail when the new completed-scan index would be stored.
        attempts = iter((False, True))

        def replace_once(source, target):
            if next(attempts):
                raise OSError("simulated")
            return replace(source, target)

        with patch("font_catalog.os.replace", side_effect=replace_once):
            self.run_cli([("windows", self.fonts)], expected=2)

        checkpoint_data, _ = read_catalog(self.output)
        self.assertTrue(checkpoint_data["faces"][first_key]["replacement_candidate"])
        self.assertEqual(previous, checkpoint_data["last_scan"])
        self.run_cli([("windows", self.fonts)])
        self.assertEqual(3, len(read(self.output)["last_scan"]["candidate_face_keys"]))

    def test_refuses_incompatible_or_unrelated_output_and_font_path(self):
        first = self.fonts / "first.ttf"
        make_font(first)
        digest = sha(first)
        for payload in (
            b"unrelated",
            b'{"schema_version": 2}',
            b'{"files":{},"files":{}}',
        ):
            self.output.write_bytes(payload)
            self.run_cli([("anime", first)], expected=2)
            self.assertEqual(payload, self.output.read_bytes())
        self.output.unlink()
        self.run_cli([("anime", first)])
        for field in ("schema_version", "analyzer_version", "fonttools_version"):
            data = read(self.output)
            data[field] = "incompatible"
            self.output.write_text(json.dumps(data), encoding="utf-8")
            self.assertIn(field, self.run_cli([("anime", first)], expected=2))
            self.output.unlink()
            self.run_cli([("anime", first)])
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as stopped:
            main(["--input", "anime", str(first), "--output", str(first)])
        self.assertEqual(2, stopped.exception.code)
        self.assertEqual(digest, sha(first))

    def test_output_hard_link_to_input_is_rejected(self):
        target = self.fonts / "protected.ttf"
        make_font(target)
        digest = sha(target)
        before = target.stat().st_mtime_ns
        try:
            self.output.hardlink_to(target)
        except OSError as error:
            self.skipTest(f"Filesystem does not support hard links: {error}")
        self.run_cli([("anime", target)], expected=2)
        self.assertTrue(self.output.samefile(target))
        self.assertEqual((digest, before), (sha(target), target.stat().st_mtime_ns))

    def test_single_writer_and_atomic_replace_does_not_touch_previous_output(self):
        catalog, exists = read_catalog(self.output)
        self.assertFalse(exists)
        checkpoint(self.output, catalog)
        original = self.output.read_bytes()
        with output_lock(self.output), ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.try_lock)
            with self.assertRaises(CatalogError):
                future.result()
        with (
            patch("font_catalog.os.replace", side_effect=OSError("simulated")),
            self.assertRaises(OSError),
        ):
            checkpoint(self.output, catalog)
        self.assertEqual(original, self.output.read_bytes())
        self.assertEqual([], list(self.root.glob("*.tmp")))

    def try_lock(self):
        with output_lock(self.output):
            return True


if __name__ == "__main__":
    unittest.main()
