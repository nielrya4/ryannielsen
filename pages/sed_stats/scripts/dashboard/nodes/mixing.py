"""
End-member mixing from points.

    End-member mixing from points   Points + Points -> Proportions   what share of each mixture came from
                                    each end member, the end members and the mixtures both being points

The end members are Points inputs (one block each, or one group each), so they can be anything a
workflow makes: a sample of the spreadsheet, a block's fitted line's points, the berries moved back along
their evaporation lines. Each end member's mean and spread come from its points. The mixtures are Points
too, solved one point at a time or as the mean of each group. The calculations are in `sed_stats.emma`.
"""
from antioch.elements import Div, P

import numpy as np

from workflow_lib import NodeProblem, POINTS, PROPORTIONS, Port
from workflow_lib.types import Proportions

from sed_stats import emma

from ..tables import result_table
from .base import DATA_PAGE, Field, Node, OPTIONS_PAGE, SELECT, StepOutput
from .isotope import EMMA_CONSTRAINTS, EMMA_SPREADS, NOTE

METHODS = {
    "auto": "Automatic: the mass balance when it can be solved, otherwise sampling",
    "balance": "Mass balance (at most one more end member than tracers)",
    "sampling": "Sampling (any number of end members)",
}
MIXTURES = {"each": "Solve each point on its own", "mean": "Solve the mean of each group"}
BALANCE_TRIALS = {"1000": "1,000", "5000": "5,000", "20000": "20,000"}
SAMPLING_DRAWS = {"20000": "20,000", "100000": "100,000", "500000": "500,000"}
TRACERS = 2                       # a Points has an x and a y
LOW_WEIGHT = 30                   # fewer effective draws than this: nothing explains the mixture


def _end_members(layers):
    """[(name, xs, ys), ...] one for each group of each input; a block of one group is named by its title."""
    found = []
    for layer in layers:
        single = len(layer.groups) == 1
        for name, xs, ys in layer.groups:
            label = (layer.item_title or name) if single else name
            found.append((label, np.array(xs, dtype=float), np.array(ys, dtype=float)))
    names = [name for name, _, _ in found]
    return [(f"{name} ({names[:i].count(name) + 1})" if names.count(name) > 1 else name, xs, ys)
            for i, (name, xs, ys) in enumerate(found)]


def _mixtures(layers, how):
    """
    [(label, (x, y), (x spread, y spread) or None, group), ...]: every point, or the mean of every group.
    A mixture's group is its block's title, so that the points of one block (the berries, each with the
    name of the crossing it came from) are results of one thing, which a Bar chart can draw as one bar.
    """
    found = []
    for layer in layers:
        for name, xs, ys in layer.groups:
            group = layer.item_title or layer.name or name
            xs, ys = np.array(xs, dtype=float), np.array(ys, dtype=float)
            if not len(xs):
                continue
            if how == "mean":
                n = len(xs)
                spread = (xs.std(ddof=1) / np.sqrt(n), ys.std(ddof=1) / np.sqrt(n)) if n > 1 else None
                found.append((name, (xs.mean(), ys.mean()), spread, group))
            else:
                for i, (x, y) in enumerate(zip(xs, ys), 1):
                    found.append((name if len(xs) == 1 else f"{name} {i}", (x, y), None, group))
    return found


def _same_axes(layers):
    first = layers[0]
    for other in layers[1:]:
        if (other.x_title, other.y_title) != (first.x_title, first.y_title):
            raise NodeProblem(
                f"The end members and mixtures need the same two tracers: {first.y_title} against "
                f"{first.x_title} here, but {other.y_title} against {other.x_title} in another input.")


def _run_mixing(inputs, opts):
    source_batches, mixture_batches = inputs["sources"], inputs["mixture"]
    items = max(len(batch) for batch in source_batches + mixture_batches)
    results, tables, notes = [], [], []
    for index in range(items):
        pick = lambda batch: batch[min(index, len(batch) - 1)]
        sources = [pick(b) for b in source_batches]
        mixtures = [pick(b) for b in mixture_batches]
        _same_axes(sources + mixtures)
        ends = _end_members(sources)
        points = _mixtures(mixtures, opts.get("mixture_of", "each"))
        if len(ends) < 2:
            raise NodeProblem("Need at least two end members: wire two or more Points inputs (or one "
                              "with two groups) into End members.")
        if not points:
            raise NodeProblem("The mixture input has no points.")
        tracers = [sources[0].x_title, sources[0].y_title]
        batch, note, rows = _solve(ends, points, tracers, opts)
        results += batch
        tables.append(rows)
        notes.append(note)
    summary = result_table(["Mixture", *results[0].names], tables[0]) if results else None
    body = Div(*[P(text, style=NOTE) for text in dict.fromkeys(notes)], *([summary] if summary else []))
    return results, StepOutput(opts.get("title") or "End-member mixing from points", body, [], None)


def _solve(ends, points, tracers, opts):
    names = [name for name, _, _ in ends]
    means = np.array([[xs.mean(), ys.mean()] for _, xs, ys in ends])
    sds = np.array([[xs.std(ddof=1), ys.std(ddof=1)] if len(xs) > 1 else [0.0, 0.0] for _, xs, ys in ends])
    counts = np.array([len(xs) for _, xs, _ in ends])
    observed = np.array([p for _, p, _, _ in points])
    k = len(ends)
    method = opts.get("method", "auto")
    if method == "auto":
        method = "balance" if k <= TRACERS + 1 else "sampling"
    if method == "balance" and k > TRACERS + 1:
        raise NodeProblem(
            f"{k} end members need at least {k - 1} tracers to be solved by the mass balance; points "
            f"have {TRACERS}. Choose sampling, or use three end members at most.")
    single = [name for name, c in zip(names, counts) if c < 2]
    text = []
    if method == "balance":
        fractions, errors, clipped, used = _balance(means, sds, counts, observed, opts)
        how = "the mass balance, " + ("solved exactly" if k == TRACERS + 1 else f"fitted by least squares ({k} end members)")
        if errors is not None:
            text.append(f"Uncertainty: {used:,} Monte Carlo draws of the end members' means with their "
                        f"{'standard errors' if opts.get('spread', 'se') == 'se' else 'standard deviations'}.")
        if any(clipped):
            text.append("Where the fractions are held between 0 and 100% the fit is not exact: that mixture "
                        "lies outside the end members, so one may be missing or the tracers need "
                        "correcting (for evaporation, say).")
        low = [False] * len(points)
        p_low = p_high = None
    else:
        draws = int(opts.get("draws", 100000))
        got = emma.sample(means, sds, counts, observed, _sampling_spread(points), draws)
        fractions, errors = got["mean"], got["sd"]
        p_low, p_high = got["p2_5"], got["p97_5"]
        how = (f"sampling {got['draws']:,} ways of splitting the whole between {k} end members, each weighted by how "
               "well it explains the mixture, the end members' variability included")
        low = got["ess"] < LOW_WEIGHT
        if any(low):
            far = [label for (label, _, _, _), bad in zip(points, low) if bad]
            text.append(f"{', '.join(far[:6])}{' and more' if len(far) > 6 else ''} lie outside the end members: almost "
                        "no combination explains them, so the shares are the nearest ones, not an answer. "
                        "Correct them (for evaporation, say), or a source is missing.")
    text.insert(0, f"Shares by {how}, in {tracers[1]} against {tracers[0]}.")
    if single:
        text.append(f"{', '.join(single)} {'has' if len(single) == 1 else 'have'} a single point, so "
                    "its own variability is not included.")
    batch, rows = [], []
    for r, (label, _, _, group) in enumerate(points):
        values = list(fractions[r] * 100)
        spread = list(errors[r] * 100) if errors is not None else [float("nan")] * k
        detail = None
        if p_low is not None:
            detail = (["Source", "Mean %", "Std. dev.", "2.5th %ile", "97.5th %ile"],
                      [[n, f"{v:.1f}", f"{e:.1f}", f"{lo * 100:.1f}", f"{hi * 100:.1f}"]
                       for n, v, e, lo, hi in zip(names, values, spread, p_low[r], p_high[r])])
        batch.append(Proportions(
            name=f"{label} from {k} end members", names=names, values=values, errors=spread,
            label="% contribution", note=" ".join(text),
            meta={"label": label, "group": group, **({"detail": detail} if detail else {})}))
        rows.append([label, *[f"{v:.1f} ± {e:.1f}" if e == e else f"{v:.1f}" for v, e in zip(values, spread)]])
    return batch, " ".join(text), rows


def _sampling_spread(points):
    spreads = [s for _, _, s, _ in points]
    if not any(s is not None for s in spreads):
        return None
    return np.array([s if s is not None else (0.0, 0.0) for s in spreads])


def _balance(means, sds, counts, observed, opts):
    kind = opts.get("spread", "se")
    spread = None if kind == "none" else sds / (np.sqrt(counts)[:, None] if kind == "se" else 1.0)
    try:
        fractions, errors, clipped, used = emma.separate(
            means, observed, spread, opts.get("constraint", "bounded") == "bounded",
            int(opts.get("trials", 5000)))
    except ValueError as error:
        raise NodeProblem(str(error)) from None
    return fractions, errors, clipped, used


def _validate_mixing(opts, context):
    return None


emma_points = Node(
    "emma_points", "End-member mixing from points", "Model",
    [Port("sources", (POINTS,), "End members", multiple=True,
          hint="One Points block for each end member (its title names it), or a block with one group for "
               "each. The mean and spread of an end member's points are used. Both axes are the tracers"),
     Port("mixture", (POINTS,), "Mixtures", multiple=True,
          hint="What to explain: sample points, or points a workflow made, such as the berries moved back "
               "along their evaporation lines (Intersect lines)")],
    PROPORTIONS,
    [
        Field("method", "Method", SELECT, choices=METHODS, default="auto", page=DATA_PAGE),
        Field("mixture_of", "Mixtures", SELECT, choices=MIXTURES, default="each", page=DATA_PAGE),
        Field("constraint", "Fractions", SELECT, choices=EMMA_CONSTRAINTS, default="bounded", page=OPTIONS_PAGE,
              when=lambda o: o.get("method", "auto") != "sampling"),
        Field("spread", "Uncertainty from", SELECT, choices=EMMA_SPREADS, default="se", page=OPTIONS_PAGE,
              when=lambda o: o.get("method", "auto") != "sampling"),
        Field("trials", "Monte Carlo draws", SELECT, choices=BALANCE_TRIALS, default="5000", page=OPTIONS_PAGE,
              when=lambda o: o.get("method", "auto") != "sampling" and o.get("spread", "se") != "none"),
        Field("draws", "Draws", SELECT, choices=SAMPLING_DRAWS, default="100000", page=OPTIONS_PAGE,
              when=lambda o: o.get("method", "auto") != "balance"),
    ],
    _run_mixing, _validate_mixing,
    description="End-member mixing with points for the end members and the mixtures, so they can come "
                "from anywhere in a workflow: the shares of each end member in each mixture, from the two "
                "tracers the points are plotted on. With up to three end members it solves the mass "
                "balance (Hooper et al. 1990) with a Monte Carlo uncertainty; with more it samples the "
                "possible shares (after Parnell et al. 2010), weighting each by how well it explains the "
                "mixture and the end members' own variability, and says when nothing does. Draw the "
                "result with a Bar chart.")

MIXING_NODES = [emma_points]
