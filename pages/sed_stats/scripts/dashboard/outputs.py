"""Assembling a step's output: tabs for a batch, and lining batches up."""
from antioch.event import when

from dataclasses import replace

from ui_lib import TabItem, TabView
from workflow_lib import NodeProblem


def tabbed(charts, titles, contents):
    """
    One body for a batch of results: the result itself when there is one, else a
    tab view with a tab each (plots sized while their tab was hidden are re-fit
    when it is shown).

    Returns:
        (body, tabview) — tabview is None for a single result
    """
    if len(contents) == 1:
        return contents[0], None
    tabview = TabView(tabs=[TabItem(title, content)
                            for title, content in zip(titles, contents)])

    @when(tabview.events.change)
    def on_tab(sender, *args):
        for _, chart in charts:
            chart.resize()

    return tabview.element, tabview


def pooled(layers):
    """
    One Points from several, so a block that reads "points" can read any number of inputs.

    Groups with the same name are joined (their points, and their weights if they have any) and the rest
    are kept, in the order met. The inputs must plot the same two dimensions.

    Raises:
        NodeProblem: if they plot different dimensions, or only some of them are weighted
    """
    layers = list(layers)
    first = layers[0]
    if len(layers) == 1:
        return first
    for other in layers[1:]:
        if (other.x_title, other.y_title) != (first.x_title, first.y_title):
            raise NodeProblem(
                f"The inputs plot different dimensions: {first.y_title} against {first.x_title}, and "
                f"{other.y_title} against {other.x_title}.")
    groups, weights, extras = {}, {}, {}
    names = list(dict.fromkeys(a for layer in layers for a in layer.extras))
    for layer in layers:
        given = layer.meta.get("weights") or {}
        for name, xs, ys in layer.groups:
            held = groups.setdefault(name, ([], []))
            held[0].extend(xs)
            held[1].extend(ys)
            if name in given:
                weights.setdefault(name, []).extend(given[name])
            for attribute in names:                      # a layer without it leaves its points without a value
                values = (layer.extras.get(attribute) or {}).get(name) or [None] * len(xs)
                extras.setdefault(attribute, {}).setdefault(name, []).extend(values)
    if weights and any(len(weights.get(name, [])) != len(held[0]) for name, held in groups.items()):
        raise NodeProblem("Some of the inputs are weighted and others are not, so the points cannot be joined.")
    meta = dict(first.meta)
    meta["order"] = {name: i for i, name in enumerate(dict.fromkeys(
        n for layer in layers for n in layer.meta.get("order", {})))}
    if weights:
        meta["weights"] = weights
    else:
        meta.pop("weights", None)
    note = " ".join(dict.fromkeys(layer.note for layer in layers if layer.note))
    return replace(first, groups=[(name, xs, ys) for name, (xs, ys) in groups.items()], links=[],
                   meta=meta, note=note, extras=extras)


def aligned(batches):
    """
    Pair up the items of several batches, index by index.

    A graph with several inputs draws their i-th items together. A batch of one
    is repeated against a longer one, so a single hull can sit over every
    dimension's scatter; otherwise the batches must be the same length.

    Returns:
        [(item_from_batch_0, item_from_batch_1, ...), ...]
    """
    if not batches:
        return []
    size = max(len(batch) for batch in batches)
    for batch in batches:
        if len(batch) not in (1, size):
            raise NodeProblem(
                f"The inputs have {sorted({len(b) for b in batches})} items; "
                "they can only be drawn together when they match or one has a "
                "single item.")
    if any(len(batch) == 0 for batch in batches):
        return []
    return [tuple(batch[i if len(batch) > 1 else 0] for batch in batches)
            for i in range(size)]
