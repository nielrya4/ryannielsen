"""
Blocks that work on straight lines.

    Intersect lines      Polygon+ -> Points, Table   where lines cross (a source water: the point
                                                     where a local evaporation line meets the
                                                     meteoric water line)
    Line through points  Points -> Polygon           the line through exactly two points

A line is an open Polygons shape, as Fit a line makes. A slope is dy/dx in the plot's own units
(for δ²H against δ¹⁸O, ‰ per ‰), not the slope as the picture shows it.
"""
import math
from itertools import combinations

from workflow_lib import NodeProblem, Output, POINTS, POLYGON, Port, TABLE
from workflow_lib.types import Points, Polygons

from sed_stats import lines

from ..outputs import aligned, pooled
from ..tables import result_table
from ..thumbnails import table_cells
from .base import CHECKBOX, DATA_PAGE, Field, NUMBER, Node, OPTIONS_PAGE, SELECT, StepOutput

from antioch.elements import Div, P

NOTE = {"font-size": "13px", "color": "#555", "margin": "0 0 6px 0"}

EXTENTS = {"extend": "Carry each line on without end",
           "drawn": "Only where the drawn lines cross"}
PAIRS = {"all": "Every pair of lines", "reference": "Reference lines against the others",
         "between": "The lines of each input against those of the other inputs"}


def _number(value):
    return f"{value:.6g}"


# ---------------------------------------------- a line given where a slope is asked for

def line_port(name, label, hint, none_label):
    """
    An optional input that takes a line from the workflow in place of a typed number: a dropdown whose
    first choice, `none_label`, connects nothing and leaves the number to be used.
    """
    return Port(name, (POLYGON,), label, optional=True, hint=hint, none_label=none_label)


def wired_line(inputs, port, index=0):
    """
    The one line chosen for `port`, for the `index`th item of the batch.

    A Polygons with several lines (a fit with its reference line) gives its own lines and leaves its
    reference lines out; only a Polygons of nothing but reference lines gives those. A source with one
    item is used for every item of the others.

    Returns:
        None if no line is chosen, else (name, slope, intercept)

    Raises:
        NodeProblem: for no line, more than one, or a line with no slope
    """
    sources = inputs.get(port) or []
    if not sources:
        return None
    own, reference = [], []
    for batch in sources:
        layer = batch[index] if len(batch) > index else batch[0]
        for name, vertices in layer.shapes:
            (reference if name in layer.reference else own).append((name, [tuple(v) for v in vertices]))
    found = own or reference
    if not found:
        raise NodeProblem("The step chosen here has no line in it.")
    if len(found) > 1:
        raise NodeProblem(f"This takes one line, and the step chosen has {len(found)}: {', '.join(n for n, _ in found)}. "
                          "Choose a step with a single line (a fit through all the points rather than "
                          "one for each sample, or Line through points), or type the number instead.")
    name, vertices = found[0]
    try:
        slope, intercept = lines.slope_and_intercept(vertices)
    except lines.LineProblem as problem:
        raise NodeProblem(f"The line '{name}' {problem}.") from None
    return name, slope, intercept


# ------------------------------------------------------------------- Intersect

def _pool(group):
    """[(name, vertices, closed, is_reference, input number)] for every line in one aligned group."""
    pool, seen = [], {}
    for k, layer in enumerate(group):
        for name, vertices in layer.shapes:
            seen[name] = seen.get(name, 0) + 1
            label = name if seen[name] == 1 else f"{name} ({seen[name]})"
            pool.append((label, [tuple(v) for v in vertices], not layer.open, name in layer.reference, k))
    return pool


def _need_straight(label, vertices, closed):
    if closed:
        raise NodeProblem(f"'{label}' is an outline, not a line. Choose “Only where the drawn "
                          "lines cross” to find where a line meets an outline.")
    if not lines.is_straight(vertices):
        raise NodeProblem(f"'{label}' is not a straight line, so it cannot be carried on without "
                          "end. Choose “Only where the drawn lines cross” instead.")


def _where(first, second, result):
    """Where a crossing of extended lines falls, in words."""
    beyond = [name for name, on in ((first, result["on_first"]), (second, result["on_second"])) if not on]
    return "on both drawn lines" if not beyond else "beyond the drawn part of " + " and ".join(beyond)


def _run_intersect(inputs, opts):
    extend = opts.get("extent", "extend") == "extend"
    pairing = opts.get("pairs", "all")
    batch, tables, cards = [], [], []
    for group in aligned(inputs["lines"]):
        pool = _pool(group)
        if len(pool) < 2:
            raise NodeProblem("Intersect needs at least two lines. Wire a second input, or a Polygons "
                              "that holds two (a fit with a reference line does).")
        x_title, y_title = group[0].x_title, group[0].y_title
        x_name, y_name = ((x_title, y_title) if x_title and y_title and x_title != y_title
                          else ("x", "y"))
        groups, rows, notes = [], [], []
        for (a_name, a_vertices, a_closed, a_ref, a_in), (b_name, b_vertices, b_closed, b_ref, b_in) in combinations(pool, 2):
            if pairing == "reference" and a_ref == b_ref:
                continue
            if pairing == "between" and a_in == b_in:
                continue
            pair = f"{a_name} × {b_name}"
            if extend:
                for label, vertices, closed in ((a_name, a_vertices, a_closed), (b_name, b_vertices, b_closed)):
                    _need_straight(label, vertices, closed)
                result = lines.cross_extended(a_vertices, b_vertices)
                if result["status"] == "parallel":
                    notes.append(f"{pair}: parallel, so they never meet.")
                elif result["status"] == "same":
                    notes.append(f"{pair}: the same line, so they meet everywhere.")
                else:
                    crossings = [(result["x"], result["y"], _where(a_name, b_name, result))]
            else:
                found = lines.cross_drawn(a_vertices, b_vertices, a_closed, b_closed)
                if not found:
                    notes.append(f"{pair}: the drawn lines do not cross.")
                crossings = [(x, y, "on both drawn lines") for x, y in found]
            if extend and result["status"] != "point":
                continue
            for k, (x, y, where) in enumerate(crossings, 1):
                name = pair if len(crossings) == 1 else f"{pair} #{k}"
                groups.append((name, [x], [y]))
                rows.append({"Lines": name, x_name: x, y_name: y, "Where": where})
        if pairing == "reference" and not any(entry[3] for entry in pool):
            notes.append("No line is marked as a reference line, so there is nothing to pair.")
        if pairing == "between" and len({entry[4] for entry in pool}) < 2:
            notes.append("Only one input has lines, so there are no lines of different inputs to cross.")
        count = len(groups)
        summary = (f"{count} crossing{'s' if count != 1 else ''} found." if count
                   else "The lines do not cross.")
        points = Points(x_title, y_title, groups, note=" ".join([summary] + notes),
                        title="Intersections", name=group[0].name,
                        meta={} if opts.get("hide_labels") else {"labeled": True})
        batch.append(points)
        tables.append(rows)
        parts = [P(" ".join([summary] + notes), style=NOTE)]
        if rows:
            titles, cells, _ = table_cells(rows)
            parts.append(result_table(titles, cells))
        cards.append(Div(*parts))
    return {"": batch, "table": tables}, StepOutput(opts.get("title") or "Intersect lines",
                                                    Div(*cards), [], None)


intersect_lines = Node(
    "intersect_lines", "Intersect lines", "Model",
    [Port("lines", (POLYGON,), "Lines", multiple=True,
          hint="Two lines, from different inputs or both from one (a fit and its reference "
               "line). Several are crossed pair by pair")], POINTS,
    [
        Field("extent", "Lines", SELECT, choices=EXTENTS, default="extend", page=DATA_PAGE,
              hint="A fitted line is drawn only over its data, but the point it meets another "
                   "line at may lie beyond it. The table says which crossings do"),
        Field("pairs", "Cross", SELECT, choices=PAIRS, default="all", page=OPTIONS_PAGE,
              hint="With many sample lines and one water line, leave their crossings with each other out: "
                   "choose the reference lines if the water line is a reference line, or the inputs' "
                   "own lines against each other (the sample lines in one input, the water line in another)"),
        Field("hide_labels", "Hide the point labels", CHECKBOX, page=OPTIONS_PAGE,
              hint="A Scatterplot names each crossing beside its point; tick this to draw them as plain "
                   "points (they stay in the legend)"),
    ],
    _run_intersect, None,
    description="Where two lines cross, as a point (or points). Carry each line on without end "
                "to find, say, the water an evaporation line started from, where a local line "
                "meets the meteoric water line; or take only the crossings of what is drawn, "
                "which also finds where a line meets a curve or an outline. Draw the points "
                "over the lines with a Scatterplot (Overlay layout).",
    extras=(Output("table", TABLE, "Intersection table"),), output_label="Points")


# ------------------------------------------------------------ Line through points

def _x_values(layer):
    if isinstance(layer, Points):
        return [x for _, xs, _ in layer.groups for x in xs]
    return [v[0] for _, vertices in layer.shapes for v in vertices]


def _finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def _two_points(points):
    """[(name, x, y), (name, x, y)] from a Points holding exactly two usable positions."""
    found = []
    for name, xs, ys in points.groups:
        pairs = [(x, y) for x, y in zip(xs, ys) if _finite(x) and _finite(y)]
        found += [(name if len(pairs) == 1 else f"{name} #{k}", x, y)
                  for k, (x, y) in enumerate(pairs, 1)]
    if len(found) != 2:
        raise NodeProblem(f"A line goes through exactly 2 points, and there are {len(found)}. "
                          "Choose a Points input with two positions (two samples, or one group "
                          "of two), for example the crossings found by Intersect lines.")
    if found[0][1:] == found[1][1:]:
        raise NodeProblem("The two points are in the same place, so no line goes through them.")
    return found


def _run_through(inputs, opts):
    batch, cards = [], []
    for group in aligned(list(inputs["points"]) + list(inputs.get("span") or [])):
        points, spans = pooled(group[:len(inputs["points"])]), group[len(inputs["points"]):]
        (a_name, ax, ay), (b_name, bx, by) = _two_points(points)
        vertical = ax == bx
        # A line chosen for "Draw as far as" is where this one stops: it is drawn from its meeting with
        # that line to far enough on the other side to still pass through both points.
        stops = [vertices for layer in spans if isinstance(layer, Polygons) for _, vertices in layer.shapes]
        meeting = _meeting([(ax, ay), (bx, by)], ((ax + bx) / 2, (ay + by) / 2), stops) if stops else None
        if meeting is not None:
            along = sorted([(ax, ay), (bx, by), meeting],
                           key=lambda p: (p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay))
            ends = [along[0], along[-1]]
            slope = None if vertical else (by - ay) / (bx - ax)
            cut = None if vertical else ay - slope * ax
        elif vertical:
            # no slope to speak of: the line is drawn up the page, over the y range
            reach = [y for layer in spans for y in _y_values(layer) if _finite(y)] or [ay, by]
            low, high = min(reach), max(reach)
            pad = 0.1 * (high - low)
            ends = [(ax, low - pad), (ax, high + pad)]
            slope, cut = None, None
        else:
            slope = (by - ay) / (bx - ax)
            cut = ay - slope * ax
            # over the span input(s) if there are any, else over the two points
            reach = [x for layer in (spans or [points]) for x in _x_values(layer) if _finite(x)]
            low, high = min(reach), max(reach)
            pad = 0.1 * (high - low)
            low, high = low - pad, high + pad
            if opts.get("x_from") is not None:
                low = float(opts["x_from"])
            if opts.get("x_to") is not None:
                high = float(opts["x_to"])
            if not high > low:
                raise NodeProblem("The line has no length to draw. Give “Draw from x” and “to”.")
            ends = lines.line_through(ax, ay, slope, low, high)
        name = f"{a_name} – {b_name}"
        x_unit, y_unit = points.x_title or "x", points.y_title or "y"
        note = (f"The line through {a_name} and {b_name}: " +
                ("vertical, at x = " + _number(ax) + "." if vertical else
                 f"slope {_number(slope)} ({y_unit} per unit of {x_unit}), "
                 f"intercept {_number(cut)}.") +
                (" Drawn as far as the chosen line." if meeting is not None else
                 " It never meets the line chosen for “Draw as far as” (they are parallel), so it is drawn "
                 "over the x range." if stops else ""))
        batch.append(Polygons(points.x_title, points.y_title, [(name, ends)], note=note,
                              name=points.name, open=True))
        rows = [[a_name, _number(ax), _number(ay)], [b_name, _number(bx), _number(by)]]
        cards.append(Div(P(note, style=NOTE), result_table(["Point", "x", "y"], rows)))
    return batch, StepOutput(opts.get("title") or "Line through points", Div(*cards), [], None)


def _y_values(layer):
    if isinstance(layer, Points):
        return [y for _, _, ys in layer.groups for y in ys]
    return [v[1] for _, vertices in layer.shapes for v in vertices]


def _validate_through(opts, context):
    if opts.get("x_from") is not None and opts.get("x_to") is not None \
            and not opts["x_from"] < opts["x_to"]:
        return "“Draw from x” must be less than “to”."
    return None


line_through = Node(
    "line_through", "Line through points", "Model",
    [Port("points", (POINTS,), "Two points", multiple=True,
          hint="Exactly two positions in all: two samples, one group of two, or two crossings, from one "
               "input or spread over several (two blocks of one point each, say)"),
     Port("span", (POINTS, POLYGON), "Draw as far as", optional=True, multiple=True,
          hint="Lines: the new line is drawn to where it meets one (a water line, say). Points: the "
               "new line covers their x range instead")], POLYGON,
    [
        Field("x_from", "Draw from x", NUMBER, signed=True, page=OPTIONS_PAGE,
              hint="Blank takes the range of the two points (or of the points chosen for “Draw as far as”), "
                   "widened by 10%. Not used by a line that stops at a line chosen there"),
        Field("x_to", "Draw to x", NUMBER, signed=True, page=OPTIONS_PAGE),
    ],
    _run_through, _validate_through,
    description="Draws the straight line through exactly two points, and reports its slope and "
                "intercept. If the points are one above the other the line is vertical. The "
                "result is a line, so a Scatterplot draws it over the points and Intersect lines "
                "can find where it meets another line.")


# ----------------------------------------------------- Lines of a given slope

THROUGH = {"each": "Each point", "mean": "The mean of each group"}
MAX_LINES = 200


def _run_slope_through(inputs, opts):
    batch, cards = [], []
    for index, group in enumerate(aligned(list(inputs["points"]) + list(inputs.get("span") or []))):
        points, spans = pooled(group[:len(inputs["points"])]), group[len(inputs["points"]):]
        connected = wired_line(inputs, "slope_line", index)
        if connected:
            slope, slope_from = connected[1], f", the slope of the line '{connected[0]}'"
        elif opts.get("slope") is None:
            raise NodeProblem("Give the slope, or choose a line on the Inputs page to use its slope.")
        else:
            slope, slope_from = float(opts["slope"]), ""
        chosen = []                      # (name, x, y)
        for name, xs, ys in points.groups:
            pairs = [(x, y) for x, y in zip(xs, ys) if _finite(x) and _finite(y)]
            if not pairs:
                continue
            if opts.get("through", "each") == "mean":
                chosen.append((name, sum(p[0] for p in pairs) / len(pairs),
                               sum(p[1] for p in pairs) / len(pairs)))
            else:
                chosen += [(name if len(pairs) == 1 else f"{name} #{k}", x, y)
                           for k, (x, y) in enumerate(pairs, 1)]
        if not chosen:
            raise NodeProblem("There is no point to draw a line through.")
        if len(chosen) > MAX_LINES:
            raise NodeProblem(f"That would draw {len(chosen):,} lines. Draw through the mean of each "
                              f"group, or through fewer points (at most {MAX_LINES}).")
        # Lines chosen for "Draw as far as" are where each new line stops: at its meeting with them.
        # Everything else (points chosen there, or no choice) sets the x range the lines cover: the
        # points chosen, else all of the points (not just the ones drawn through: through a group's
        # mean there is only one, which has no range of its own).
        stops = [vertices for layer in spans if isinstance(layer, Polygons) for _, vertices in layer.shapes]
        ranged = [layer for layer in spans if isinstance(layer, Points)]
        reach = [x for layer in (ranged or ([] if stops else [points])) for x in _x_values(layer) if _finite(x)]
        low = high = None
        if reach or not stops:
            reach = reach or [x for x in _x_values(points) if _finite(x)]
            low, high = min(reach), max(reach)
            pad = 0.1 * (high - low)
            low, high = low - pad, high + pad
        if opts.get("x_from") is not None:
            low = float(opts["x_from"])
        if opts.get("x_to") is not None:
            high = float(opts["x_to"])
        shapes, stopped = [], 0
        for name, x, y in chosen:
            meeting = _meeting([(x, y), (x + 1.0, y + slope)], (x, y), stops) if stops else None
            if meeting is not None:
                shapes.append((name, [(x, y), meeting]))
                stopped += 1
            elif low is not None and high is not None and high > low:
                shapes.append((name, lines.line_through(x, y, slope, low, high)))
            elif not stops:
                raise NodeProblem("The lines have no length to draw: the points have no spread in x. "
                                  "Give “Draw from x” and “to”, or choose something for “Draw as far as”.")
            else:
                raise NodeProblem(
                    f"'{name}' never meets the line chosen for “Draw as far as” (it is parallel to it), "
                    "and there is no x range to draw it over. Give “Draw from x” and “to”, or choose "
                    "points for “Draw as far as” as well.")
        rows = [[name, _number(x), _number(y), _number(slope), _number(lines.intercept(x, y, slope))]
                for name, x, y in chosen]
        note = (f"Slope {_number(slope)}{slope_from} ({points.y_title or 'y'} per unit of "
                f"{points.x_title or 'x'}), through {len(chosen)} point{'s' if len(chosen) != 1 else ''}.")
        if stops:
            note += (f" {stopped} of {len(chosen)} drawn as far as the chosen line"
                     f"{'' if stopped == len(chosen) else ', the rest over the x range'}.")
        batch.append(Polygons(points.x_title, points.y_title, shapes, note=note, name=points.name,
                              open=True))
        cards.append(Div(P(note, style=NOTE),
                         result_table(["Line", "Through x", "Through y", "Slope", "Intercept"], rows)))
    return batch, StepOutput(opts.get("title") or "Lines of a given slope", Div(*cards), [], None)


def _meeting(mine, near, stops):
    """
    Where the line through the two points `mine` first meets one of the `stops` (lines, each carried on
    without end when straight, or only as drawn when bent): the meeting nearest `near`, or None.
    """
    found = []
    for vertices in stops:
        straight = len(vertices) >= 2 and lines.is_straight(vertices)
        pieces = [vertices] if straight else [list(s) for s in lines.segments_of(vertices)]
        for piece in pieces:
            try:
                crossing = lines.cross_extended(mine, piece)
            except (lines.LineProblem, ValueError, ZeroDivisionError):
                continue
            if crossing["status"] == "point" and (straight or crossing["on_second"]):
                found.append((crossing["x"], crossing["y"]))
    return min(found, key=lambda p: math.hypot(p[0] - near[0], p[1] - near[1])) if found else None


def _validate_slope_through(opts, context):
    wired = getattr(context, "wired", None) or set()
    if opts.get("slope") is None and "slope_line" not in wired:
        return "Give the slope, or choose a line on the Inputs page to use its slope."
    if opts.get("x_from") is not None and opts.get("x_to") is not None \
            and not opts["x_from"] < opts["x_to"]:
        return "“Draw from x” must be less than “to”."
    return None


slope_through = Node(
    "slope_through", "Lines of a given slope", "Model",
    [Port("points", (POINTS,), "Points", multiple=True,
          hint="Each point, or each group's mean, gets a line. Add more inputs to draw from all of them; "
               "groups with the same name are joined"),
     line_port("slope_line", "Slope from a line",
               "Optional: choose a line (a Fit a line through all the points, or a Line through points) "
               "to use its slope, in place of the number on the Data page",
               "Use the slope typed on the Data page"),
     Port("span", (POINTS, POLYGON), "Draw as far as", optional=True, multiple=True,
          hint="Lines: each new line stops where it meets one (a water line, say), starting from its "
               "point. Points: the new lines cover their x range instead")], POLYGON,
    [
        Field("slope", "Slope", NUMBER, signed=True, page=DATA_PAGE,
              hint="Change in y per unit of x, in the data's own units; 0 is a level line. Type it, or "
                   "leave it blank and choose a line on the Inputs page (a chosen line is used instead). "
                   "A vertical line has no slope"),
        Field("through", "Through", SELECT, choices=THROUGH, default="each", page=DATA_PAGE,
              hint="A group of many points (grains) makes as many lines; its mean makes one"),
        Field("x_from", "Draw from x", NUMBER, signed=True, page=OPTIONS_PAGE,
              hint="Blank takes the range of the points (or of the points chosen for “Draw as far as”), "
                   "widened by 10%. Not used by a line that stops at a line chosen there"),
        Field("x_to", "Draw to x", NUMBER, signed=True, page=OPTIONS_PAGE),
    ],
    _run_slope_through, _validate_slope_through,
    description="Draws a line of a chosen slope through each point, or through the mean of each "
                "group of points: the way a sample moves as it evaporates, say, drawn from each "
                "sample. The slope is typed or taken from a line. The result is lines, so a "
                "Scatterplot draws them over the points, and Intersect lines (set to cross the "
                "inputs against each other) finds where each meets a water line: the sample slid "
                "along that slope onto the line.")


LINE_NODES = [intersect_lines, line_through, slope_through]
