# SPDX-License-Identifier: AGPL-3.0-only
"""Frozen width-first portable Latin ranking at integer ASS sizes."""

from statistics import median_low

from latin_profiles import BASES, BRIDGES, STEMS, UNIT
from runtime_lookup import alias_key, applied_size

POLICY = {
    "id": "latin-static-outline-width-first-2",
    "script": "Latn",
    "bridges": list(BRIDGES),
    "base_sizes": list(BASES),
    "ratio": [650, 1650, 5],
    "width_median_ppm": 180_000,
    "width_loss_ppm": 220_000,
    "small_body_px100": 800,
    "small_stem_px100": 65,
    "widening_percent": 60,
    "stem_mass_percent": 30,
    "height_permille": 55,
    "class_mismatch_ppm": 150_000,
    "unknown_class_ppm": 95_000,
    "decorative_mismatch_ppm": 12_000,
}
GRID = {}
for ratio in range(POLICY["ratio"][0], POLICY["ratio"][1] + 1, POLICY["ratio"][2]):
    vector = tuple(applied_size(size, ratio) for size in BASES)
    if vector not in GRID or abs(ratio - 1000) < abs(GRID[vector] - 1000):
        GRID[vector] = ratio


def line(glyphs, text):
    lefts, bottoms, rights, tops = [], [], [], []
    area, pen = 0, 0
    for char in text:
        advance, bounds, mass, _ = glyphs[char]
        if bounds:
            a, b, c, d = bounds
            lefts.append(pen + a)
            rights.append(pen + c)
            bottoms.append(b)
            tops.append(d)
            area += mass or 0
        pen += advance
    return max(rights) - min(lefts), pen, max(tops) - min(bottoms), area


def profile(face):
    glyphs = face["glyphs"]
    if glyphs is None:
        return None
    lines = [line(glyphs, text) for text in BRIDGES]
    stems = [glyphs[c][3] for c in STEMS if c in glyphs and glyphs[c][3]]
    box = glyphs["x"][1]
    body = box[3] - box[1]
    if not stems or body <= 0 or any(min(parts) <= 0 for parts in lines):
        return None
    return lines, body, median_low(stems)


def class_cost(source, target):
    a, b = source["class"], target["class"]
    if a and a != b:
        penalty = POLICY["class_mismatch_ppm"] if b else POLICY["unknown_class_ppm"]
    else:
        penalty = 0
    return penalty + POLICY["decorative_mismatch_ppm"] * (
        source["decorative"] != target["decorative"]
    )


def relative(a, b):
    return a * UNIT // b - UNIT


def symmetric(a, b):
    return 2 * abs(a - b) * UNIT // (a + b)


def typical(sorted_values):
    half = len(sorted_values) // 2
    if len(sorted_values) % 2:
        return sorted_values[half]
    return (sorted_values[half - 1] + sorted_values[half]) // 2


def width_loss(errors):
    widened = sorted(
        abs(d) + POLICY["widening_percent"] * max(d, 0) // 100 for d in errors
    )
    index, fraction = divmod(9 * (len(widened) - 1), 10)
    p90 = (widened[index] * (10 - fraction) + widened[index + 1] * fraction) // 10
    return (60 * typical(widened) + 40 * p90) // 100


def at_size(base, size, source, target, ratios):
    orig, orig_body, orig_stem = source
    proposed, body, stem = target
    width = [value * size // base - UNIT for value in ratios]
    height, weight = [], []
    stem_deviation = symmetric(stem * size, orig_stem * base)
    stem_intrinsic = symmetric(stem * orig_body, orig_stem * body)
    for (a_width, _, a_height, a_area), (b_width, _, b_height, b_area) in zip(
        orig, proposed, strict=True
    ):
        height.append(symmetric(b_height * size, a_height * base))
        mass = b_area * a_width
        orig_mass = a_area * b_width
        overall = symmetric(mass * size, orig_mass * base)
        intrinsic = symmetric(mass * orig_body, orig_mass * body)
        weight.append((stem_deviation + stem_intrinsic + overall + intrinsic) // 4)
    return width, height, weight


def fit(source, target, penalty):
    orig, _, _ = source
    proposed, body, stem = target
    ratios = [
        UNIT + relative(b, a)
        for la, lb in zip(orig, proposed, strict=True)
        for a, b in zip(la[:2], lb[:2], strict=True)
    ]
    center = typical(sorted(ratios))
    precomputed = [{}, {}, {}]
    best = None
    for vector, ratio in GRID.items():
        fitted_small = vector[0]
        if (
            # Screen outline evidence at the smallest representative fit size.
            body * fitted_small * 100 < POLICY["small_body_px100"] * UNIT
            or stem * fitted_small * 100 < POLICY["small_stem_px100"] * UNIT
            # The median at any scale vector lies between the medians at
            # its smallest and largest scale factors. Keep a rounding unit
            # when applying this necessary bound before scoring.
            or all(
                center * s // b > UNIT + 180_001
                for s, b in zip(vector, BASES, strict=True)
            )
            or all(
                center * s // b < UNIT - 180_001
                for s, b in zip(vector, BASES, strict=True)
            )
        ):
            continue
        layers = []
        for i, size in enumerate(vector):
            layer = precomputed[i].get(size)
            if layer is None:
                layer = precomputed[i][size] = at_size(
                    BASES[i], size, source, target, ratios
                )
            layers.append(layer)
        errors = layers[0][0] + layers[1][0] + layers[2][0]
        absolute = typical(sorted(map(abs, errors)))
        if absolute > POLICY["width_median_ppm"]:
            continue
        width = width_loss(errors)
        if width > POLICY["width_loss_ppm"]:
            continue
        weight = typical(sorted(layers[0][2] + layers[1][2] + layers[2][2]))
        height = typical(sorted(layers[0][1] + layers[1][1] + layers[2][1]))
        score = (
            width
            + POLICY["stem_mass_percent"] * weight // 100
            + POLICY["height_permille"] * height // 1000
            + penalty
        )
        choice = (score, width, abs(ratio - 1000), ratio, absolute)
        if best is None or choice < best:
            best = choice
    return best


def target_eligible(row, metrics):
    return bool(
        metrics is not None
        and row["container"] != "woff"
        and row["family"]
        and row["postscript"]
        and row["weight"] not in (0, 1)
    )


def rank(source_key, source, targets, source_metrics):
    if source_metrics is None:
        return []
    choices = []
    aliases = set(source["aliases"])
    for index, key, target, target_metrics in targets:
        if (
            key == source_key
            or target["pitch"] != source["pitch"]
            or target["italic"] != source["italic"]
            or alias_key(target["family"]) in aliases
        ):
            continue
        fitted = fit(source_metrics, target_metrics, class_cost(source, target))
        if fitted is not None:
            score, width, _, ratio, absolute = fitted
            choices.append([index, ratio, score, width, absolute])
    return sorted(choices, key=lambda row: (row[2], row[3], row[0]))
