"""
Correct for evaporation: slide samples back along their evaporation line onto a water line.

    Correct for evaporation   Table -> Table, Points   the table with each chosen sample's δ¹⁸O and
                                                       δ²H as they were before evaporation, and the
                                                       corrected positions as points

Water that has evaporated (a lake, a leaf, a soil) lies up and to the right of the water it started as,
on a line of a known slope. Slide it back along that slope until it meets the water line and what is
left is the water before evaporation, which is the composition to put through a mixing model of the
end members it was made from (rain and snow, say). The corrected columns hold the corrected value for
the chosen samples and the measured value for every other row, so the end members and the corrected
samples can go through one mixing block together.
"""
from antioch.elements import Div, P

from workflow_lib import NodeProblem, Output, POINTS, Port, TABLE
from workflow_lib.types import Points

from sed_stats import evaporation, regression

from ..table_ops import number_of
from ..tables import result_table
from .base import (
    DATA_PAGE, DIMENSION, Field, NUMBER, Node, OPTIONS_PAGE, SAMPLES, SELECT, StepOutput, table_of,
)
from .isotope import GMWL
from .lines import line_port, wired_line

NOTE = {"font-size": "13px", "color": "#555", "margin": "0 0 6px 0"}

LINE_FROM = {"samples": "A line fitted through chosen samples (the local meteoric water line)",
             "gmwl": "The global meteoric water line (Craig 1961): δ²H = 8·δ¹⁸O + 10",
             "custom": "A line of your own (typed here)"}


def _is_samples(opts):
    return opts.get("line", "samples") == "samples"


def _is_custom(opts):
    return opts.get("line") == "custom"


def _water_line(opts, rows, sample_col, inputs):
    """(slope, intercept, words) of the line to slide onto."""
    connected = wired_line(inputs, "water_line")
    if connected:
        name, slope, intercept = connected
        return slope, intercept, (f"the line '{name}' (δ²H = {slope:.4g}·δ¹⁸O {intercept:+.4g})")
    kind = opts.get("line", "samples")
    if kind == "gmwl":
        return GMWL[0], GMWL[1], "the global meteoric water line (δ²H = 8·δ¹⁸O + 10)"
    if kind == "custom":
        slope, intercept = opts["ref_slope"], opts["ref_intercept"]
        return float(slope), float(intercept), f"the line δ²H = {slope:g}·δ¹⁸O {intercept:+g}"
    names = list(opts.get("line_samples") or [])
    xs, ys = [], []
    for row in rows:
        if str(row.get(sample_col, "") or "").strip() in names:
            xs.append(number_of(row.get(opts["x"])))
            ys.append(number_of(row.get(opts["y"])))
    method = opts.get("method", "ols")
    try:
        fit = regression.linear_fit(xs, ys, method)
    except ValueError as error:
        raise NodeProblem(f"The water line cannot be fitted through {', '.join(names)}: {error} "
                          "Choose more samples for it, or give a line of your own.") from None
    words = (f"the line fitted through {', '.join(names)} ({fit['n']} points, "
             f"{regression.METHODS[method].split(' (')[0].lower()}): δ²H = {fit['slope']:.3f}·δ¹⁸O "
             f"{fit['intercept']:+.2f}, r² {fit['r2']:.3f}")
    return fit["slope"], fit["intercept"], words


def _run_correct(inputs, opts):
    rows, sample_col = table_of(inputs, "table")
    x_col, y_col = opts["x"], opts["y"]
    connected = wired_line(inputs, "slope_line")
    if connected:
        slope = connected[1]
        slope_words = f"{slope:.4g}, the slope of the line '{connected[0]}'"
    elif opts.get("slope") is None:
        raise NodeProblem("Give the evaporation slope, or choose a line on the Inputs page to use its slope.")
    else:
        slope = float(opts["slope"])
        slope_words = f"{slope:g}"
    if slope <= 0:
        raise NodeProblem(f"The evaporation slope must be above zero (it is {slope:.4g}): evaporation moves a "
                          "water up and to the right.")
    chosen = set(opts["samples"])
    line_slope, line_intercept, line_words = _water_line(opts, rows, sample_col, inputs)
    if abs(slope - line_slope) <= 1e-9 * max(1.0, abs(slope), abs(line_slope)):
        raise NodeProblem(f"The evaporation slope ({slope:.4g}) equals the water line's slope, so a "
                          "sample slid along it never reaches the line.")

    names = (f"{x_col} (corrected)", f"{y_col} (corrected)", f"{x_col} enrichment")
    out, groups, shifts = [], {}, {}
    unread, backwards = {}, {}
    for row in rows:
        new = dict(row)
        sample = str(row.get(sample_col, "") or "").strip()
        x, y = number_of(row.get(x_col)), number_of(row.get(y_col))
        both = x is not None and y is not None
        new[names[0]] = x if x is not None else ""
        new[names[1]] = y if y is not None else ""
        new[names[2]] = ""
        if sample in chosen:
            if not both:
                unread[sample] = unread.get(sample, 0) + 1
            else:
                x_new, y_new = evaporation.slide_to_line(x, y, slope, line_slope, line_intercept)
                shift = evaporation.enrichment(x, x_new)
                new[names[0]], new[names[1]], new[names[2]] = x_new, y_new, shift
                groups.setdefault(sample, ([], []))
                groups[sample][0].append(x_new)
                groups[sample][1].append(y_new)
                shifts.setdefault(sample, []).append(shift)
                if shift < 0:
                    backwards[sample] = backwards.get(sample, 0) + 1
        out.append(new)
    if not shifts:
        raise NodeProblem("None of the chosen samples has a number in both columns, so nothing was "
                          "corrected.")

    total = sum(len(values) for values in shifts.values())
    all_shifts = [s for values in shifts.values() for s in values]
    notes = [f"{total:,} value{'s' if total != 1 else ''} slid along a slope of {slope_words} onto {line_words}. "
             f"Added '{names[0]}', '{names[1]}' and '{names[2]}' (how far evaporation had moved the sample "
             f"right in {x_col}): the chosen samples hold the corrected values, every other row its measured ones."]
    if sum(unread.values()):
        notes.append(f"{sum(unread.values()):,} chosen row{'s' if sum(unread.values()) != 1 else ''} lacked a "
                     "number in one column and were left uncorrected.")
    wrong = sum(backwards.values())
    if wrong:
        notes.append(f"{wrong:,} lie on the wrong side of the line, above it for evaporation, and were moved "
                     "up and to the right, which evaporation cannot do: look at them (the enrichment is negative).")
    if any(name in chosen for name in (opts.get("line_samples") or []) if _is_samples(opts)):
        notes.append("A sample is both corrected and used to draw the water line.")
    summary = [[sample, str(len(values)), f"{sum(values) / len(values):.2f}", f"{min(values):.2f}",
                f"{max(values):.2f}", str(backwards.get(sample, 0))]
               for sample, values in shifts.items()]
    body = Div(P(" ".join(notes), style=NOTE),
               result_table(["Sample", "Corrected", f"Mean {x_col} enrichment", "Least", "Most",
                             "Wrong side"], summary))
    points = Points(x_col, y_col, [(sample, xs, ys) for sample, (xs, ys) in groups.items()],
                    note=f"The corrected positions of {total:,} value{'s' if total != 1 else ''}, slid "
                         f"along a slope of {slope:.4g}.", title="Corrected for evaporation", name=y_col)
    return {"": [out], "points": [points]}, StepOutput(opts.get("title") or "Correct for evaporation",
                                                       body, [], None)


def _validate_correct(opts, context):
    wired = getattr(context, "wired", None) or set()
    if not opts.get("samples"):
        return "Choose the samples to correct."
    if not opts.get("x") or not opts.get("y"):
        return "Choose the δ¹⁸O and δ²H columns."
    if opts["x"] == opts["y"]:
        return "The two columns must be different."
    if opts.get("slope") is None and "slope_line" not in wired:
        return "Give the evaporation slope, or choose a line on the Inputs page to use its slope."
    if "water_line" not in wired:                     # a connected line is the water line, whatever is chosen
        if _is_samples(opts):
            if not opts.get("line_samples"):
                return "Choose the samples that define the water line, or choose or give a line."
            if set(opts["line_samples"]) & set(opts["samples"]):
                return "A sample cannot both be corrected and define the water line it is corrected onto."
        if _is_custom(opts) and (opts.get("ref_slope") is None or opts.get("ref_intercept") is None):
            return "Give the water line's slope and intercept."
    return None


correct_evaporation = Node(
    "correct_evaporation", "Correct for evaporation", "Transform",
    [Port("table", (TABLE,), "Table"),
     line_port("slope_line", "Evaporation line",
               "Optional: choose a line (a Fit a line through all the points, or a Line through points) to "
               "use its slope as the evaporation slope, in place of the number on the Data page",
               "Use the slope typed on the Data page"),
     line_port("water_line", "Water line",
               "Optional: choose a line to slide the samples onto, in place of the water line chosen on "
               "the Data page", "Use the water line chosen on the Data page")],
    TABLE,
    [
        Field("samples", "Samples to correct", SAMPLES, unchecked=True, page=DATA_PAGE,
              hint="The waters that have evaporated: a lake, a leaf, a soil water"),
        Field("x", "δ¹⁸O column", DIMENSION, numeric_only=True, page=DATA_PAGE),
        Field("y", "δ²H column", DIMENSION, numeric_only=True, nth=1, page=DATA_PAGE),
        Field("slope", "Evaporation slope", NUMBER, page=DATA_PAGE,
              hint="δ²H per δ¹⁸O of the line evaporation moves a sample along: about 4 to 6 for open "
                   "water, 2 to 4 for leaves and soils. Type it, or leave it blank and choose a line "
                   "on the Inputs page (a chosen line is used instead of this number)"),
        Field("line", "Slide onto", SELECT, choices=LINE_FROM, default="samples", page=DATA_PAGE),
        Field("line_samples", "Samples that define the line", SAMPLES, unchecked=True, page=DATA_PAGE,
              when=_is_samples,
              hint="Unevaporated waters, such as the rain and snow end members; at least three "
                   "points are needed to fit the line"),
        Field("method", "Fit", SELECT, choices=regression.METHODS, default="ols", page=OPTIONS_PAGE,
              when=_is_samples,
              hint="Reduced major axis allows for error in δ¹⁸O as well as δ²H"),
        Field("ref_slope", "Water line slope", NUMBER, signed=True, page=DATA_PAGE, when=_is_custom),
        Field("ref_intercept", "Water line intercept", NUMBER, signed=True, page=DATA_PAGE,
              when=_is_custom),
    ],
    _run_correct, _validate_correct,
    description="Corrects waters for evaporation (or evapotranspiration, ET). A sample that has "
                "evaporated lies up and to the right of the water it started as, along a line of a "
                "known slope; this slides it back along that slope until it meets a water line, "
                "giving its composition before evaporation. Put the corrected columns through "
                "End-member mixing or Hydrograph separation with the end members (rain, snow) to "
                "find what each sample was made from. The corrected positions come out as plain "
                "points as well, for a Scatterplot.",
    extras=(Output("points", POINTS, "Corrected points"),), output_label="Corrected table")


EVAPORATION_NODES = [correct_evaporation]
