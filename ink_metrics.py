"""Outline-derived ink geometry and cross-section proxies."""

from collections import defaultdict
from itertools import pairwise
from math import isfinite
from statistics import median

from fontTools.misc.bezierTools import (
    calcCubicParameters,
    calcQuadraticParameters,
    solveQuadratic,
)
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen


class OutlineCommands(list):
    def append(self, item):
        if len(self) >= 16384:
            raise ValueError("Outline exceeds command limit")
        super().append(item)


class OutlinePen(DecomposingRecordingPen):
    def __init__(self, glyphset):
        super().__init__(glyphset, skipMissingComponents=False)
        self.value = OutlineCommands()
        self.components = 0

    def addComponent(self, glyphName, transformation):
        self.components += 1
        if self.components > 128:
            raise ValueError("Outline exceeds component or recursion limit")
        super().addComponent(glyphName, transformation)


def measure(glyphset, name, want_horizontal, want_vertical):
    recording = OutlinePen(glyphset)
    glyphset[name].draw(recording)
    bounds_pen = BoundsPen(None)
    recording.replay(bounds_pen)
    bounds = bounds_pen.bounds
    if bounds is None:
        return None, None, {}
    left, bottom, right, top = bounds
    if not all(map(isfinite, bounds)):
        raise ValueError("Non-finite outline bounds")
    if left >= right or bottom >= top:
        return None, None, {}

    area_pen = AreaPen(None)
    try:
        recording.replay(area_pen)
        area = abs(area_pen.value)
        if not isfinite(area):
            area = None
    except NotImplementedError:
        area = None

    strokes = {}
    if want_horizontal:
        horizontal = [bottom + (top - bottom) * fraction for fraction in (0.27, 0.73)]
        vertical = [left + (right - left) * fraction for fraction in (0.47, 0.53)]
        strokes["horizontal"] = cut_widths(recording, axis=1, cuts=horizontal)
        if want_vertical:
            strokes["vertical"] = cut_widths(recording, axis=0, cuts=vertical)
    return bounds, area, strokes


class CrossSectionPen(BasePen):
    """Measure winding-fill runs from line and Bézier intersections."""

    def __init__(self, axis, cuts):
        super().__init__(None)
        self.axis = axis
        self.cuts = cuts
        self.events = [defaultdict(int) for _ in cuts]
        self.open_contour = False

    def _moveTo(self, point):
        self.start = self.last = point

    def _lineTo(self, point):
        axis = self.axis
        other = 1 - axis
        first, last = self.last[axis], point[axis]
        for cut, events in zip(self.cuts, self.events, strict=True):
            if first <= cut < last or last <= cut < first:
                t = (cut - first) / (last - first)
                location = self.last[other] + t * (point[other] - self.last[other])
                events[round(location, 8)] += 1 if first < last else -1
        self.last = point

    def _qCurveToOne(self, control, end):
        coefficients = calcQuadraticParameters(self.last, control, end)
        a, b, _ = (point[self.axis] for point in coefficients)
        extrema = [-b / (2 * a)] if a else []
        self._curve_crossings(coefficients, extrema, end)

    def _curveToOne(self, first, second, end):
        coefficients = calcCubicParameters(self.last, first, second, end)
        a, b, c, _ = (point[self.axis] for point in coefficients)
        extrema = solveQuadratic(3 * a, 2 * b, c)
        self._curve_crossings(coefficients, extrema, end)

    def _curve_crossings(self, coefficients, extrema, end):
        axis, other = (
            tuple(point[index] for point in coefficients)
            for index in (self.axis, 1 - self.axis)
        )
        knots = [(0.0, self.last[self.axis])]
        knots.extend(
            (t, polynomial(axis, t)) for t in sorted(set(extrema)) if 0 < t < 1
        )
        knots.append((1.0, end[self.axis]))
        # Each span is monotone on the selected axis. A half-open interval
        # counts shared vertices once and lets opposite tangent events cancel.
        for (start_t, first), (end_t, last) in pairwise(knots):
            for cut, events in zip(self.cuts, self.events, strict=True):
                if first <= cut < last or last <= cut < first:
                    t = intersection(axis, cut, start_t, end_t, first, last)
                    events[round(polynomial(other, t), 8)] += 1 if first < last else -1
        self.last = end

    def _closePath(self):
        self._lineTo(self.start)

    def _endPath(self):
        self.open_contour = self.open_contour or self.last != self.start


def polynomial(coefficients, t):
    value = 0.0
    for coefficient in coefficients:
        value = value * t + coefficient
    return value


def intersection(coefficients, cut, start, end, first, last):
    if cut == first:
        return start
    if cut == last:
        return end
    ascending = first < last
    for _ in range(36):
        midpoint = (start + end) / 2
        if (polynomial(coefficients, midpoint) < cut) == ascending:
            start = midpoint
        else:
            end = midpoint
    return (start + end) / 2


def cut_widths(recording, *, axis, cuts):
    pen = CrossSectionPen(axis, cuts)
    recording.replay(pen)
    if pen.open_contour:
        return []
    widths = []
    for events in pen.events:
        cut_runs = []
        winding = 0
        start = None
        for point, delta in sorted(events.items()):
            previous = winding
            winding += delta
            if previous == 0 and winding != 0:
                start = point
            elif previous != 0 and winding == 0:
                cut_runs.append(point - start)
        if winding == 0:
            widths.extend(cut_runs)
    return widths


def rounded(value):
    return round(value, 6) if value else 0.0


def stats(values):
    values = list(values)
    if not values:
        return None
    return {
        "count": len(values),
        "min": rounded(min(values)),
        "median": rounded(median(values)),
        "mean": rounded(sum(values) / len(values)),
        "max": rounded(max(values)),
    }
