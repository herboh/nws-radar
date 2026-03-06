"""Basemap generation for MRMS overlays."""

import logging
from pathlib import Path

import numpy as np
from PIL import Image

from config import GRUVBOX, ZOOM_LEVELS

log = logging.getLogger(__name__)

_DATA_ROOT = Path(__file__).resolve().parent / "basemap" / "data"
_COASTLINE_SHP = _DATA_ROOT / "ne_10m_coastline" / "ne_10m_coastline.shp"
_LAKES_SHP = _DATA_ROOT / "ne_10m_lakes" / "ne_10m_lakes.shp"
_ROADS_SHP = _DATA_ROOT / "ne_10m_roads" / "ne_10m_roads.shp"
_STATES_SHP = _DATA_ROOT / "cb_2022_us_state_500k" / "cb_2022_us_state_500k.shp"
_MAJOR_ROAD_TYPES = {
    "Major Highway",
    "Secondary Highway",
    "Beltway",
    "Bypass",
    "Expressway",
    "Major Road",
}
_ROAD_STYLE_BY_ZOOM = {
    "eastern_us": {
        "types": _MAJOR_ROAD_TYPES,
        "max_scalerank": 3,
        "allow_scalerank_only": False,
        "linewidth": 0.4,
    },
    "southeast": {
        "types": _MAJOR_ROAD_TYPES,
        "max_scalerank": 4,
        "allow_scalerank_only": False,
        "linewidth": 0.42,
    },
    "central_nc": {
        "types": _MAJOR_ROAD_TYPES | {"Road", "Minor Road"},
        "max_scalerank": 5,
        "allow_scalerank_only": True,
        "linewidth": 0.4,
    },
    "triangle": {
        "types": _MAJOR_ROAD_TYPES | {"Road", "Minor Road", "Secondary Road"},
        "max_scalerank": 7,
        "allow_scalerank_only": True,
        "linewidth": 0.36,
    },
}
_CITY_STYLE_BY_ZOOM = {
    "eastern_us": {
        "max_labels": 24,
        "min_sep_deg": 1.05,
        "fontsize": 7,
        "marker_size": 2.0,
        "dx": 0.08,
        "dy": 0.04,
    },
    "southeast": {
        "max_labels": 15,
        "min_sep_deg": 0.55,
        "fontsize": 7,
        "marker_size": 2.0,
        "dx": 0.06,
        "dy": 0.03,
    },
    "central_nc": {
        "max_labels": 12,
        "min_sep_deg": 0.28,
        "fontsize": 7,
        "marker_size": 2.1,
        "dx": 0.04,
        "dy": 0.02,
    },
    "triangle": {
        "max_labels": 14,
        "min_sep_deg": 0.09,
        "fontsize": 6,
        "marker_size": 2.1,
        "dx": 0.02,
        "dy": 0.01,
    },
}
_CITY_LABELS = [
    ("New York", -74.0060, 40.7128, 100),
    ("Philadelphia", -75.1652, 39.9526, 96),
    ("Washington", -77.0369, 38.9072, 94),
    ("Baltimore", -76.6122, 39.2904, 92),
    ("Boston", -71.0589, 42.3601, 90),
    ("Detroit", -83.0458, 42.3314, 89),
    ("Atlanta", -84.3880, 33.7490, 88),
    ("Miami", -80.1918, 25.7617, 88),
    ("Orlando", -81.3792, 28.5383, 86),
    ("Tampa", -82.4572, 27.9506, 86),
    ("Jacksonville", -81.6557, 30.3322, 85),
    ("Pittsburgh", -79.9959, 40.4406, 84),
    ("Cleveland", -81.6944, 41.4993, 83),
    ("Columbus", -82.9988, 39.9612, 82),
    ("Cincinnati", -84.5120, 39.1031, 81),
    ("Indianapolis", -86.1581, 39.7684, 81),
    ("Louisville", -85.7585, 38.2527, 80),
    ("Nashville", -86.7816, 36.1627, 80),
    ("Memphis", -90.0490, 35.1495, 79),
    ("New Orleans", -90.0715, 29.9511, 79),
    ("Richmond", -77.4360, 37.5407, 78),
    ("Norfolk", -76.2859, 36.8508, 77),
    ("Buffalo", -78.8784, 42.8864, 76),
    ("Knoxville", -83.9207, 35.9606, 75),
    ("Charleston", -79.9311, 32.7765, 74),
    ("Savannah", -81.0998, 32.0809, 73),
    ("Columbia", -81.0348, 34.0007, 73),
    ("Birmingham", -86.8104, 33.5186, 72),
    ("Huntsville", -86.5861, 34.7304, 72),
    ("Montgomery", -86.3000, 32.3668, 71),
    ("Mobile", -88.0399, 30.6954, 70),
    ("Tallahassee", -84.2807, 30.4383, 70),
    ("Charlotte", -80.8431, 35.2271, 69),
    ("Raleigh", -78.6382, 35.7796, 69),
    ("Durham", -78.8986, 35.9940, 68),
    ("Greensboro", -79.7910, 36.0726, 68),
    ("Wilmington", -77.9447, 34.2257, 67),
    ("Asheville", -82.5515, 35.5951, 66),
    ("High Point", -79.9959, 35.9557, 65),
    ("Dunn", -78.6089, 35.3063, 64),
    ("Chapel Hill", -79.0558, 35.9132, 63),
    ("Cary", -78.7811, 35.7915, 67),
    ("Apex", -78.8503, 35.7327, 66),
    ("Mebane", -79.2672, 36.0957, 62),
    ("Wake Forest", -78.5097, 35.9799, 64),
    ("Clayton", -78.4564, 35.6507, 63),
    ("Fuquay-Varina", -78.8000, 35.5843, 63),
    ("Holly Springs", -78.8336, 35.6513, 62),
    ("Garner", -78.6142, 35.7113, 62),
    ("Burlington", -79.4378, 36.0957, 61),
    ("Sanford", -79.1803, 35.4799, 61),
]
_REQUIRED_CITY_NAMES_BY_ZOOM = {
    "eastern_us": {
        "Asheville",
        "Charlotte",
        "Raleigh",
        "Durham",
        "Wilmington",
        "Columbia",
        "Birmingham",
        "Huntsville",
    }
}


def _rgb01(rgb):
    return tuple(channel / 255.0 for channel in rgb)


def _resolve_shapefile(path, category=None, name=None):
    """Return existing shapefile path, optionally falling back to Natural Earth."""
    if path.exists():
        return path

    if category is None or name is None:
        log.warning("Missing shapefile with no fallback: %s", path)
        return None

    from cartopy.io import shapereader

    try:
        resolved = Path(shapereader.natural_earth("10m", category, name))
        if resolved.exists():
            return resolved
    except Exception:
        log.warning(
            "Unable to resolve Natural Earth dataset %s/%s",
            category,
            name,
            exc_info=True,
        )
    return None


def _load_geometries(path, clip_geom, attr_filter=None):
    """Load and clip geometries from a shapefile path."""
    if path is None:
        return []

    from cartopy.io import shapereader

    geometries = []
    for record in shapereader.Reader(str(path)).records():
        if attr_filter and not attr_filter(record.attributes):
            continue
        geometry = record.geometry
        if geometry is None or geometry.is_empty:
            continue
        if not geometry.intersects(clip_geom):
            continue
        geometries.append(geometry)
    return geometries


def _to_int(value):
    if value is None:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _road_filter(attrs, zoom_name):
    style = _ROAD_STYLE_BY_ZOOM.get(zoom_name, _ROAD_STYLE_BY_ZOOM["southeast"])
    road_type = attrs.get("type") or attrs.get("fclass")
    scalerank = _to_int(attrs.get("scalerank"))

    if road_type in style["types"]:
        if scalerank is None:
            return True
        return scalerank <= style["max_scalerank"]
    if style["allow_scalerank_only"] and scalerank is not None:
        return scalerank <= style["max_scalerank"]
    return False


def _cities_for_bbox(bbox, zoom_name):
    style = _CITY_STYLE_BY_ZOOM.get(zoom_name, _CITY_STYLE_BY_ZOOM["southeast"])
    min_sep = style["min_sep_deg"]
    required_names = _REQUIRED_CITY_NAMES_BY_ZOOM.get(zoom_name, set())

    cities = []
    for name, lon, lat, _priority in _CITY_LABELS:
        if name not in required_names:
            continue
        if (
            bbox["west"] <= lon <= bbox["east"]
            and bbox["south"] <= lat <= bbox["north"]
        ):
            cities.append((name, lon, lat))
        if len(cities) == style["max_labels"]:
            return cities

    for name, lon, lat, priority in sorted(
        _CITY_LABELS, key=lambda c: c[3], reverse=True
    ):
        if name in required_names:
            continue
        if (
            bbox["west"] <= lon <= bbox["east"]
            and bbox["south"] <= lat <= bbox["north"]
        ):
            if any((lon - x) ** 2 + (lat - y) ** 2 < min_sep**2 for _, x, y in cities):
                continue
            cities.append((name, lon, lat))
        if len(cities) == style["max_labels"]:
            break
    return cities


def generate_basemap(dirs, zoom_name):
    """Render and save the themed geographic basemap for a zoom level."""
    try:
        import cartopy.crs as ccrs
        from matplotlib import pyplot as plt
        from shapely.geometry import box
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "generate-basemap requires cartopy, matplotlib, and shapely."
        ) from exc

    zoom_cfg = ZOOM_LEVELS[zoom_name]
    bbox = zoom_cfg["bbox"]
    width = zoom_cfg["width"]
    height = zoom_cfg["height"]

    projection = ccrs.PlateCarree()
    dpi = 100
    fig = plt.figure(
        figsize=(width / dpi, height / dpi),
        dpi=dpi,
        facecolor=_rgb01(GRUVBOX["dark0"]),
    )
    ax = fig.add_axes([0, 0, 1, 1], projection=projection)
    ax.set_axis_off()
    ax.patch.set_facecolor(_rgb01(GRUVBOX["dark0"]))
    ax.set_extent(
        [bbox["west"], bbox["east"], bbox["south"], bbox["north"]],
        crs=projection,
    )

    clip_geom = box(bbox["west"], bbox["south"], bbox["east"], bbox["north"])

    lakes = _load_geometries(
        _resolve_shapefile(_LAKES_SHP, "physical", "lakes"),
        clip_geom,
    )
    coastline = _load_geometries(
        _resolve_shapefile(_COASTLINE_SHP, "physical", "coastline"),
        clip_geom,
    )
    states = _load_geometries(
        _resolve_shapefile(_STATES_SHP, "cultural", "admin_1_states_provinces_lines"),
        clip_geom,
    )
    roads = _load_geometries(
        _resolve_shapefile(_ROADS_SHP, "cultural", "roads"),
        clip_geom,
        attr_filter=lambda attrs: _road_filter(attrs, zoom_name),
    )
    road_style = _ROAD_STYLE_BY_ZOOM.get(zoom_name, _ROAD_STYLE_BY_ZOOM["southeast"])
    city_style = _CITY_STYLE_BY_ZOOM.get(zoom_name, _CITY_STYLE_BY_ZOOM["southeast"])
    cities = _cities_for_bbox(bbox, zoom_name)

    if lakes:
        ax.add_geometries(
            lakes,
            projection,
            facecolor=_rgb01(GRUVBOX["dark1"]),
            edgecolor=_rgb01(GRUVBOX["dark3"]),
            linewidth=0.25,
            zorder=1,
        )
    if coastline:
        ax.add_geometries(
            coastline,
            projection,
            facecolor="none",
            edgecolor=_rgb01(GRUVBOX["light2"]),
            linewidth=0.4,
            zorder=2,
        )
    if states:
        ax.add_geometries(
            states,
            projection,
            facecolor="none",
            edgecolor=_rgb01(GRUVBOX["light2"]),
            linewidth=1.0,
            zorder=3,
        )
    if roads:
        ax.add_geometries(
            roads,
            projection,
            facecolor="none",
            edgecolor=_rgb01(GRUVBOX["red"]),
            linewidth=road_style["linewidth"],
            zorder=4,
        )

    out_path = dirs[f"basemap_{zoom_name}"] / "dark_basemap.png"
    fig.savefig(out_path, dpi=dpi, facecolor=fig.get_facecolor(), pad_inches=0)
    plt.close(fig)

    log.info(
        "Saved basemap %s: %s (states=%d roads=%d city_targets=%d lakes=%d coast=%d)",
        zoom_name,
        out_path,
        len(states),
        len(roads),
        len(cities),
        len(lakes),
        len(coastline),
    )
    return out_path


def generate_city_overlay(dirs, zoom_name):
    """Render transparent city markers + labels for top-layer compositing."""
    try:
        import cartopy.crs as ccrs
        from matplotlib import patheffects
        from matplotlib import pyplot as plt
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "generate-basemap requires cartopy, matplotlib, and shapely."
        ) from exc

    zoom_cfg = ZOOM_LEVELS[zoom_name]
    bbox = zoom_cfg["bbox"]
    width = zoom_cfg["width"]
    height = zoom_cfg["height"]
    city_style = _CITY_STYLE_BY_ZOOM.get(zoom_name, _CITY_STYLE_BY_ZOOM["southeast"])
    cities = _cities_for_bbox(bbox, zoom_name)

    projection = ccrs.PlateCarree()
    dpi = 100
    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi)
    fig.patch.set_alpha(0)
    ax = fig.add_axes([0, 0, 1, 1], projection=projection)
    ax.set_axis_off()
    ax.patch.set_alpha(0)
    ax.set_extent(
        [bbox["west"], bbox["east"], bbox["south"], bbox["north"]],
        crs=projection,
    )

    for name, lon, lat in cities:
        ax.plot(
            lon,
            lat,
            marker="o",
            markersize=city_style["marker_size"],
            markeredgewidth=0,
            color=_rgb01(GRUVBOX["light2"]),
            transform=projection,
            zorder=1,
        )
        text = ax.text(
            lon + city_style["dx"],
            lat + city_style["dy"],
            name,
            color=_rgb01(GRUVBOX["light2"]),
            fontsize=city_style["fontsize"],
            transform=projection,
            zorder=2,
        )
        text.set_path_effects(
            [
                patheffects.Stroke(
                    linewidth=1.25,
                    foreground=_rgb01(GRUVBOX.get("dark0_hard", GRUVBOX["dark0"])),
                ),
                patheffects.Normal(),
            ]
        )

    out_path = dirs[f"basemap_{zoom_name}"] / "city_overlay.png"
    fig.savefig(out_path, dpi=dpi, transparent=True, pad_inches=0)
    plt.close(fig)
    log.info("Saved city overlay %s: %s (cities=%d)", zoom_name, out_path, len(cities))
    return out_path


def generate_skeleton(dirs, zoom_name):
    """Create transparent skeleton layer from dark basemap."""
    dark_path = dirs[f"basemap_{zoom_name}"] / "dark_basemap.png"
    skel_path = dirs[f"basemap_{zoom_name}"] / "skeleton.png"
    if not dark_path.exists():
        raise FileNotFoundError(f"Dark basemap not found: {dark_path}")

    with Image.open(dark_path).convert("RGBA") as image:
        arr = np.array(image)

    rgb = arr[:, :, :3]
    bg0 = np.array(GRUVBOX["dark0"], dtype=np.uint8)
    bg1 = np.array(GRUVBOX["dark1"], dtype=np.uint8)
    mask_bg = np.all(rgb == bg0, axis=2) | np.all(rgb == bg1, axis=2)
    arr[mask_bg, 3] = 0

    Image.fromarray(arr).save(skel_path)
    log.info("Saved skeleton %s: %s", zoom_name, skel_path)
    return skel_path


def generate_all_basemaps(dirs):
    """Generate basemap artifacts for all configured zoom levels."""
    results = []
    for zoom_name in dirs["zoom_levels"]:
        basemap_path = generate_basemap(dirs, zoom_name)
        skeleton_path = generate_skeleton(dirs, zoom_name)
        generate_city_overlay(dirs, zoom_name)
        results.append((zoom_name, basemap_path, skeleton_path))
    return results
