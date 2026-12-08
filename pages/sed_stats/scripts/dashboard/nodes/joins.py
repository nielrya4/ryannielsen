"""
Join points: several Points blocks as one, or reduced to one point per group.

    Join points   Points (several) -> Points   the inputs' groups together, optionally as one group,
                                               or one per input, and optionally as the mean or median
                                               of each group

For when the points of several blocks (a block for each sample, say, from the Samples to point groups
tool) should be treated as one: fitted with one line, outlined with one hull, or crossed with another
line as a single point each.
"""
import statistics
from dataclasses import replace

from antioch.elements import Div, P

from workflow_lib import NodeProblem, POINTS, Port
from workflow_lib.types import Points

from ..outputs import aligned, pooled
from ..tables import result_table
from .base import Field, Node, SELECT, StepOutput, TEXT, DATA_PAGE, OPTIONS_PAGE

NOTE = {"font-size": "13px", "color": "#555", "margin": "0 0 6px 0"}

HOW = {"keep": "Keep each sample (groups with the same name are joined)",
       "one": "All the points in one group",
       "input": "One group for each input (named by its block's title)"}
REDUCE = {"none": "Keep every point", "mean": "The mean of each group (weighted, if the points are)",
          "median": "The median of each group"}


def _mean(xs, ys, weights):
    if weights and len(weights) == len(xs) and sum(weights) > 0:
        total = sum(weights)
        return (sum(w * x for w, x in zip(weights, xs)) / total, sum(w * y for w, y in zip(weights, ys)) / total)
    return statistics.fmean(xs), statistics.fmean(ys)


def _titles(group):
    """What each input is called: its block's title, told apart where two share one."""
    shown = [layer.item_title or layer.name or f"Input {i + 1}" for i, layer in enumerate(group)]
    return [title if shown.count(title) == 1 else f"{title} ({layer.item or i + 1})"
            for i, (title, layer) in enumerate(zip(shown, group))]


def _single(layer, name, weights=True):
    """All of a layer's groups as one group called `name`, with their weights and other values."""
    held = layer.meta.get("weights") or {}
    meta = {k: v for k, v in layer.meta.items() if k not in ("order", "weights")}
    if held and weights:
        meta["weights"] = {name: [w for g in layer.groups for w in held.get(g[0], [])]}
    extras = {a: {name: [v for g in layer.groups for v in (by.get(g[0]) or [None] * len(g[1]))]}
              for a, by in layer.extras.items()}
    return replace(layer, groups=[(name, [x for g in layer.groups for x in g[1]],
                                   [y for g in layer.groups for y in g[2]])],
                   links=[], meta=meta, extras=extras)


def _reduced(values, how, weights=None):
    """The mean or median of the values that exist, or None when none do."""
    kept = [(v, weights[i] if weights and i < len(weights) else 1.0) for i, v in enumerate(values)
            if v is not None and v == v]
    if not kept:
        return None
    if how == "median":
        return statistics.median(v for v, _ in kept)
    total = sum(w for _, w in kept)
    return sum(v * w for v, w in kept) / total if total > 0 else statistics.fmean(v for v, _ in kept)


def _run_join(inputs, opts):
    how, reduce_to = opts.get("how", "keep"), opts.get("reduce", "none")
    batch, cards = [], []
    for group in aligned(inputs["points"]):
        if how == "input":
            joined = pooled([_single(layer, title, weights=False)
                             for title, layer in zip(_titles(group), group)])
            joined.meta.pop("weights", None)
        else:
            joined = pooled(group)
            if how == "one":
                joined = _single(joined, (opts.get("name") or "").strip() or "Joined points")
        weights = joined.meta.get("weights") or {}
        counts = {name: len(xs) for name, xs, _ in joined.groups}
        if reduce_to != "none":
            groups, extras = [], {a: {} for a in joined.extras}
            for name, xs, ys in joined.groups:
                if not xs:
                    continue
                if reduce_to == "mean":
                    x, y = _mean(xs, ys, weights.get(name))
                else:
                    x, y = statistics.median(xs), statistics.median(ys)
                groups.append((name, [x], [y]))
                for attribute, by in joined.extras.items():
                    extras[attribute][name] = [_reduced(by.get(name) or [], reduce_to, weights.get(name))]
            joined = replace(joined, groups=groups, links=[], extras=extras,
                             meta={k: v for k, v in joined.meta.items() if k != "weights"})
        if not joined.groups:
            raise NodeProblem("There are no points to join.")
        total = sum(counts.values())
        said = {"mean": ", each reduced to its mean", "median": ", each reduced to its median"}.get(reduce_to, "")
        note = (f"{total:,} point{'s' if total != 1 else ''} from {len(group)} input{'s' if len(group) != 1 else ''} "
                f"in {len(joined.groups)} group{'s' if len(joined.groups) != 1 else ''}{said}.")
        joined = replace(joined, note=note)               # never the input's own object: it is cached
        batch.append(joined)
        rows = [[name, f"{counts.get(name, 0):,}", f"{xs[0]:.4g}" if len(xs) == 1 else "", f"{ys[0]:.4g}" if len(xs) == 1 else ""]
                for name, xs, ys in joined.groups]
        cards.append(Div(P(note, style=NOTE),
                         result_table(["Group", "Points in", joined.x_title, joined.y_title], rows)
                         if reduce_to != "none" else
                         result_table(["Group", "Points"], [[n, f"{c:,}"] for n, c in counts.items()])))
    return batch, StepOutput(opts.get("title") or "Join points", Div(*cards), [], None)


join_points = Node(
    "join_points", "Join points", "Transform",
    [Port("points", (POINTS,), "Points", multiple=True,
          hint="The blocks to join, each with the same two dimensions")], POINTS,
    [
        Field("how", "Join as", SELECT, choices=HOW, default="keep", page=DATA_PAGE),
        Field("name", "Name of the group", TEXT, page=DATA_PAGE,
              when=lambda o: o.get("how") == "one",
              hint="Blank is “Joined points”"),
        Field("reduce", "Reduce each group to", SELECT, choices=REDUCE, default="none", page=OPTIONS_PAGE,
              hint="One point for each group: its mean (weighted by the amount column, if the Points had "
                   "one) or median, in each dimension. Gives a line or a hull something to go through"),
    ],
    _run_join, None,
    description="Joins the points of several blocks into one Points block, to fit one line through them, "
                "outline them together or pass a line through them. Choose whether samples keep their "
                "groups, everything becomes one group, or each input becomes a group named by its block; "
                "and optionally reduce each group to its mean or median, an aggregated block with a "
                "point for each group.")


JOIN_NODES = [join_points]
