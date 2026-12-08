"""
Straight lines: where two cross, and a line of given slope through a point.

A line here is a list of (x, y) vertices, as an open Polygons shape holds it (a fitted line is its
two end points). Two questions can be asked of two lines:

  * extended: each is a straight line carried on without end. This is how a water line is read: a
    local evaporation line is drawn only over the samples, but the water it started from lies
    beyond them, where it meets the meteoric water line;
  * drawn: only where the drawn pieces themselves cross. Any vertices are allowed, so this also
    finds where two curves, or a line and an outline, meet.

Everything is in the plot's own units, so a slope is dy/dx of the data and not of the picture: a
slope of 8 is steep or shallow depending on how the axes are scaled.
"""
import math

TOLERANCE = 1e-9          # how far past an end a crossing may fall and still count as on the piece
STRAIGHT = 1e-6           # the largest departure from straight, as a share of a line's length


class LineProblem(ValueError):
    """A line that cannot be used, with the reason in words."""


def _cross(ax, ay, bx, by):
    return ax * by - ay * bx


def _length(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def ends_of(vertices):
    """The first and last vertex of a line, which must differ."""
    if len(vertices) < 2 or _length(vertices[0], vertices[-1]) == 0:
        raise LineProblem("has fewer than two distinct points")
    return vertices[0], vertices[-1]


def is_straight(vertices):
    """Whether every vertex lies on the chord from the first to the last."""
    try:
        a, b = ends_of(vertices)
    except LineProblem:
        return False
    length = _length(a, b)
    return all(abs(_cross(b[0] - a[0], b[1] - a[1], v[0] - a[0], v[1] - a[1])) / length
               <= STRAIGHT * length for v in vertices)


def segments_of(vertices, closed=False):
    """The pieces between consecutive vertices (and back to the first, if closed), minus any of no length."""
    points = list(vertices) + ([vertices[0]] if closed and vertices else [])
    return [(p, q) for p, q in zip(points, points[1:]) if p != q]


def cross_extended(first, second):
    """
    Where two straight lines meet, each carried on without end.

    Returns:
        {"status": "point", "x", "y", "on_first", "on_second"} where the last two say whether the
        crossing falls on the drawn piece of each, or
        {"status": "parallel"} (they never meet) or {"status": "same"} (they are one line)
    """
    p, p2 = ends_of(first)
    q, q2 = ends_of(second)
    rx, ry = p2[0] - p[0], p2[1] - p[1]
    sx, sy = q2[0] - q[0], q2[1] - q[1]
    denominator = _cross(rx, ry, sx, sy)
    reach = math.hypot(rx, ry) * math.hypot(sx, sy)
    if abs(denominator) <= 1e-12 * reach:
        # parallel: the same line if the second starts on the first
        offset = abs(_cross(q[0] - p[0], q[1] - p[1], rx, ry)) / math.hypot(rx, ry)
        scale = max(abs(c) for c in (*p, *p2, *q, *q2, 1.0))
        return {"status": "same" if offset <= 1e-9 * scale else "parallel"}
    t = _cross(q[0] - p[0], q[1] - p[1], sx, sy) / denominator
    u = _cross(q[0] - p[0], q[1] - p[1], rx, ry) / denominator
    return {"status": "point", "x": p[0] + t * rx, "y": p[1] + t * ry,
            "on_first": -TOLERANCE <= t <= 1 + TOLERANCE,
            "on_second": -TOLERANCE <= u <= 1 + TOLERANCE}


def cross_drawn(first, second, closed_first=False, closed_second=False):
    """
    Every point where the drawn pieces of two lines cross, in no particular order.

    Pieces that lie along each other (collinear and overlapping) have no single crossing and are
    skipped. A crossing at a shared vertex is reported once, not once for each piece that meets it.
    """
    found = []
    for p, p2 in segments_of(first, closed_first):
        for q, q2 in segments_of(second, closed_second):
            rx, ry = p2[0] - p[0], p2[1] - p[1]
            sx, sy = q2[0] - q[0], q2[1] - q[1]
            denominator = _cross(rx, ry, sx, sy)
            if abs(denominator) <= 1e-12 * math.hypot(rx, ry) * math.hypot(sx, sy):
                continue
            t = _cross(q[0] - p[0], q[1] - p[1], sx, sy) / denominator
            u = _cross(q[0] - p[0], q[1] - p[1], rx, ry) / denominator
            if -TOLERANCE <= t <= 1 + TOLERANCE and -TOLERANCE <= u <= 1 + TOLERANCE:
                point = (p[0] + t * rx, p[1] + t * ry)
                scale = max(abs(point[0]), abs(point[1]), 1.0)
                if not any(math.hypot(point[0] - f[0], point[1] - f[1]) <= 1e-9 * scale for f in found):
                    found.append(point)
    return found


def slope_and_intercept(vertices):
    """
    (slope, intercept) of a straight line, from its first vertex to its last.

    Raises:
        LineProblem: if it has no length, is not straight, or is vertical (it has no slope)
    """
    first, last = ends_of(vertices)
    if not is_straight(vertices):
        raise LineProblem("is not a straight line, so it has no single slope")
    if first[0] == last[0]:
        raise LineProblem("is vertical, so it has no slope")
    slope = (last[1] - first[1]) / (last[0] - first[0])
    return slope, first[1] - slope * first[0]


def intercept(x, y, slope):
    """The y at x = 0 of the line of the given slope through (x, y)."""
    return y - slope * x


def line_through(x, y, slope, x_from, x_to):
    """The two end points of the line of the given slope through (x, y), drawn from x_from to x_to."""
    return [(x_from, y + slope * (x_from - x)), (x_to, y + slope * (x_to - x))]
