"""The Leaflet map: basemaps, the basins (recolored on demand) and the overlays that give them
context: fire severity, fire perimeters, streams, roads and the BAER field observations."""
import js
from antioch.event import when
from antioch.macros import Map
from pyodide.ffi import create_proxy, to_js

from . import config as c
from .data import (BAER_TEXT, BASINS_TEXT, PERIMETERS_TEXT, PROPS, ROADS_TEXT, SEVERITY_TEXT,
                   STREAMS_TEXT, bounds, color)
from .popup import Popup, title

# Keyless basemaps: Esri light gray first, imagery as an option.
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
BASEMAPS = {
    "Light gray": (ESRI.format("Canvas/World_Light_Gray_Base"),
                   "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap "
                   "contributors", 16),
    "Satellite": (ESRI.format("World_Imagery"), "Tiles &copy; Esri", 18),
}
# State lines and place names, drawn over everything but the points (transparent tiles).
REFERENCE = ESRI.format("Reference/World_Boundaries_and_Places_Alternate")
# Map panes (Leaflet z-index). The basins sit in the overlay pane (400); severity is drawn
# over them as a translucent veil that lets clicks through; lines and perimeters above that;
# the reference labels above those, and the BAER dots above the labels. Popups stay on top.
PANES = {"severity": 410, "streams": 415, "roads": 416, "perimeters": 418,
         "reference": 420, "points": 450}
IMAGE = "https://giscenter.isu.edu/images/workshopimage.png"
MIN_ZOOM_SLACK = 1  # zoom levels the viewer may go out past the fitted view
PAN_MARGIN = 1.0    # panning stops this far past the study area (fraction of its size)
MAP_STYLE = {"display": "block", "border": "none", "border_radius": "0"}


def js_obj(d):
    return to_js(d, dict_converter=js.Object.fromEntries)


class HazardMap:
    """
    Attributes:
        element - the map's root element
        layer   - id of the coloring the basins are drawn in
    """

    def __init__(self, layer):
        self.layer = layer
        self._features = {}  # basin id -> Leaflet layer
        self._contents = {}  # basin id -> the popup's content function (a JS proxy)
        self._proxies = []   # JS callbacks, kept alive
        self._map = Map(center=[43.45, -115.5], zoom=9, width="100%", height="100%",
                        container_style=MAP_STYLE)
        self.element = self._map.element

        @when(self._map.events.ready)
        def on_ready(sender, *args):
            leaflet = self._map._get_state("map_instance")
            for name, z in PANES.items():
                pane = leaflet.createPane(name)
                pane.style.zIndex = str(z)
                pane.style.pointerEvents = "none"  # clicks reach the basins below
            self._add_basins(leaflet)
            self._add_severity(leaflet)
            self._add_lines(leaflet)
            self._add_perimeters(leaflet)
            self._add_baer(leaflet)
            self._add_basemaps(leaflet)
            self._map.fit_bounds(bounds())
            # No zooming out past the whole study area, and no panning away from it.
            (south, west), (north, east) = bounds()
            area = js.L.latLngBounds(js_obj([south, west]), js_obj([north, east]))
            leaflet.setMinZoom(leaflet.getBoundsZoom(area) - MIN_ZOOM_SLACK)
            leaflet.setMaxBounds(area.pad(PAN_MARGIN))
            leaflet.options.maxBoundsViscosity = 1.0  # a hard edge, not a rubber band
            self._thresholds(leaflet)

    # -- recoloring and popups ------------------------------------------------------------

    def color_by(self, layer):
        """Redraw the basins in coloring `layer`, and any open popup with its stats."""
        self.layer = layer
        for bid, feature in self._features.items():
            feature.setStyle(self._style(bid))
            if feature.isPopupOpen():
                # The content function again, not a built element: Leaflet keeps whatever it
                # is given, and a fixed element would stop later openings rebuilding the stats.
                feature.setPopupContent(self._contents[bid])

    def _popup(self, bid):
        """The DOM content of basin bid's popup under the current coloring."""
        return Popup(PROPS[bid], self.layer).element.dom_element

    def _bind_popup(self, layer, bid):
        """Give a Leaflet layer the popup for a basin. It is built when opened, so it shows the
        stats of the coloring at that moment."""
        self._contents[bid] = self._proxy(lambda _: self._popup(bid))
        layer.bindPopup(self._contents[bid],
                        js_obj({"maxWidth": 320, "autoPanPaddingTopLeft": [60, 20]}))

    def _proxy(self, fn):
        proxy = create_proxy(fn)
        self._proxies.append(proxy)
        return proxy

    def _style(self, bid, weight=0.8):
        return js_obj({"color": c.OUTLINE, "weight": weight, "opacity": 1,
                       "fillColor": color(bid, self.layer), "fillOpacity": c.FILL_OPACITY})

    def _tip(self, bid):
        return f"{title(PROPS[bid], self.layer)} · basin {bid}"

    # -- layers ---------------------------------------------------------------------------

    def _geojson(self, text, **options):
        return js.L.geoJSON(js.JSON.parse(text), js_obj(options))

    def _add_basins(self, leaflet):
        def each(feature, layer):
            bid = feature.properties.id
            self._features[bid] = layer
            layer.setStyle(self._style(bid))
            self._bind_popup(layer, bid)
            layer.bindTooltip(self._proxy(lambda _: self._tip(bid)), js_obj({"sticky": True}))
            layer.on("mouseover", self._proxy(lambda e: layer.setStyle(self._style(bid, 2.5))))
            layer.on("mouseout", self._proxy(lambda e: layer.setStyle(self._style(bid))))

        basins = self._geojson(BASINS_TEXT, onEachFeature=self._proxy(each))
        basins.addTo(leaflet)  # always on: this is the map

    def _add_severity(self, leaflet):
        """BARC fire severity, converted from the 30 m raster; off until the viewer asks."""
        def style(feature):
            return js_obj({"stroke": False, "fillColor": feature.properties.color,
                           "fillOpacity": c.SEVERITY_OPACITY})

        layer = self._geojson(SEVERITY_TEXT, style=self._proxy(style), pane="severity",
                              interactive=False)
        self._map._add_to_layer_control(layer, "Fire severity (BARC)")

    def _add_lines(self, leaflet):
        """Streams and roads: context only, no clicks, and only drawn once zoomed in."""
        streams = self._geojson(STREAMS_TEXT, pane="streams", interactive=False,
                                style=js_obj({"color": c.STREAM, "weight": 1, "opacity": 0.8}))
        roads = self._geojson(ROADS_TEXT, pane="roads", interactive=False,
                              style=js_obj({"color": c.ROAD, "weight": 1.2, "opacity": 0.9}))
        streams.addTo(leaflet)
        self._map._add_to_layer_control(streams, "Streams (zoom in)")
        self._map._add_to_layer_control(roads, "Roads (zoom in)")

    def _add_perimeters(self, leaflet):
        def each(feature, layer):
            p = feature.properties
            layer.bindPopup(
                f"<div style='width:240px;font:12.5px/1.4 {c.FONT}'>"
                f"<b style='font-size:15px'>{p.name}</b><br>"
                f"{p.date} · {p.agency}<br>"
                f"<b>{int(p.acres):,} acres</b> inside the perimeter."
                f"<img src='{IMAGE}' alt='' style='width:100%;margin-top:8px;border-radius:4px'>"
                f"</div>")

        layer = self._geojson(
            PERIMETERS_TEXT, pane="perimeters", onEachFeature=self._proxy(each),
            style=js_obj({"color": c.PERIMETER, "weight": 2, "dashArray": "6 4",
                          "fill": False, "opacity": 0.85}))
        layer.addTo(leaflet)
        self._map._add_to_layer_control(layer, "Fire perimeters")

    def _add_baer(self, leaflet):
        """The four BAER field observations, built from the text file in the exercise."""
        def marker(feature, latlng):
            burned = feature.properties.burned
            return js.L.circleMarker(latlng, js_obj({
                "radius": 7, "weight": 2, "color": c.OUTLINE, "fillOpacity": 1,
                "fillColor": "#b30000" if burned else "#4c9846", "pane": "points"}))

        def each(feature, layer):
            layer.bindPopup(f"<b>BAER field observation</b><br>{feature.properties.note}")

        layer = self._geojson(BAER_TEXT, pointToLayer=self._proxy(marker),
                              onEachFeature=self._proxy(each))
        layer.addTo(leaflet)
        self._map._add_to_layer_control(layer, "BAER field observations")

    def _thresholds(self, leaflet):
        """Scale thresholds: hide the streams and roads panes when zoomed too far out."""
        def update(*args):
            visible = "" if leaflet.getZoom() >= c.LINE_MIN_ZOOM else "none"
            for name in ("streams", "roads"):
                leaflet.getPane(name).style.display = visible

        leaflet.on("zoomend", self._proxy(update))
        update()

    def _add_basemaps(self, leaflet):
        """Swap the macro's default tiles for BASEMAPS, all offered in the layer control, and
        add the REFERENCE overlay (on by default)."""
        leaflet.eachLayer(self._proxy(lambda layer: leaflet.removeLayer(layer)
                                      if hasattr(layer, "getTileUrl") else None))
        control = self._map._get_state("layer_control")
        for i, (name, (url, attribution, max_zoom)) in enumerate(BASEMAPS.items()):
            tiles = js.L.tileLayer(url, js_obj({"attribution": attribution, "maxZoom": max_zoom}))
            if i == 0:
                tiles.addTo(leaflet)
            control.addBaseLayer(tiles, name)
        reference = js.L.tileLayer(REFERENCE, js_obj({"pane": "reference", "maxZoom": 16}))
        reference.addTo(leaflet)
        control.addOverlay(reference, "State lines & places")
