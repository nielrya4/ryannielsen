"""
How a graph is drawn, set from the graph's own dialog: the Style section of its Options page, with a
**Style…** button for the whole graph and one for each series wired in.

A graph step keeps its styling in its own options, as rules by the part of the graph they are for:

    {"all": {...}, "points": {...}, "lines": {...}, "outlines": {...}, "step:s5": {...}}

"all" is everything on the graph; "points", "lines" and "outlines" are kinds of part; "step:s5" is the
series that come from the step wired in as s5 (every line drawn back to a water line, say). Each rule
holds the settings of one `workflow_lib.types.Style`; a setting left blank leaves what the graph drew.
Rules apply from the widest to the narrowest, so a narrower one wins where they overlap and a graph
needs no more than a general look and a few exceptions.

`styles_for` turns a graph step's rules into the Styles `plot_lib.apply_style` takes.
"""
import re

from workflow_lib import NodeProblem
from workflow_lib.types import Points, Polygons, Style

from sed_stats import colormaps

from .nodes.base import COLOR, CHECKBOX, Field, NUMBER, Node, SELECT, TEXT, UNSTYLED

STEP = "step:"
SETTINGS_KEY = "style_settings"       # the Style… dialog's own node: a graph in shape, but not one to style
COLORS_PAGE, POINTS_PAGE, LINES_PAGE = "Colours", "Points", "Lines and outlines"

KIND_TARGETS = {"all": "Everything on the graph", "points": "All points",
                "lines": "All lines (open lines, such as a fit)",
                "outlines": "All outlines (closed shapes, such as a hull)"}
COLOR_MODES = {                  # as a rule keeps them ("list" is from before the dialog dropped it)
    "auto": "As the graph draws them", "one": "One colour for everything", "list": "A colour for each series, typed in",
    "series": "A colour map, stepped along the series", "value": "A colour map, by each point's value",
}
FORM_MODES = {                   # as the Style… dialog offers them: a map covers "series" and "value"
    "auto": "As the graph draws them (a colour for each series)",
    "one": "One colour for everything",
    "map": "A colour map",
}
COLOR_BY = {"series": "Each series, a step along the map", "x": "Each point's x value",
            "y": "Each point's y value", "point": "Each point's place in its series"}
ATTRIBUTE = "attr:"              # a value a point carries, in `value_of` and in the colour-by choices
CUSTOM = "custom"
MAP_CHOICES = {**colormaps.CHOICES, CUSTOM: "Custom colours…"}
SYMBOLS = {"": "As drawn (a shape for each series)", "circle": "Circle", "square": "Square",
           "diamond": "Diamond", "triangle-up": "Triangle", "cross": "Cross", "x": "X", "star": "Star"}
DASHES = {"": "As drawn", "solid": "Solid", "dash": "Dashed", "dot": "Dotted",
          "dashdot": "Dash and dot", "longdash": "Long dashes"}

# What a rule holds, with what each is when it says nothing
DEFAULTS = {"colors": "auto", "color": "#2a78d6", "names": None, "colormap": "viridis", "custom_colors": "", "reverse": False,
            "value_of": "x", "size": None, "opacity": None, "symbol": "", "width": None, "dash": "",
            "fill_opacity": None, "legend": ""}


def _mode(opts, *modes):
    return (opts.get("colors") or "auto") in modes


def parse_list(text):
    """
    ({lowercase name: "#rrggbb"}, [colours in order]) from "Rain = blue, Snow = #00aaff, red".

    Raises:
        NodeProblem: naming the entry that is not a colour
    """
    names, palette = {}, []
    for entry in re.split(r"[,;\n]+", str(text or "")):
        entry = entry.strip()
        if not entry:
            continue
        name, _, color = entry.rpartition("=") if "=" in entry else ("", "", entry)
        found = colormaps.parse_color(color)
        if found is None:
            raise NodeProblem(f"'{color.strip()}' is not a colour. Use a name such as blue or orange, or "
                              "a code such as #2a78d6, written as 'Rain = blue' to colour one series.")
        if name.strip():
            names[name.strip().lower()] = found
        else:
            palette.append(found)
    return names, palette


def to_form(rule):
    """A stored rule as the Style… dialog's form shows it: "series" and "value" are a colour map, coloured by ..."""
    form = {**DEFAULTS, **(rule or {})}
    if form["colors"] == "series":
        form.update(colors="map", colour_by="series")
    elif form["colors"] == "value":
        form.update(colors="map", colour_by=form["value_of"] or "x")
    return form


def from_form(opts):
    """The rule's settings a form holds, as stored ("map" is "series" or "value" by what it colours by)."""
    rule = {k: opts.get(k) for k in DEFAULTS}
    if opts.get("colors") == "map":
        by = opts.get("colour_by") or "series"
        rule["colors"] = "series" if by == "series" else "value"
        if by != "series":
            rule["value_of"] = by
    return rule


def map_of(rule):
    """The colour map a rule names: the key of a named one, or the list of colours of a custom one.

    Raises:
        NodeProblem: for custom colours that cannot be read
    """
    if (rule.get("colormap") or "viridis") != CUSTOM:
        return rule.get("colormap") or "viridis"
    try:
        return colormaps.parse_map(rule.get("custom_colors"))
    except ValueError as problem:
        raise NodeProblem(str(problem)) from None


def series_of(layers):
    """The lowercase names of the series in some Points and Polygons."""
    names = []
    for layer in layers:
        found = ([g[0] for g in layer.groups] if isinstance(layer, Points)
                 else [n for n, _ in layer.shapes] if isinstance(layer, Polygons) else [])
        names += [str(n).strip().lower() for n in found]
    return list(dict.fromkeys(names))


def clean_rule(rule):
    """
    The settings of a rule that count: those the colouring chosen uses and those not left blank.
    (A colour map chosen and then left unused by choosing "As the graph draws them" is not kept.)
    """
    mode = rule.get("colors") or "auto"
    kept = {}
    if mode != "auto":
        kept["colors"] = mode
    if mode == "one":
        kept["color"] = rule.get("color")
    if mode == "list":
        kept["names"] = rule.get("names")
    if mode in ("series", "value"):
        kept["colormap"] = rule.get("colormap") or "viridis"
        if kept["colormap"] == CUSTOM:
            kept["custom_colors"] = rule.get("custom_colors")
        if rule.get("reverse"):
            kept["reverse"] = True
    if mode == "value":
        kept["value_of"] = rule.get("value_of") or "x"
    for key in ("size", "opacity", "symbol", "width", "dash", "fill_opacity", "legend"):
        if rule.get(key) not in (None, ""):
            kept[key] = rule[key]
    return kept


def is_default(rule):
    """Whether a rule changes nothing."""
    return not clean_rule(rule)


LEGEND_POSITIONS = {"": "Automatic (the side, or below when entries are long)", "side": "At the side",
                    "bottom": "Below the plot", "none": "No legend"}


def rule_style(rule, kinds="all", only=(), rank=None):
    """The `Style` a rule's settings describe, for the part of the graph it is for."""
    rule = {**DEFAULTS, **{k: v for k, v in rule.items() if k in DEFAULTS}}
    mode = rule["colors"]
    style = Style(
        colors=mode, color=(colormaps.parse_color(rule["color"]) or "") if mode == "one" else "",
        colormap=map_of(rule) if mode in ("series", "value") else "viridis", reverse=bool(rule["reverse"]),
        value_of=rule["value_of"] or "x", size=rule["size"], opacity=rule["opacity"],
        symbol=rule["symbol"] or "", width=rule["width"], dash=rule["dash"] or "",
        fill_opacity=rule["fill_opacity"], legend=rule["legend"] or "", rank=rank, kinds=kinds, only=list(only))
    if mode == "list":
        style.names, style.palette = parse_list(rule["names"])
    return style


def styles_for(step, inputs):
    """
    The Styles a graph step's rules make, widest part first.

    Args:
        step: the graph step; its options may hold "style" rules
        inputs: what the step reads, `{port: [batch, ...]}` in the order of `step.inputs`

    Raises:
        NodeProblem: for a colour that cannot be read
    """
    options = step.options or {}
    rules = options.get("style") or {}
    found = []
    for key in ("all", "points", "lines", "outlines"):
        if key in rules:
            found.append(rule_style(rules[key], kinds=key))

    def only_for(source):
        """The names an input's traces go by, or None once it is no longer wired in."""
        for port, ids in step.inputs.items():
            if source in ids and ids.index(source) < len(inputs.get(port, [])):
                layers = inputs[port][ids.index(source)]
                # a layer is drawn as one item under its source, or (colouring by name) as its own names
                return series_of(layers) + [layer.item.lower() for layer in layers if getattr(layer, "item", "")]
        return None

    for key, rule in rules.items():
        if key.startswith(STEP) and only_for(key[len(STEP):]) is not None:
            found.append(rule_style(rule, only=only_for(key[len(STEP):])))
    found += legend_styles(options.get("legend"), only_for)
    return found


def legend_styles(legend, only_for):
    """
    The Styles that a graph's legend settings make: one to take each hidden entry out and one to put
    each entry in its place, and one for where the legend stands. `legend` is
    {"order": [source, ...], "hidden": [source, ...], "position": "" | "side" | "bottom"}.
    """
    found = []
    legend = legend or {}
    for rank, source in enumerate(legend.get("order") or []):
        only = only_for(source)
        if only is not None:
            found.append(rule_style({}, only=only, rank=rank))
    for source in legend.get("hidden") or []:
        only = only_for(source)
        if only is not None:
            found.append(rule_style({"legend": "hide"}, only=only))
    if legend.get("position") in ("side", "bottom", "none"):
        found.append(Style(legend_at=legend["position"]))        # last: it may rename entries to wrap them
    return found


def describe(rule):
    """A few words on what a rule does, for the summary."""
    said = []
    mode = rule.get("colors", "auto")
    if mode != "auto":
        said.append(COLOR_MODES[mode].split(" (")[0].lower())
        if mode == "value":
            said[-1] += f" ({str(rule.get('value_of') or 'x').replace(ATTRIBUTE, '')})"
    for label, key in (("size", "size"), ("opacity", "opacity"), ("shape", "symbol"), ("width", "width"),
                       ("dash", "dash"), ("shading", "fill_opacity"), ("legend", "legend")):
        if rule.get(key) not in (None, ""):
            said.append(f"{label} {rule[key]}")
    return ", ".join(said) or "no change"


def _validate(opts, context):
    mode = opts.get("colors", "auto")
    if opts.get("remove"):
        return None
    if mode == "list":
        if not opts.get("names"):
            return "Type the colours, such as 'Rain = blue, Snow = orange', or choose another way of colouring."
        try:
            parse_list(opts["names"])
        except NodeProblem as problem:
            return str(problem)
    if mode == "map" and opts.get("colormap") == CUSTOM:
        try:
            colormaps.parse_map(opts.get("custom_colors"))
        except ValueError as problem:
            return str(problem)
    if opts.get("opacity") is not None and opts["opacity"] > 1:
        return "Opacity runs from 0 (see-through) to 1 (solid)."
    if opts.get("fill_opacity") is not None and not 0 <= opts["fill_opacity"] <= 1:
        return "Shading runs from 0 (none) to 1 (solid)."
    return None


def settings_node(holder):
    """
    The fields of the Style… dialog, as a Node the dialog machinery can show (it is never run or put
    on the canvas). `holder["attributes"]` lists the other values the points being styled carry, to
    colour by.
    """
    def colour_by(context, opts):
        return {**COLOR_BY, **{ATTRIBUTE + a: a for a in holder.get("attributes") or []}}

    def in_map(o):
        return _mode(o, "map", "series", "value")

    node = Node(
        SETTINGS_KEY, "Style", "Graph", [], None,
        [
            Field("colors", "Colour", SELECT, choices=FORM_MODES, default="auto", page=COLORS_PAGE),
            Field("color", "Colour", COLOR, default="#2a78d6", page=COLORS_PAGE,
                  when=lambda o: _mode(o, "one")),
            Field("names", "Colours", TEXT, page=COLORS_PAGE, when=lambda o: _mode(o, "list"),
                  hint="Name each series, as 'Rain = blue, Snow = #00aaff, Lake = orange'"),
            Field("colormap", "Colour map", SELECT, choices=MAP_CHOICES, default="viridis",
                  page=COLORS_PAGE, when=in_map,
                  hint="Also colours heatmaps and other surfaces when this is the whole graph"),
            Field("custom_colors", "Colours of the map", TEXT, page=COLORS_PAGE,
                  when=lambda o: in_map(o) and o.get("colormap") == CUSTOM,
                  hint="Hex codes separated by commas, such as '#2a78d6, #ffffff, #d62728': two or more, "
                       "from the low end of the map to the high end. Or pick colours below to add them"),
            Field("add_color", "Add a colour", COLOR, default="#2a78d6", page=COLORS_PAGE,
                  when=lambda o: in_map(o) and o.get("colormap") == CUSTOM,
                  hint="Choosing a colour adds its code to the end of the list above"),
            Field("colour_by", "Colour by", SELECT, choices=colour_by, default="series", page=COLORS_PAGE,
                  dynamic=True, when=in_map,
                  hint="A colour bar is drawn for a value. Lines, outlines and bars have no values of "
                       "their own, so they take a colour for their place in the order of the series"),
            Field("reverse", "Reverse the map", CHECKBOX, page=COLORS_PAGE, when=in_map),
            Field("size", "Point size", NUMBER, page=POINTS_PAGE,
                  hint="In pixels; blank keeps the graph's (7 on a scatterplot)"),
            Field("opacity", "Opacity", NUMBER, page=POINTS_PAGE,
                  hint="0 to 1; blank keeps the graph's. Also for bars and boxes"),
            Field("symbol", "Marker shape", SELECT, choices=SYMBOLS, default="", page=POINTS_PAGE),
            Field("width", "Line width", NUMBER, page=LINES_PAGE,
                  hint="In pixels; blank keeps the graph's (2 for outlines and lines). Also the outline of bars"),
            Field("dash", "Line style", SELECT, choices=DASHES, default="", page=LINES_PAGE,
                  hint="Dashed reference lines, such as a water line, stay dashed unless this is chosen"),
            Field("fill_opacity", "Shading inside outlines", NUMBER, signed=True, page=LINES_PAGE,
                  hint="0 (none) to 1 (solid) for filled outlines such as hulls; blank keeps the graph's"),
            Field("remove", "Remove this style", CHECKBOX, page=LINES_PAGE,
                  hint="Tick and press Apply to take back everything set here"),
        ],
        None, _validate,
        description="Chooses how this graph looks: its colours (one colour, or a colour map along the series or "
                    "by a value the points carry), point size, marker shape, line width and dash, and the "
                    "shading inside outlines. Anything left blank stays as the graph draws it.")
    node.inputs_page = False          # a style reads nothing: its dialog opens on its colours
    return node


def can_style(node):
    """Whether a block's dialog has a Style section: it is a graph that draws a plot."""
    return node.spec.is_graph and node.key not in UNSTYLED and node.key != SETTINGS_KEY
