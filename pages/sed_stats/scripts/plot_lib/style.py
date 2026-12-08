"""
Restyling finished Plotly traces: colours, sizes, widths, dashes.

`apply_style` reads a `workflow_lib.types.Style` and rewrites copies of the traces a graph built, so
every graph takes a style the same way and no graph has to know about it. A trace is told apart by
what it is: scatter traces with markers are points, scatter traces with lines are lines (or outlines
when they are filled), bars/histograms/boxes are filled shapes, heatmaps and contours are surfaces.
A trace may say which with `meta: {"role": ...}` ("points", "line", "outline", "reference", "link").
Anything the style leaves blank is left as the graph drew it.
"""
import copy
import textwrap
import re

from sed_stats import colormaps

SUFFIXES = (" outline", " line")
SURFACES = ("heatmap", "contour", "histogram2d", "histogram2dcontour")
FILLED = ("bar", "histogram", "box", "violin")


def _base(name):
    """A trace's series: the name without the ' outline'/' line' a drawn shape adds."""
    text = str(name or "")
    for suffix in SUFFIXES:
        if text.endswith(suffix):
            return text[:-len(suffix)]
    return text


def _ident(trace):
    """
    Which series a trace belongs to: the source of the input a graph drew it for, when it says
    (`meta: {"item": ...}`: one item per input), else its name without the ' outline'/' line' a shape adds.
    """
    meta = trace.get("meta") if isinstance(trace.get("meta"), dict) else {}
    return str(meta["item"]) if meta.get("item") else _base(trace.get("name"))


def role_of(trace):
    """What a trace is drawn as: points, line, outline, reference, link, filled, surface or other."""
    given = (trace.get("meta") or {}).get("role") if isinstance(trace.get("meta"), dict) else None
    if given:
        return given
    kind = trace.get("type", "scatter")
    if kind in SURFACES:
        return "surface"
    if kind in FILLED:
        return "filled"
    if kind.startswith("scatter"):
        mode = trace.get("mode", "markers")
        if trace.get("fill") == "toself":
            return "outline"
        if "markers" in mode:
            return "points"
        if "lines" in mode:
            return "line"
    return "other"


def _lookup(style, name):
    return style.names.get(_base(name).strip().lower()) or style.names.get(str(name).strip().lower())


def _alpha(color, alpha):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


KIND_ROLES = {"points": ("points",), "lines": ("line", "reference"), "outlines": ("outline",)}


def _chosen(trace, style):
    """Whether a style applies to a trace: what kind of part it is, and which series it belongs to."""
    role = role_of(trace)
    if role == "link":
        return False
    if style.kinds in KIND_ROLES and role not in KIND_ROLES[style.kinds]:
        return False
    if style.only and not ({_ident(trace).strip().lower(), _ident(trace).partition("#")[0].strip().lower()}
                           & set(style.only)):
        return False
    return True


def apply_style(traces, layout, styles, x_title="", y_title="", order=None, ranges=None):
    """
    (traces, layout) restyled, as copies; the arguments are left as they are.

    Args:
        traces: Plotly trace dicts
        layout: the layout dict (its legend is turned off where a colour bar replaces it)
        styles: a `workflow_lib.types.Style`, a list of them, or None for no change. Each is applied
            in turn to the parts it is for, so a later one overrides an earlier one
        x_title, y_title: axis titles, to name a colour bar after what it colours by
        order: every series of the whole graph, when these traces are only part of it (one panel of
            several), so that a series has the same colour in every panel
        ranges: {"x"|"y"|"point": (low, high)} to colour by value on, when these traces are part of a graph
    """
    if styles is None:
        return traces, layout
    if not isinstance(styles, (list, tuple)):
        styles = [styles]
    if not styles:
        return traces, layout
    traces, layout = copy.deepcopy(traces), copy.deepcopy(layout)
    for style in styles:
        _apply_one(traces, layout, style, x_title, y_title, order, ranges)
    _recolor_labels(traces)
    _place_colorbar(traces, layout)
    if any(style.legend for style in styles):
        # no legend where every entry is hidden, and one where a style asks for an entry
        if not any(t.get("showlegend", True) is not False for t in traces):
            layout["showlegend"] = False
        elif any(style.legend == "show" for style in styles):
            layout["showlegend"] = True
    return traces, layout


def _recolor_labels(traces):
    """Text written beside a line (a fit's r²) takes the colour the line ended up with, and never has a legend entry."""
    lines = {}
    for trace in traces:
        if role_of(trace) in ("line", "outline") and isinstance(trace.get("line"), dict):
            lines.setdefault(_ident(trace), trace["line"].get("color"))
    for trace in traces:
        if role_of(trace) == "label":
            trace["showlegend"] = False
            color = lines.get(_ident(trace))
            if color:
                trace.setdefault("textfont", {})["color"] = color


LEGEND_AT = {"side": {"orientation": "v", "x": 1.02, "y": 1},
             "bottom": {"orientation": "h", "x": 0, "y": -0.2, "yanchor": "top"}}


SIDE_LEGEND_CHARS = 30       # a legend entry at the side is broken into lines this long
LEGEND_PIXELS = 6            # width of a character of a legend entry, to leave room for the legend beside a colour bar
COLORBAR_PIXELS = 110        # a colour bar with its numbers and title


def _place_colorbar(traces, layout):
    """
    Put a colour bar at the right-hand edge of the plot, so that a legend standing at the side is between
    it and the plot, and leave room for both. A bar with no legend at the side stays where Plotly puts it.
    """
    mapped = [t["marker"] for t in traces if isinstance(t.get("marker"), dict)
              and isinstance(t["marker"].get("colorbar"), dict) and isinstance(t["marker"].get("color"), list)]
    if mapped and not any(m.get("showscale") for m in mapped):
        mapped[0]["showscale"] = True          # a narrower style recoloured the one that was to show the bar
    bars = [m["colorbar"] for m in mapped if m.get("showscale")]
    legend = layout.get("legend") or {}
    entries = [max(len(line) for line in str(t.get("name") or "").split("<br>")) for t in traces
               if t.get("showlegend", True) is not False
               and role_of(t) not in ("link", "surface") and t.get("name")]
    if not bars or layout.get("showlegend") is False or not entries or legend.get("orientation", "v") != "v":
        return
    for bar in bars:
        bar.update({"xref": "container", "x": 1, "xanchor": "right"})
    margin = dict(layout.get("margin") or {"l": 60, "r": 20, "t": 50, "b": 50})
    margin["r"] = max(margin.get("r", 20), min(280, LEGEND_PIXELS * max(entries) + 45) + COLORBAR_PIXELS)
    layout["margin"] = margin


def _apply_one(traces, layout, style, x_title, y_title, order, ranges):
    if style.legend_at in LEGEND_AT:
        layout["legend"] = dict(LEGEND_AT[style.legend_at])
        if style.legend_at == "side":
            for trace in traces:           # a legend at the side cannot be wider than the plot leaves room for
                if trace.get("name") and trace.get("showlegend", True) is not False:
                    trace["name"] = "<br>".join(textwrap.wrap(str(trace["name"]), SIDE_LEGEND_CHARS,
                                                              break_long_words=False) or [""])
    elif style.legend_at == "none":
        layout["showlegend"] = False
    everything = style.kinds == "all" and not style.only
    selected = [t for t in traces if _chosen(t, style)]
    names = []
    for trace in selected:
        if role_of(trace) in ("points", "line", "outline", "filled", "other"):
            base = _ident(trace)
            if base not in names:
                names.append(base)
    order = [n for n in (order or []) if not style.only or n.strip().lower() in style.only]
    order += [name for name in names if name not in order]
    mode = style.colors
    by_series = {}
    if mode == "series" or mode == "value":
        by_series = dict(zip(order, colormaps.spread(style.colormap, len(order), style.reverse)))
    elif mode == "one" and style.color:
        by_series = {name: style.color for name in order}
    positional = list(style.palette)

    values = None
    if mode == "value":
        values = {id(t): _values_of(t, style.value_of) for t in selected if role_of(t) == "points"}
        values = {key: held for key, held in values.items() if held is not None}   # a trace without it keeps its colour
        flat = [v for vs in values.values() for v in vs if v is not None]
        low, high = (ranges or {}).get(style.value_of) or ((min(flat), max(flat)) if flat else (0.0, 1.0))
        if high == low:
            high = low + 1.0
    bar_shown = False

    for trace in traces:
        role = role_of(trace)
        if role == "surface":
            if everything and mode in ("series", "value"):
                trace["colorscale"] = colormaps.colorscale(style.colormap, style.reverse)
            continue
        if not _chosen(trace, style):
            continue
        if style.legend:
            trace["showlegend"] = style.legend == "show"
        if style.rank is not None:
            trace["legendrank"] = 1000 + style.rank
        name = trace.get("name")
        base = _ident(trace)
        color = None
        if mode == "list":
            color = _lookup(style, name)
            if color is None and positional and role != "reference" and base in order:
                color = positional[order.index(base) % len(positional)]
        elif role != "reference" and base in by_series:
            color = by_series[base]
        if mode == "value" and role == "points" and id(trace) in values:
            marker = trace.setdefault("marker", {})
            marker.update({"color": values[id(trace)], "colorscale": colormaps.colorscale(
                style.colormap, style.reverse), "cmin": low, "cmax": high,
                "showscale": not bar_shown})
            title = ({"x": x_title, "y": y_title}.get(style.value_of)
                     or (style.value_of[5:] if style.value_of.startswith("attr:") else "Order of the points"))
            marker["colorbar"] = {"title": {"text": title, "side": "right"}}    # kept for whichever trace shows it
            bar_shown = True
            # its legend entry is the marker painted with the map (see plot_lib.chart), not left out
            trace.setdefault("meta", {})["gradient"] = [c for _, c in colormaps.colorscale(
                style.colormap, style.reverse)]
            color = None
        if role == "points":
            marker = trace.setdefault("marker", {})
            if color:
                for key in ("colorscale", "showscale", "colorbar", "cmin", "cmax"):
                    marker.pop(key, None)
                marker["color"] = color
                if isinstance(trace.get("meta"), dict):
                    trace["meta"].pop("gradient", None)
            if style.size is not None:
                marker["size"] = style.size
            if style.opacity is not None:
                marker["opacity"] = style.opacity
            if style.symbol:
                marker["symbol"] = style.symbol
        elif role in ("line", "outline", "reference"):
            line = trace.setdefault("line", {})
            if color:
                line["color"] = color
                if trace.get("fill") == "toself":
                    trace["fillcolor"] = _alpha(color, style.fill_opacity if style.fill_opacity is not None else 0.2)
            if style.width is not None:
                line["width"] = style.width
            if style.dash:
                line["dash"] = style.dash
            if style.fill_opacity is not None and trace.get("fill") == "toself":
                current = color or _hex_of(line.get("color"))
                if current:
                    trace["fillcolor"] = _alpha(current, style.fill_opacity)
        elif role == "filled":
            marker = trace.setdefault("marker", {})
            if color:
                marker["color"] = color
            if style.opacity is not None:
                trace["opacity"] = style.opacity
            if style.width is not None:
                marker.setdefault("line", {})["width"] = style.width
        elif role == "other":
            if color:
                trace.setdefault("marker", {})["color"] = color


def _hex_of(color):
    text = str(color or "")
    return text if re.match(r"^#[0-9a-fA-F]{6}$", text) else None


def _values_of(trace, source):
    """What each point of a trace is coloured by: its x or y, its place, or another value it carries
    ("attr:name", from the trace's meta "values"); None for a trace that does not carry that one."""
    xs, ys = list(trace.get("x") or []), list(trace.get("y") or [])
    if source.startswith("attr:"):
        meta = trace.get("meta") if isinstance(trace.get("meta"), dict) else {}
        held = (meta.get("values") or {}).get(source[5:])
        return None if held is None else [_num(v) for v in held]
    if source == "y":
        return [_num(v) for v in ys]
    if source == "point":
        return list(range(1, len(xs) + 1))
    return [_num(v) for v in xs]


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None
