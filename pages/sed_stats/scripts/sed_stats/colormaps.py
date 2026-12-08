"""
Colour maps and colour names, for styling a graph.

A map is ten evenly spaced colours (anchors) that are blended between, so any number of series can
be given distinct colours along it, and a surface or a colour bar can be drawn with the same map.
The anchors are those of the matplotlib/Plotly maps of the same names.
"""
import re

MAPS = {
    "viridis": ("Viridis", ["#440154", "#482878", "#3e4a89", "#31688e", "#26828e", "#1f9e89",
                            "#35b779", "#6dcd59", "#b4de2c", "#fde725"]),
    "plasma": ("Plasma", ["#0d0887", "#46039f", "#7201a8", "#9c179e", "#bd3786", "#d8576b",
                          "#ed7953", "#fb9f3a", "#fdca26", "#f0f921"]),
    "magma": ("Magma", ["#000004", "#180f3d", "#440f76", "#721f81", "#9e2f7f", "#cd4071",
                        "#f1605d", "#fd9567", "#fec98d", "#fcfdbf"]),
    "inferno": ("Inferno", ["#000004", "#1b0c41", "#4a0c6b", "#781c6d", "#a52c60", "#cf4446",
                            "#ed6925", "#fb9b06", "#f7d13d", "#fcffa4"]),
    "cividis": ("Cividis (colour-blind safe)", ["#00224e", "#123570", "#3b496c", "#575d6d", "#707173",
                                                "#8a8678", "#a59c74", "#c3b369", "#e1cc55", "#fee838"]),
    "turbo": ("Turbo (rainbow)", ["#30123b", "#4662d7", "#36aaf9", "#1ae4b6", "#72fe5e", "#c7ef34",
                                  "#faba39", "#f66b19", "#ca2a04", "#7a0403"]),
    "spectral": ("Spectral", ["#9e0142", "#d53e4f", "#f46d43", "#fdae61", "#fee08b", "#e6f598",
                              "#abdda4", "#66c2a5", "#3288bd", "#5e4fa2"]),
    "rdbu": ("Red to blue (diverging)", ["#67001f", "#b2182b", "#d6604d", "#f4a582", "#fddbc7",
                                         "#d1e5f0", "#92c5de", "#4393c3", "#2166ac", "#053061"]),
    "blues": ("Blues", ["#c6dbef", "#9ecae1", "#6baed6", "#4292c6", "#2171b5", "#08519c",
                        "#08306b"]),
}
CHOICES = {key: label for key, (label, _) in MAPS.items()}

NAMES = {
    "black": "#000000", "white": "#ffffff", "gray": "#808080", "grey": "#808080", "silver": "#c0c0c0",
    "red": "#e41a1c", "orange": "#ff7f00", "yellow": "#f2c500", "green": "#2ca02c", "blue": "#1f77b4",
    "purple": "#7b3fa0", "pink": "#f781bf", "brown": "#8c564b", "teal": "#008080", "navy": "#001f5b",
    "cyan": "#17becf", "magenta": "#d02090", "gold": "#d4a017", "lime": "#7fcf00", "maroon": "#800000",
    "olive": "#808000", "skyblue": "#87ceeb", "coral": "#ff6f61", "tan": "#d2b48c",
}
_HEX = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})$")


def parse_color(text):
    """
    "#rrggbb" for a "#rgb", "#rrggbb" or common colour name (any case); None if it is none of these.
    """
    word = str(text or "").strip().lower()
    word = NAMES.get(word, word)
    if not _HEX.match(word):
        return None
    if len(word) == 4:
        word = "#" + "".join(c * 2 for c in word[1:])
    return word


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def anchors_of(name):
    """The anchor colours of a map: those of a named one, or the list of colours given (a custom map)."""
    return MAPS[name][1] if isinstance(name, str) else list(name)


def parse_map(text):
    """
    The colours of a custom map from "#440154, #21908d, gold": at least two, "#rrggbb" each.

    Raises:
        ValueError: naming the entry that is not a colour, or saying that two are needed
    """
    colors = []
    for entry in re.split(r"[,;\s]+", str(text or "")):
        if not entry:
            continue
        found = parse_color(entry)
        if found is None:
            raise ValueError(f"'{entry}' is not a colour. Give hex codes such as #2a78d6, separated by commas.")
        colors.append(found)
    if len(colors) < 2:
        raise ValueError("A colour map needs at least two colours, such as '#2a78d6, #ffcc00'.")
    return colors


def sample(name, fraction, reverse=False):
    """The colour a fraction (0 to 1) of the way along a map (named, or a list of colours), as "#rrggbb"."""
    anchors = anchors_of(name)
    t = min(1.0, max(0.0, float(fraction)))
    if reverse:
        t = 1.0 - t
    spot = t * (len(anchors) - 1)
    low = min(int(spot), len(anchors) - 2)
    mix = spot - low
    a, b = _rgb(anchors[low]), _rgb(anchors[low + 1])
    return "#" + "".join(f"{round(p + (q - p) * mix):02x}" for p, q in zip(a, b))


def colorscale(name, reverse=False):
    """The map as a Plotly colorscale: [[position, colour], ...]."""
    anchors = anchors_of(name)
    last = len(anchors) - 1
    scale = [[i / last, c] for i, c in enumerate(anchors)]
    if reverse:
        scale = [[1 - p, c] for p, c in reversed(scale)]
    return scale


def spread(name, count, reverse=False):
    """`count` colours spaced along the map (the middle one if there is only one)."""
    if count <= 1:
        return [sample(name, 0.5, reverse)] * max(count, 0)
    return [sample(name, i / (count - 1), reverse) for i in range(count)]
