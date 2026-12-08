"""
Scatterplots: raw grain measurements, one item for each input.

Every other analysis in the app shows a distribution — something estimated from
the grains. This shows the grains. It is the plot to reach for when a density
looks wrong and you want to know whether the data or the kernel is responsible.

`points_from_table` is the step that lifts two columns into `Points`, and
`draw_points` is the graph that plots any Points — grains, an ordination's
samples — with polygons (a hull, a contour) over them.

Each input is one item: it has one colour, one marker shape and one legend entry, named by its block's
title (its `item_title`), however many samples or lines it holds. A group of lines from *Lines of a
given slope* is one item, and so is a Points block of several samples; to give each sample its own
colour and legend entry, make one Points block per sample (the *Samples to point groups* tool).
Ticking "Colour each sample separately" draws the samples and shapes within an input by name instead.
"""
import math
from dataclasses import replace

from antioch.elements import Div, P

from plot_lib import (
    SCATTER_CAP, categorical_color, marker_trace, scatter_trace, series_symbol,
    stacked_subplot_layout, subplot_axes,
)
from workflow_lib import NodeProblem
from workflow_lib.types import Points, Polygons

from .dataset import paired_by_sample, sample_names
from .outputs import aligned
from .plots import make_plot
from .sample_pca import map_traces

CAPTION_STYLE = {"font-size": "13px", "color": "#555", "margin": "0 0 6px 0"}
NOTE_STYLE = {"color": "#6c757d"}

# One neutral colour when nothing is being distinguished.
PLAIN_COLOR = "#4a5568"
LINK_COLOR = "#999"
STACK_ROW_HEIGHT = 190    # pixels of each panel of a stacked scatterplot
STACK_CHROME = 110        # and of its title and x axis
LONG_LEGEND = 28          # characters; a legend entry longer than this puts the legend below the plot


def points_from_table(rows, sample_col, x_dimension, dimension, opts):
    """
    `dimension` against `x_dimension`, per sample.

    Raises:
        NodeProblem: for an unset or repeated axis, a non-numeric axis, or no
            grain with both values
    """
    if not x_dimension:
        raise NodeProblem("Choose an x dimension.")
    if x_dimension == dimension:
        raise NodeProblem(f"'{dimension}' is already the x dimension; pick a "
                          f"different y dimension.")
    try:
        grouped = paired_by_sample(rows, sample_col, x_dimension, dimension,
                                   opts.get("samples"))
    except ValueError:
        raise NodeProblem(
            f"'{dimension}' is not numeric, so it cannot be a scatter axis.")
    if not grouped:
        raise NodeProblem(f"No paired '{x_dimension}' and '{dimension}' values.")

    total = sum(len(values[0]) for values in grouped.values())
    # Colour keyed to the sample's place in the spreadsheet, not its place in
    # the current selection — so a sample keeps its colour when the selection
    # changes and two outputs stay comparable.
    order = {name: index
             for index, name in enumerate(sample_names(rows, sample_col))}
    return Points(
        x_title=x_dimension, y_title=dimension,
        groups=[(sample, list(v[0]), list(v[1])) for sample, v in grouped.items()],
        note=(f"{total:,} grains across {len(grouped)} "
              f"sample{'s' if len(grouped) != 1 else ''}."),
        meta={"order": order}, name=dimension)


def draw_points(charts, layers, opts):
    """
    Plot one or more layers on shared axes.

    Args:
        layers: Points and Polygons, in the order of the inputs. The first Points layer names the
            axes and the facets. Each layer is one item with its own colour and legend entry
            (or, with color_by_sample, every group is coloured by its name, so a hull drawn for a
            sample matches the sample's points).
        opts: layout ("overlay" or "facet"), color_by_sample, point_size, opacity
    """
    layers = _split_groups(layers)
    clouds = [layer for layer in layers if isinstance(layer, Points)]
    shapes = [layer for layer in layers if isinstance(layer, Polygons)]
    if not clouds and not shapes:
        raise NodeProblem("A scatterplot needs at least one set of points or one outline.")
    # Outlines alone (a watershed) are drawn as they are; the first layer then names the axes.
    base = clouds[0] if clouds else _OutlinesOnly(shapes[0])
    colors = _Colors(layers, clouds, shapes, opts)
    if opts.get("layout") == "facet" and clouds:
        return _facets(charts, base, clouds, shapes, colors, opts)
    return _overlay(charts, base, clouds, shapes, colors, opts)


def stack_groups(batches, panels):
    """
    What each panel of a stacked scatterplot draws, from the batches the graph reads.

    Args:
        batches: the graph's inputs, each a list of the layers one step made (one for each Y dimension
            of a Points block, say); a layer says which input it is from in its `item`
        panels: [[input, ...], ...] — the inputs the user put in each panel, top to bottom, or none
            to make a panel for each item of the inputs (one for each Y dimension), every input in all

    Returns:
        ([[layer, ...], ...] for each panel, [one layer of each input, in the order wired]); an input in
        no panel is drawn in every one, its i-th item in the i-th
    """
    palette = [batch[0] for batch in batches if batch]
    sources = [batch[0].item if batch else None for batch in batches]
    chosen = [[s for s in panel if s in sources] for panel in (panels or [])]
    chosen = [panel for panel in chosen if panel]
    if not chosen:
        return [list(group) for group in aligned(batches)], palette
    placed = {s for panel in chosen for s in panel}
    groups = []
    for i, panel in enumerate(chosen):
        layers = []
        for batch, source in zip(batches, sources):
            if source in panel:
                layers.extend(batch)
            elif source not in placed and batch:
                layers.append(batch[min(i, len(batch) - 1)])
        groups.append(layers)
    return groups, palette


def draw_stack(charts, groups, opts, palette=None):
    """
    Plot several groups of layers as panels stacked top to bottom, sharing one x axis.

    Args:
        groups: [[layer, ...], ...] — a panel for each, in order, each holding the items of one plot
            (every input's i-th Points, say: one Y dimension against the same x; or what the user put
            in each panel). An input has the same colour in every panel, and the legend lists it once.
        palette: one layer of each input, in the order wired, which fixes the colours (the first
            group's layers when not given)
        opts: as for `draw_points`; the panels' axes are their own Points' titles
    """
    split = _split_groups(list(palette) if palette else [layer for group in groups[:1] for layer in group])
    colors = _Colors(split, [l for l in split if isinstance(l, Points)], [l for l in split if isinstance(l, Polygons)],
                     opts) if split else None
    panels = []
    for group in groups:
        layers = _split_groups(list(group))
        clouds = [layer for layer in layers if isinstance(layer, Points)]
        shapes = [layer for layer in layers if isinstance(layer, Polygons)]
        if not clouds and not shapes:
            continue
        base = clouds[0] if clouds else _OutlinesOnly(shapes[0])
        panels.append((base, _traces(base, clouds, shapes, colors, opts), colors))
    if not panels:
        raise NodeProblem("A scatterplot needs at least one set of points or one outline.")
    total = len(panels)
    layout = stacked_subplot_layout(total, shared_xaxis=True)
    axes_opts = {**opts, "equal_scale": False}          # panels of different quantities have no common scale
    traces, listed = [], set()
    for row, (base, found, colors) in enumerate(panels):
        x_axis, y_axis = subplot_axes(row)
        suffix = "" if row == 0 else str(row + 1)
        axes = _axes(base, None, axes_opts)
        layout[f"xaxis{suffix}"].update({k: v for k, v in axes["xaxis"].items() if k != "title"})
        layout[f"yaxis{suffix}"].update(axes["yaxis"])
        if row:
            layout[f"xaxis{suffix}"]["matches"] = "x"          # one x range: zooming one panel zooms all
        if row == total - 1:
            layout[f"xaxis{suffix}"]["title"] = {"text": base.x_title}
        for trace in found:
            trace["xaxis"], trace["yaxis"] = x_axis, y_axis
            key = str((trace.get("meta") or {}).get("item") or trace.get("name"))
            trace["legendgroup"] = key
            if key in listed:
                trace["showlegend"] = False                # the same item in every panel is listed once
            elif trace.get("showlegend", True) is not False:
                listed.add(key)
            traces.append(trace)
    base, _, colors = panels[0]
    title = " · ".join(dict.fromkeys(p[0].y_title for p in panels)) + f" against {panels[-1][0].x_title}"
    layout = _with_legend(layout, traces)
    return Div(make_plot(
        charts, traces, title, panels[-1][0].x_title, base.y_title,
        height=max(380, STACK_ROW_HEIGHT * total + STACK_CHROME), show_legend=len(listed) > 1,
        filename=f"{_filename(base)}_stacked", extra_layout=layout, series=colors.names()).element)


def _split_groups(layers):
    """
    The layers, with each Points that says `meta["by_group"]` made into one item per named group.

    A producer says so where its groups are different kinds of thing rather than samples of one kind
    (the highest and lowest points of a watershed, the pumping well and the monitoring wells), so each
    keeps a colour and a legend entry of its own.
    """
    found = []
    for layer in layers:
        if isinstance(layer, Points) and layer.meta.get("by_group") and len(layer.groups) > 1:
            found.extend(replace(layer, groups=[group], links=[], item=f"{layer.item}#{group[0]}",
                                 item_title=str(group[0]),
                                 extras={a: {group[0]: by.get(group[0]) or [None] * len(group[1])}
                                         for a, by in layer.extras.items()}) for group in layer.groups)
        else:
            found.append(layer)
    return found


class _OutlinesOnly:
    """Stands in for the Points that name a plot's axes when there are none: the axes and title
    come from the first outline."""

    def __init__(self, outline):
        self.x_title, self.y_title = outline.x_title, outline.y_title
        self.title = outline.name or ""
        self.groups, self.meta, self.links, self.note = [], {}, [], ""


def _geographic_ratio(base, clouds, shapes):
    """
    For a plot of longitude against latitude, the y:x scale that makes a degree of latitude look as
    long as a degree of longitude does on the ground at the middle of the data's latitudes (1 / cos latitude), or
    None for any other plot. Without it a watershed is stretched sideways.
    """
    if not (str(base.x_title).startswith("Longitude") and str(base.y_title).startswith("Latitude")):
        return None
    lats = [y for layer in clouds for g in layer.groups for y in g[2]]
    lats += [v[1] for layer in shapes for _, vertices in layer.shapes for v in vertices]
    if not lats:
        return None
    middle = (min(lats) + max(lats)) / 2          # of the extent, not of the vertices' density
    return 1.0 / max(math.cos(math.radians(middle)), 0.05)


class _Colors:
    """
    The colour and shape everything is drawn with.

    Ordinarily each layer is an item with a colour and a shape of its own (`of_item`), named in the
    legend by `title_of`. With `color_by_sample` each name is instead drawn the same in every layer
    (`of`), so a hull drawn for a sample matches the sample's points.
    """

    def __init__(self, layers, clouds, shapes, opts):
        self.per_name = bool(opts.get("color_by_sample", False))
        self.order = dict(clouds[0].meta.get("order", {})) if clouds else {}
        for layer in clouds + shapes:
            names = ([g[0] for g in layer.groups] if isinstance(layer, Points)
                     else [n for n, _ in layer.shapes])
            for name in names:
                self.order.setdefault(name, len(self.order))
        self._layers = [layer for layer in layers if isinstance(layer, (Points, Polygons))]
        # the legend's order is also the order of drawing: the item at the top of the list is drawn on top
        self._listed = {source: i for i, source in enumerate((opts.get("legend") or {}).get("order") or [])}
        self._keys = [layer.item or f"item{i + 1}" for i, layer in enumerate(self._layers)]
        shown = [layer.item_title or getattr(layer, "title", "") or layer.name or f"Series {i + 1}"
                 for i, layer in enumerate(self._layers)]
        self._titles = [title if shown.count(title) == 1 else f"{title} ({key})"
                        for title, key in zip(shown, self._keys)]

    def names(self):
        """Every series drawn, in the order that fixes its colour: the names, or the items' sources."""
        if self.per_name:
            return sorted(self.order, key=self.order.get)
        return list(self._keys)

    def of(self, name):
        index = self.order.get(name, 0)
        return categorical_color(index), series_symbol(index)

    def index_of(self, layer):
        """A layer's place among the items: itself, or the layer of the same input (a stacked panel draws
        its own layers of an input that other panels draw too)."""
        for i, other in enumerate(self._layers):
            if other is layer:
                return i
        if layer.item:
            for i, other in enumerate(self._layers):
                if other.item == layer.item:
                    return i
        raise ValueError("not one of the items drawn")

    def of_item(self, layer):
        index = self.index_of(layer)
        return categorical_color(index), series_symbol(index)

    def rank_of(self, layer):
        """Where a layer stands in the legend's list (0 is the top): as the graph says, else as wired, after those listed."""
        source = (layer.item or "").partition("#")[0]
        return self._listed[source] if source in self._listed else len(self._listed) + self.index_of(layer)

    def key_of(self, layer):
        return self._keys[self.index_of(layer)]

    def title_of(self, layer):
        return self._titles[self.index_of(layer)]


def _traces(base, clouds, shapes, colors, opts, only=None):
    """Every trace for the chosen names (all of them when `only` is None)."""
    traces, links, drawn = [], [], []          # drawn: (place among the inputs, its traces)
    for layer in clouds:
        by_column = layer.meta.get("colors") or {}
        if only is None and layer.meta.get("labeled") and (
                "values" in by_column or "groups" in by_column):
            # Samples coloured by a column: drawn together so the colour scale
            # or the groups' legend covers them all.
            names = [g[0] for g in layer.groups]
            drawn.append((colors.rank_of(layer), map_traces(
                [g[1][0] for g in layer.groups], [g[2][0] for g in layer.groups], names, by_column)))
            if layer.links:
                links.append(_links(layer.links))
            continue
        drawn.append((colors.rank_of(layer), _named_points(layer, colors, opts, only) if colors.per_name
                      else _item_points(layer, colors, opts, only)))
        if only is None and layer.links:
            links.append(_links(layer.links))
    underlay = []                     # shaded fields go beneath the points, not over them
    for layer in shapes:
        place = []
        for trace in _shapes(layer, clouds, colors, only):
            (underlay if trace.pop("_underlay", False) else place).append(trace)
        drawn.append((colors.rank_of(layer), place))
    # the legend's order, points and outlines alike: the top of the list is drawn last, so over the rest
    for rank, found in sorted(drawn, key=lambda pair: -pair[0]):
        for trace in found:
            trace.setdefault("legendrank", 1000 + rank)
        traces.extend(found)
    return underlay + links + traces


def _named_points(layer, colors, opts, only):
    """A layer's points, a trace for each name, coloured by name."""
    traces = []
    for name, xs, ys in layer.groups:
        if only is not None and name != only:
            continue
        color, symbol = colors.of(name)
        if layer.meta.get("labeled"):
            traces.append(marker_trace(xs, ys, name, color=color, labels=[name]))
            continue
        trace = scatter_trace(
            xs, ys, name, color=color, symbol=symbol,
            size=opts.get("point_size", 7),
            opacity=opts.get("opacity", 0.75),
            hover_x=layer.x_title, hover_y=layer.y_title)
        values = _values([(name, xs, ys)], layer)
        if values:
            trace["meta"] = {**(trace.get("meta") or {}), "values": values}
        traces.append(trace)
    return traces


def _item_points(layer, colors, opts, only):
    """A layer's points as one item: a trace, a colour, a legend entry (its block's title)."""
    groups = [g for g in layer.groups if only is None or g[0] == only]
    if not groups:
        return []
    xs = [x for g in groups for x in g[1]]
    ys = [y for g in groups for y in g[2]]
    names = [g[0] for g in groups for _ in g[1]]
    title, key = colors.title_of(layer), colors.key_of(layer)
    color, symbol = colors.of_item(layer)
    if layer.meta.get("labeled"):
        trace = marker_trace(xs, ys, title, color=color, labels=names)
    else:
        trace = scatter_trace(xs, ys, title, color=color, symbol=symbol,
                              size=opts.get("point_size", 7), opacity=opts.get("opacity", 0.75),
                              hover_x=layer.x_title, hover_y=layer.y_title)
    if len(groups) > 1 or layer.meta.get("labeled"):
        trace["text"] = names                   # a point still says which sample it is
        trace["hovertemplate"] = (f"<b>{title}</b><br>%{{text}}<br>{layer.x_title}: %{{x}}<br>"
                                  f"{layer.y_title}: %{{y}}<extra></extra>")
    trace["meta"] = {"role": "points", "item": key, "series": title}
    values = _values(groups, layer)
    if values:
        trace["meta"]["values"] = values
    return [trace]


def _values(groups, layer):
    """{attribute: [value of each point]} the layer's points carry, over `groups` (a trace's worth)."""
    return {attribute: [v for g in groups for v in (by.get(g[0]) or [None] * len(g[1]))]
            for attribute, by in layer.extras.items()}


def _shapes(layer, clouds, colors, only):
    """
    The traces of one Polygons layer. As one item (a trace, a colour, a legend entry for all its
    lines or outlines) unless the layer colours its shapes itself or colours go by name.
    Dashed reference shapes are drawn on every panel and stay apart, named as they are.
    """
    kept, reference = [], []
    for name, vertices in layer.shapes:
        # "Reference" means drawn dashed on every panel of a plot of points; with no points
        # the outline is the plot, and is drawn plainly.
        is_reference = name in layer.reference and bool(clouds)
        if only is not None and name != only and not is_reference:
            continue
        (reference if is_reference else kept).append((name, _path(vertices, layer)))
    traces = [_shape_trace(name, [path], layer, "#444", "reference", name, dash="dash")
              for name, path in reference]
    if colors.per_name or layer.colors:
        for name, path in kept:
            color = layer.colors.get(name) or colors.of(name)[0]
            label = name if layer.fill or layer.bare else f"{name} {'line' if layer.open else 'outline'}"
            traces.append(_shape_trace(name, [path], layer, color, "line" if layer.open else "outline", label))
    elif kept:
        title, key = colors.title_of(layer), colors.key_of(layer)
        traces.append(_shape_trace(title, [path for _, path in kept], layer, colors.of_item(layer)[0],
                                   "line" if layer.open else "outline", title, item=key))
    traces = [t for t in traces if t["x"]]
    return traces + _labels(layer, kept, colors, traces)


def _labels(layer, kept, colors, drawn):
    """
    Text written at the end of each line that has a label (a fit's r²), in its line's colour: one
    text-only trace, left out of the legend and toggled with the line's own entry.
    """
    shown = [(name, layer.labels[name], _path(dict(layer.shapes)[name], layer)) for name, _ in kept
             if layer.labels.get(name)]
    if not shown or not drawn:
        return []
    owner = next((t for t in drawn if (t.get("meta") or {}).get("role") != "reference"), drawn[0])
    xs, ys, text = [], [], []
    for name, label, path in shown:
        if path:
            xs.append(path[-1][0])
            ys.append(path[-1][1])
            text.append(label)
    meta = {"role": "label", **({"item": owner["meta"]["item"]} if (owner.get("meta") or {}).get("item") else {})}
    return [{"type": "scatter", "mode": "text", "x": xs, "y": ys, "text": text, "name": owner["name"],
             "textposition": "top left", "cliponaxis": False, "showlegend": False, "hoverinfo": "skip",
             "textfont": {"color": owner["line"]["color"], "size": 12}, "meta": meta}]


def _path(vertices, layer):
    path = list(vertices)
    if path and not layer.open:
        path.append(path[0])
    return path


def _shape_trace(name, paths, layer, color, role, label, dash=None, item=None):
    """One scatter trace drawing `paths` (a gap between each), the way a layer's shapes are drawn."""
    xs, ys = [], []
    for path in paths:
        if xs:
            xs.append(None)
            ys.append(None)
        xs.extend(v[0] for v in path)
        ys.extend(v[1] for v in path)
    line = {"color": color, "width": 2}
    if dash:
        line["dash"] = dash
    trace = {"type": "scatter", "mode": "lines", "name": label, "x": xs, "y": ys,
             "line": line, "hoverinfo": "skip", "connectgaps": False, "meta": {"role": role}}
    if item:
        trace["meta"].update({"item": item, "series": name})
    if layer.fill and not layer.open and role != "reference":
        trace.update({"fill": "toself", "fillcolor": _with_alpha(color, 0.2),
                      "hoveron": "fills", "hoverinfo": "name", "_underlay": True})
    return trace


def _with_alpha(color, alpha):
    """An rgba() colour from a "#rrggbb" one (any other form is left as it is, unshaded by alpha)."""
    text = str(color).lstrip("#")
    if len(text) == 6:
        try:
            r, g, b = (int(text[i:i + 2], 16) for i in (0, 2, 4))
            return f"rgba({r},{g},{b},{alpha})"
        except ValueError:
            pass
    return color


def _links(links):
    # A None breaks the line between segments; Plotly reads array entries as
    # values, so a non-numeric entry is simply a gap.
    xs, ys = [], []
    for x0, y0, x1, y1 in links:
        xs.extend([x0, x1, None])
        ys.extend([y0, y1, None])
    return {"type": "scatter", "mode": "lines", "x": xs, "y": ys,
            "name": "Nearest neighbor", "connectgaps": False, "hoverinfo": "skip",
            "meta": {"role": "link"},
            "line": {"color": LINK_COLOR, "width": 1, "dash": "dash"}}


def _axes(base, ratio=None, opts=None):
    # Measurements have no reason to reach zero; the default "tozero" would pad
    # a temperature axis down to 0 and waste most of the plot.
    axes = {
        "xaxis": {"title": {"text": base.x_title}, "rangemode": "normal"},
        "yaxis": {"title": {"text": base.y_title}, "rangemode": "normal"},
    }
    for key, option in (("xaxis", "x_scale"), ("yaxis", "y_scale")):
        if (opts or {}).get(option) == "log":
            axes[key]["type"] = "log"
    logged = any(a.get("type") == "log" for a in axes.values())
    if (opts or {}).get("equal_scale") and not logged and not ratio:
        ratio = 1.0                                 # a plan map: a unit looks as long either way
    if ratio and not logged:
        axes["yaxis"].update({"scaleanchor": "x", "scaleratio": ratio})
    if (opts or {}).get("y_reverse"):
        axes["yaxis"]["autorange"] = "reversed"     # depth, drawdown: the larger value lower down
    return axes


def _title(base):
    return base.title or f"{base.x_title} vs {base.y_title}"


def _filename(base):
    return f"{base.x_title}_{base.y_title}_scatter".replace(" ", "_")


def _overlay(charts, base, clouds, shapes, colors, opts):
    traces = _traces(base, clouds, shapes, colors, opts)
    wrapper = Div()
    notes = [layer.note for layer in (clouds or shapes) if layer.note]
    unshown = _off_log_axes(clouds, opts)
    if unshown:
        notes.append(f"{unshown:,} point{'s' if unshown != 1 else ''} with a zero or negative value "
                     "cannot be shown on a log axis.")
    if notes:
        wrapper.add(P(" ".join(notes), style=CAPTION_STYLE))
    wrapper.add(Div(make_plot(
        charts, traces, _title(base), base.x_title, base.y_title,
        height=520, show_legend=len(traces) > 1, filename=_filename(base),
        extra_layout=_with_legend(_axes(base, _geographic_ratio(base, clouds, shapes), opts), traces),
        series=colors.names()).element))

    # Past three series, colour alone cannot keep every pair apart — every
    # series touches every other on a scatter, so it is all pairs that have to
    # separate, not just neighbours. Marker shape carries identity too, which is
    # what makes more than three legible; say so rather than implying the
    # colours alone are doing the work.
    if colors.per_name:
        many = len([g for layer in clouds if not layer.meta.get("labeled") for g in layer.groups])
        what = "samples"
    else:
        many, what = len(colors.names()), "series"
    if many > SCATTER_CAP:
        wrapper.add(P(
            f"Beyond {SCATTER_CAP} {what} the colours alone stop separating "
            f"reliably, so each also has its own marker shape. For many "
            f"samples, 'One plot per sample' reads more clearly.",
            style=NOTE_STYLE))
    return wrapper


def _with_legend(layout, traces):
    """`layout` with the legend below the plot when its entries are long (a block's title can be a sentence),
    where a legend at the side would squeeze the plot."""
    if max((len(str(t.get("name", ""))) for t in traces), default=0) > LONG_LEGEND:
        layout["legend"] = {"orientation": "h", "x": 0, "y": -0.2, "yanchor": "top"}
    return layout


def _off_log_axes(clouds, opts):
    """How many points a log axis cannot draw: those at or below zero on a log axis."""
    log_x, log_y = opts.get("x_scale") == "log", opts.get("y_scale") == "log"
    if not (log_x or log_y):
        return 0
    return sum(1 for layer in clouds for _, xs, ys in layer.groups for x, y in zip(xs, ys)
               if (log_x and x <= 0) or (log_y and y <= 0))


def _facets(charts, base, clouds, shapes, colors, opts):
    """
    One panel per sample, on shared axes.

    Shared ranges are the point: panels that each auto-scale would show every
    sample filling its own frame and hide the differences between them.
    """
    names = [g[0] for g in base.groups]
    all_x = [v for layer in clouds for g in layer.groups for v in g[1]]
    all_y = [v for layer in clouds for g in layer.groups for v in g[2]]
    axes = _axes(base, _geographic_ratio(base, clouds, shapes), opts)
    y_range = _padded(all_y, log=opts.get("y_scale") == "log")
    limits = {"xaxis": {**axes["xaxis"], "range": _padded(all_x, log=opts.get("x_scale") == "log")},
              "yaxis": {**axes["yaxis"], "range": y_range[::-1] if opts.get("y_reverse") else y_range}}
    limits["yaxis"].pop("autorange", None)          # an explicit range, already turned round if need be

    ranges = {"x": (min(all_x), max(all_x)), "y": (min(all_y), max(all_y)),
              "point": (1, max(len(g[1]) for layer in clouds for g in layer.groups))}
    for attribute in dict.fromkeys(a for layer in clouds for a in layer.extras):
        held = [v for layer in clouds for by in [layer.extras.get(attribute) or {}] for vs in by.values()
                for v in vs if v is not None and v == v]
        if held:
            ranges[f"attr:{attribute}"] = (min(held), max(held))
    wrapper = Div(P(f"{len(names)} samples on shared axes.", style=CAPTION_STYLE))
    for name in names:
        traces = _traces(base, clouds, shapes, colors, opts, only=name)
        wrapper.add(Div(make_plot(
            charts, traces, f"{name} — {base.x_title} vs {base.y_title}",
            base.x_title, base.y_title, height=380, show_legend=False,
            filename=f"{name}_{_filename(base)}", extra_layout=limits,
            series=colors.names(), ranges=ranges).element))
        count = len(dict((g[0], g[1]) for g in base.groups)[name])
        wrapper.add(P(f"n = {count:,}",
                      style={**CAPTION_STYLE, "margin": "0 0 14px 0"}))
    return wrapper


def _padded(values, fraction=0.04, log=False):
    """A range with a little air, so points never sit on the frame; in powers of ten on a log axis
    (where a value that is zero or below cannot be drawn and is left out)."""
    if log:
        values = [math.log10(v) for v in values if v > 0] or [0.0]
    low, high = min(values), max(values)
    pad = (high - low) * fraction or (abs(low) * 0.04 or 1.0)
    return [low - pad, high + pad]
