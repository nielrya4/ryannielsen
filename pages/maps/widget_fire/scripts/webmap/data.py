"""The exercise data, as converted by tools/convert_data.py into assets/."""
import json


def read_asset(name):
    """Text of an asset; Antioch copies assets/ into Pyodide's filesystem at /assets."""
    with open(f"/assets/{name}") as f:
        return f.read()


BASINS_TEXT = read_asset("basins.geojson")
SEVERITY_TEXT = read_asset("severity.geojson")
PERIMETERS_TEXT = read_asset("perimeters.geojson")
STREAMS_TEXT = read_asset("streams.geojson")
ROADS_TEXT = read_asset("roads.geojson")
BAER_TEXT = read_asset("baer.geojson")
CONFIG = json.loads(read_asset("layers.json"))

BASINS = json.loads(BASINS_TEXT)
PROPS = {f["properties"]["id"]: f["properties"] for f in BASINS["features"]}
LAYERS = {layer["id"]: layer for layer in CONFIG["layers"]}
LABELS = CONFIG["labels"]
SEVERITY = CONFIG["severity"]
STORM = CONFIG["storm"]

ACRES_PER_KM2 = 247.105


def color(basin_id, layer):
    """Fill color of a basin under a coloring (a layers.json id)."""
    info = LAYERS[layer]
    return info["colors"][str(PROPS[basin_id][info["field"]])]


def bounds():
    """[[south, west], [north, east]] of the basins."""
    points = []
    for feature in BASINS["features"]:
        geometry = feature["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" \
            else geometry["coordinates"]
        points += [pt for polygon in polygons for ring in polygon for pt in ring]
    lons, lats = [p[0] for p in points], [p[1] for p in points]
    return [[min(lats), min(lons)], [max(lats), max(lons)]]
