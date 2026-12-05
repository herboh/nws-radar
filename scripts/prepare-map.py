"""Clip Natural Earth 1:10m vectors to the widget region. Requires ogr2ogr."""
import json
import subprocess
import sys
from pathlib import Path

source = Path(sys.argv[1])  # Cartopy's shapefiles/natural_earth directory
assets = Path(__file__).resolve().parents[1] / "radar_assets"
layers = {
    "shore": "physical/ne_10m_coastline",
    "lakes": "physical/ne_10m_lakes",
    "states": "cultural/ne_10m_admin_1_states_provinces_lines",
    "roads": "cultural/ne_10m_roads",
}
geometry = {}
for layer, path in layers.items():
    args = ["ogr2ogr", "-f", "GeoJSON", "-clipsrc", "-80.5", "33.7", "-75.5", "37.3",
            "-simplify", "0.003", "-lco", "COORDINATE_PRECISION=3", "-select", ""]
    if layer == "roads":
        args.extend(["-where", "scalerank <= 5"])
    data = subprocess.check_output([*args, "/vsistdout/", source / (path + ".shp")])
    lines = []
    for feature in json.loads(data)["features"]:
        shape = feature["geometry"]
        if shape is None:
            continue
        parts = shape["coordinates"]
        if shape["type"] == "LineString":
            lines.append(parts)
        elif shape["type"] in {"MultiLineString", "Polygon"}:
            lines.extend(parts)
        elif shape["type"] == "MultiPolygon":
            lines.extend(ring for polygon in parts for ring in polygon)
        else:
            raise ValueError(shape["type"])
    geometry[layer] = lines
(assets / "geography.json").write_text(json.dumps(geometry, separators=(",", ":")) + "\n")
