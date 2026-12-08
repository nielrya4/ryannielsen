"""The sidebar: title, the coloring choices, the chosen coloring's description and legend, and
the fire-severity key (with the acreage the exercise has us calculate)."""
from antioch.elements import Div, H1, H2, Input, Label, P, Span
from antioch.event import when

from . import config as c
from .data import CONFIG, LAYERS, SEVERITY, STORM


class Sidebar:
    """
    Attributes:
        element   - the sidebar's root Div
        on_select - called with a layer id when the viewer picks a coloring
    """

    def __init__(self, initial):
        self.on_select = None
        self._current = initial
        self._choices = {}
        self._description = P("", style=c.DESCRIPTION_STYLE)
        self._legend = Div()
        for layer in CONFIG["layers"]:
            self._choices[layer["id"]] = self._choice(layer)
        total = sum(item["acres"] for item in SEVERITY)
        self.element = Div(
            H1("Post-wildfire concern areas", style=c.TITLE_STYLE),
            P("The fire is out, but the burned slopes can still send debris flows into streams "
              "and onto roads. Which drainage basins should the post-fire team worry about "
              "most?", style=c.LEDE_STYLE),
            H2("Color the basins by:", style=c.HEADING_STYLE),
            *self._choices.values(),
            self._description,
            self._legend,
            H2("Fire severity (BARC)", style=c.HEADING_STYLE),
            *[Div(Span(style={**c.SWATCH_STYLE, "background-color": item["color"]}),
                  Span(item["name"]),
                  Span(f"{item['acres']:,} ac", style=c.LEGEND_VALUE_STYLE),
                  style=c.LEGEND_ROW_STYLE) for item in SEVERITY],
            Div(Span("Mapped area"), Span(f"{total:,} ac", style=c.LEGEND_VALUE_STYLE),
                style={**c.LEGEND_ROW_STYLE, "border-top": f"1px solid {c.RULE}",
                       "padding-top": "4px"}),
            P("Turn fire severity, perimeters, streams, roads and BAER field observations on "
              "and off with the layer control at the top right of the map. Click a basin for "
              "its numbers.", style=c.DESCRIPTION_STYLE),
            style=c.SIDEBAR_STYLE,
        )
        self.show(initial)

    def _choice(self, layer):
        radio = Input("radio", name="coloring", value=layer["id"], style=c.RADIO_STYLE)
        if layer["id"] == self._current:
            radio.set_attribute("checked", "checked")
        label = Label(radio, Span(layer["title"]), style=c.CHOICE_STYLE)

        @when(radio.events.change)
        def on_change(sender, *args):
            self.show(layer["id"])
            if self.on_select:
                self.on_select(layer["id"])

        @when(label.events.mouseenter)
        def on_enter(sender, *args):
            if layer["id"] != self._current:
                label.style.update({"background-color": c.HOVER})

        @when(label.events.mouseleave)
        def on_leave(sender, *args):
            if layer["id"] != self._current:
                label.style.update(c.CHOICE_IDLE)

        return label

    def show(self, layer_id):
        """Mark layer_id as chosen and show its description and legend."""
        self._current = layer_id
        for lid, label in self._choices.items():
            label.style.update(c.CHOICE_ACTIVE if lid == layer_id else c.CHOICE_IDLE)
        layer = LAYERS[layer_id]
        self._description.set_text(layer["description"])
        self._legend.clear()
        self._legend.add(*[
            Div(Span(style={**c.SWATCH_STYLE, "background-color": item["color"]}),
                Span(item["label"]), style=c.LEGEND_ROW_STYLE)
            for item in layer["legend"]])

    def set_narrow(self, narrow):
        self.element.style.update(c.SIDEBAR_NARROW if narrow else c.SIDEBAR_WIDE)
