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
_ROAD_MAX_SCALERANK = 4
_CITY_LABELS = [
    ("Washington", -77.0369, 38.9072),
    ("Charlotte", -80.8431, 35.2271),
    ("Raleigh", -78.6382, 35.7796),
    ("Richmond", -77.4360, 37.5407),
    ("Norfolk", -76.2859, 36.8508),
    ("Atlanta", -84.3880, 33.7490),
]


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


def _road_filter(attrs):
    road_type = attrs.get("type") or attrs.get("fclass")
    if road_type not in _MAJOR_ROAD_TYPES:
        return False

    scalerank = attrs.get("scalerank")
    if scalerank is None:
        return True
    try:
        return int(scalerank) <= _ROAD_MAX_SCALERANK
    except (TypeError, ValueError):
        return True


def _cities_for_bbox(bbox, limit=3):
    cities = []
    for name, lon, lat in _CITY_LABELS:
        if (
            bbox["west"] <= lon <= bbox["east"]
            and bbox["south"] <= lat <= bbox["north"]
        ):
            cities.append((name, lon, lat))
        if len(cities) == limit:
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
        attr_filter=_road_filter,
    )
    cities = _cities_for_bbox(bbox)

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
            linewidth=0.45,
            zorder=4,
        )
    for name, lon, lat in cities:
        ax.plot(
            lon,
            lat,
            marker="o",
            markersize=2.2,
            markeredgewidth=0,
            color=_rgb01(GRUVBOX["light2"]),
            transform=projection,
            zorder=5,
        )
        ax.text(
            lon + 0.06,
            lat + 0.03,
            name,
            color=_rgb01(GRUVBOX["light2"]),
            fontsize=7,
            transform=projection,
            zorder=6,
        )

    out_path = dirs[f"basemap_{zoom_name}"] / "dark_basemap.png"
    fig.savefig(out_path, dpi=dpi, facecolor=fig.get_facecolor(), pad_inches=0)
    plt.close(fig)

    log.info(
        "Saved basemap %s: %s (states=%d roads=%d cities=%d lakes=%d coast=%d)",
        zoom_name,
        out_path,
        len(states),
        len(roads),
        len(cities),
        len(lakes),
        len(coastline),
    )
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
    """Generate basemap and skeleton for all configured zoom levels."""
    results = []
    for zoom_name in dirs["zoom_levels"]:
        basemap_path = generate_basemap(dirs, zoom_name)
        skeleton_path = generate_skeleton(dirs, zoom_name)
        results.append((zoom_name, basemap_path, skeleton_path))
    return results
