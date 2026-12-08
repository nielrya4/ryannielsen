"""What a basin shows when clicked, built as Antioch elements for a Leaflet popup: a header, the
stats behind the map's current coloring, then what drives the hazard. Nothing the land manager
would not act on (OBJECTID, shape length in meters) is shown."""
from antioch.elements import Div, H3, Span

from . import config as c
from .data import ACRES_PER_KM2, LABELS, LAYERS, STORM, color


def _bar(label, value, color_, text):
    """One labelled bar; value is 0-100."""
    track = Div(Div(style={**c.BAR_FILL_STYLE, "width": f"{max(0.0, min(100.0, value))}%",
                           "background-color": color_}),
                style=c.BAR_TRACK_STYLE)
    return Div(Span(label), track, Span(text, style=c.VALUE_STYLE), style=c.BAR_ROW_STYLE)


def _heading(text):
    return Div(text, style=c.POPUP_HEADING_STYLE)


def _stats(rows):
    grid = Div(style=c.STAT_GRID_STYLE)
    for label, value in rows:
        grid.add(Span(label), Span(value, style=c.VALUE_STYLE))
    return grid


def _percent(p):
    """A probability for people: under 1% says so instead of rounding to 0%."""
    return "<1%" if p < 0.005 else f"{p:.0%}"


def _hazard(p):
    score = p["likelihood_class"] + p["volume_class"]
    return [_heading("How this ranking is made"),
            _stats([("Likelihood score", f"{p['likelihood_class']} of 5"),
                    ("Volume score", f"{p['volume_class']} of 4"),
                    ("Combined", f"{score} → {LABELS['hazard'][str(p['hazard_class'])]}")]),
            Div("Scores 2–3 rank low, 4–6 moderate and 7–9 high.", style=c.META_STYLE)]


def _likelihood(p):
    return [_heading(f"Chance of a debris flow in a {STORM['label']}"),
            Div(Span(_percent(p["likelihood"]), style=c.BIG_STYLE),
                Span(f"class {LABELS['likelihood'][str(p['likelihood_class'])]}",
                     style=c.RANGE_STYLE))]


def _volume(p):
    return [_heading(f"Predicted volume in a {STORM['label']}"),
            Div(Span(f"{p['volume']:,.0f} m³", style=c.BIG_STYLE),
                Span(f"likely {p['volume_min']:,.0f}–{p['volume_max']:,.0f} m³",
                     style=c.RANGE_STYLE))]


# coloring (layers.json id) -> the stats behind it
SECTIONS = {"hazard": _hazard, "likelihood": _likelihood, "volume": _volume}


def _drivers(p):
    acres = p["area_km2"] * ACRES_PER_KM2
    return [_heading("What is driving it"),
            _bar("Burned high or mod.", p["burned_pct"], "#b30000", f"{p['burned_pct']:.0f}%"),
            _bar("Steep ground (≥30%)", p["steep_pct"], "#8a6d3b", f"{p['steep_pct']:.0f}%"),
            Div(f"Basin size: {acres:,.0f} acres", style={**c.META_STYLE, "margin-top": "6px"})]


def title(p, layer):
    """The headline, in the terms of the coloring the dot beside it comes from."""
    label = LABELS[layer][str(p[LAYERS[layer]["field"]])]
    return {"hazard": f"{label} debris-flow hazard",
            "likelihood": f"{label} chance of a debris flow",
            "volume": f"Debris flow of {label}"}[layer]


class Popup:
    """
    A basin's popup under one coloring.

    Attributes:
        element - the content (an Antioch Div) to hand to Leaflet
    """

    def __init__(self, p, layer):
        self.element = Div(style=c.POPUP_STYLE)
        self.element.add(
            H3(Span(style={**c.DOT_STYLE, "background-color": color(p["id"], layer)}),
               Span(title(p, layer)), style=c.POPUP_TITLE_STYLE),
            Div(f"Drainage basin {p['id']} · {STORM['label']} "
                f"({STORM['intensity_mmh']:g} mm/h for 15 minutes)", style=c.META_STYLE),
            *SECTIONS[layer](p),
            *_drivers(p))
