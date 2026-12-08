"""
Post-wildfire concern areas: debris-flow hazard for the Widget fire.

The drainage basins in and below the burn, colored by one of three USGS debris-flow results,
with fire severity, perimeters, streams, roads and BAER field observations as overlays.
Clicking a basin opens its numbers. The data come from the exercise geodatabase through
tools/convert_data.py; the pieces live in the `webmap` package and this module only assembles
them. Built on the layout of the Snake River microplastics web map.
"""
import js
from pyodide.ffi import create_proxy

from antioch import DOM
from antioch.elements import Div
from webmap import HazardMap, Sidebar
from webmap import config as c

INITIAL = "hazard"


def main():
    DOM.clear()
    DOM.title = "Post-Wildfire Concern Areas"
    DOM.body.style.update(c.BODY_STYLE)

    sidebar = Sidebar(INITIAL)
    world = HazardMap(INITIAL)
    sidebar.on_select = world.color_by
    app = Div(sidebar.element, Div(world.element, style=c.MAP_PANE_STYLE), style=c.APP_STYLE)
    DOM.add(app)

    # Inline styles have no media queries, so the layout follows the window width here.
    narrow = js.window.matchMedia(c.NARROW)

    def layout(*args):
        app.style.update(c.APP_NARROW if narrow.matches else c.APP_WIDE)
        sidebar.set_narrow(narrow.matches)

    layout()
    narrow.addEventListener("change", create_proxy(layout))


main()
