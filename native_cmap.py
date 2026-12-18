"""Read only sampled glyph IDs from the eligible FST-001 Unicode cmap."""

from bisect import bisect_left, bisect_right
from struct import iter_unpack, unpack_from

PREFERENCE = ((3, 10), (0, 6), (0, 4), (3, 1), (0, 3), (0, 2), (0, 1), (0, 0))
ELIGIBLE = {(3, 10): 12, (0, 4): 12, (3, 1): 4, (0, 3): 4}


def lookup(data, sample):
    """Return (sampled codepoint -> glyph ID, evidence). A null map is unknown."""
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

    length = (
        unpack_from(">H", data, offset + 2)[0]
        if kind == 4
        else unpack_from(">I", data, offset + 4)[0]
    )
    if not 16 <= length <= len(data) - offset:
        raise ValueError("Invalid cmap subtable length")
    points = sorted(set(map(ord, sample)))
    table = data[offset : offset + length]
    glyphs = format_4(table, points) if kind == 4 else format_12(table, points)
    return glyphs, dict(evidence, status="eligible")


def format_12(table, points):
    _, reserved, _, language, count = unpack_from(">HHIII", table)
    if reserved or language or count > 8192 or 16 + 12 * count > len(table):
        raise ValueError("Invalid cmap format 12 header")
    glyphs = {}
    previous = -1
    for start, end, first_id in iter_unpack(">III", table[16 : 16 + 12 * count]):
        if not previous < start <= end <= 0x10FFFF:
            raise ValueError("Invalid cmap format 12 sequence")
        previous = end
        for point in points[bisect_left(points, start) : bisect_right(points, end)]:
            glyphs[point] = first_id + point - start
    return glyphs


def format_4(table, points):
    language, twice_count = unpack_from(">HH", table, 4)
    count = twice_count // 2
    glyph_array = 16 + 8 * count
    if (
        language
        or twice_count % 2
        or not 1 <= count <= 4096
        or glyph_array > len(table)
    ):
        raise ValueError("Invalid cmap format 4 header")
    ends = unpack_from(f">{count}H", table, 14)
    starts = unpack_from(f">{count}H", table, 16 + 2 * count)
    deltas = unpack_from(f">{count}h", table, 16 + 4 * count)
    offsets = unpack_from(f">{count}H", table, 16 + 6 * count)
    if ends[-1] != 0xFFFF or starts[-1] != 0xFFFF:
        raise ValueError("Missing cmap format 4 sentinel")

    glyphs = {}
    previous = -1
    for index, (start, end, delta, offset) in enumerate(
        zip(starts, ends, deltas, offsets, strict=True)
    ):
        if not previous < start <= end:
            raise ValueError("Invalid cmap format 4 sequence")
        previous = end
        first_id_offset = 16 + 6 * count + 2 * index + offset
        if offset and (
            offset % 2
            or first_id_offset < glyph_array
            or first_id_offset + 2 * (end - start + 1) > len(table)
        ):
            raise ValueError("Invalid cmap format 4 glyph array offset")
        for point in points[bisect_left(points, start) : bisect_right(points, end)]:
            raw_id = point
            if offset:
                raw_id = unpack_from(
                    ">H", table, first_id_offset + 2 * (point - start)
                )[0]
                if raw_id == 0:
                    continue
            glyphs[point] = (raw_id + delta) & 0xFFFF
    return glyphs
