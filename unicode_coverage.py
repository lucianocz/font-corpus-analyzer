# SPDX-License-Identifier: AGPL-3.0-only
"""Read validated native Unicode mappings for the multilingual companion."""

from bisect import bisect_left, bisect_right
from struct import iter_unpack, unpack_from

from font_metrics import FONT_ERRORS, glyph_order, outline_type
from native_cmap import ELIGIBLE, PREFERENCE

# Unicode noncharacters and UTF-16 surrogates are outside repertoire coverage.
EXCLUDED = sorted(
    [(0xD800, 0xDFFF), (0xFDD0, 0xFDEF)]
    + [(plane * 65536 + 0xFFFE, plane * 65536 + 0xFFFF) for plane in range(17)]
)


def subtract(ranges, holes):
    """Yield portions of sorted disjoint ranges outside sorted disjoint holes."""
    cursor = 0
    for start, end in ranges:
        while cursor < len(holes) and holes[cursor][1] < start:
            cursor += 1
        while cursor < len(holes) and holes[cursor][0] <= end:
            low, high = holes[cursor]
            if start < low:
                yield start, low - 1
            start = max(start, high + 1)
            if high > end:
                break
            cursor += 1
        if start <= end:
            yield start, end


def merged(ranges):
    result = []
    for start, end in ranges:
        if result and start == result[-1][1] + 1:
            result[-1][1] = end
        else:
            result.append([start, end])
    return result


def unicode_subtable(data):
    version, count = unpack_from(">HH", data)
    directory_end = 4 + 8 * count
    if version != 0 or count > 64 or directory_end > len(data):
        raise ValueError("Invalid cmap directory")
    entries = {}
    for platform, encoding, offset in iter_unpack(">HHI", data[4:directory_end]):
        entries.setdefault((platform, encoding), []).append(offset)
    key = next((key for key in PREFERENCE if key in entries), None)
    if key is None:
        return None, {"status": "no_unicode_cmap"}

    offsets = entries[key]
    offset = offsets[0]
    if offset < directory_end:
        raise ValueError("Invalid cmap subtable offset")
    kind = unpack_from(">H", data, offset)[0]
    evidence = {"platform": key[0], "encoding": key[1], "format": kind}
    if len(offsets) != 1 or ELIGIBLE.get(key) != kind:
        return None, dict(evidence, status="ineligible_unicode_cmap")

    length_code, length_offset = (">H", 2) if kind == 4 else (">I", 4)
    length = unpack_from(length_code, data, offset + length_offset)[0]
    if not 16 <= length <= len(data) - offset:
        raise ValueError("Invalid cmap subtable length")
    return memoryview(data)[offset : offset + length], dict(evidence, status="eligible")


def format_4_mappings(table):
    language, twice_count = unpack_from(">HH", table, 4)
    count = twice_count // 2
    glyph_array = 16 + 8 * count
    if language or twice_count % 2 or not count or glyph_array > len(table):
        raise ValueError("Invalid cmap format 4 header")
    ends = unpack_from(f">{count}H", table, 14)
    starts = unpack_from(f">{count}H", table, 16 + 2 * count)
    deltas = unpack_from(f">{count}h", table, 16 + 4 * count)
    offsets = unpack_from(f">{count}H", table, 16 + 6 * count)
    if ends[-1] != 0xFFFF:
        raise ValueError("Missing cmap format 4 sentinel")

    previous = -1
    for index, (start, end, delta, offset) in enumerate(
        zip(starts, ends, deltas, offsets, strict=True)
    ):
        if not previous < start <= end:
            raise ValueError("Invalid cmap format 4 sequence")
        previous = end
        # A standalone terminal U+FFFF segment contributes no Unicode scalar.
        # Ignore its unused offset, as the verified FreeType reader does.
        if start == end == 0xFFFF:
            continue
        first = 16 + 6 * count + 2 * index + offset
        if offset:
            last = first + 2 * (end - start + 1)
            if offset % 2 or first < glyph_array or last > len(table):
                raise ValueError("Invalid cmap format 4 glyph array offset")
            for point, (gid,) in enumerate(iter_unpack(">H", table[first:last]), start):
                if gid:
                    yield point, (gid + delta) & 0xFFFF
        else:
            for point in range(start, end + 1):
                yield point, (point + delta) & 0xFFFF


def format_12_ranges(table, count, invalid, points, sample):
    _, reserved, _, language, groups = unpack_from(">HHIII", table)
    if reserved or language or 16 + 12 * groups > len(table):
        raise ValueError("Invalid cmap format 12 header")
    previous = -1
    points = sorted(points)
    invalid = sorted(invalid)
    for start, end, gid in iter_unpack(">III", table[16 : 16 + 12 * groups]):
        if not previous < start <= end <= 0x10FFFF:
            raise ValueError("Invalid cmap format 12 sequence")
        previous = end
        lo = max(start, start + 1 - gid)
        hi = min(end, start + count - 1 - gid)
        if lo > hi:
            continue
        first_invalid = bisect_left(invalid, gid + lo - start)
        after_invalid = bisect_right(invalid, gid + hi - start)
        bad_points = (start + bad - gid for bad in invalid[first_invalid:after_invalid])
        for first, last in subtract([(lo, hi)], [(p, p) for p in bad_points]):
            for point in points[
                bisect_left(points, first) : bisect_right(points, last)
            ]:
                sample[point] = gid + point - start
            yield first, last


def format_4_ranges(table, count, invalid, points, sample):
    for point, gid in format_4_mappings(table):
        if 0 < gid < count and gid not in invalid:
            if point in points:
                sample[point] = gid
            yield point, point


def inspect_unicode(font, chars=""):
    """Return native ranges, cmap evidence and requested exact glyph IDs."""
    try:
        if font["head"].flags & (1 << 14):
            return None, {"status": "last_resort"}, {}
        if "cmap" not in font:
            return None, {"status": "missing"}, {}
        table, evidence = unicode_subtable(font.getTableData("cmap"))
        if table is None:
            return None, evidence, {}
        count = font["maxp"].numGlyphs
        if not 1 <= count <= 65535:
            raise ValueError("Invalid glyph count")
        post = font.get("post")
        order = glyph_order(font, post, count, outline_type(font))
        font.setGlyphOrder(order)
        original = getattr(post, "mapping", {})
        invalid = {
            i
            for i, name in enumerate(order)
            if i and original.get(name, name) == ".notdef"
        }
        extract = format_12_ranges if evidence["format"] == 12 else format_4_ranges
        sample = {}
        ranges = extract(table, count, invalid, set(map(ord, chars)), sample)
        return merged(subtract(ranges, EXCLUDED)), evidence, sample
    except FONT_ERRORS as error:
        return None, {"status": "unreadable", "error_type": type(error).__name__}, {}
