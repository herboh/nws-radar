"""MRMS processing pipeline: GRIB crop -> colorize -> composite."""

import io
import logging
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from config import CLR_FILE, MRMS_NODATA, ZOOM_LEVELS, bbox_to_360
from fetch import frame_name
from util import atomic_write

log = logging.getLogger(__name__)

_PIPELINE_TIMEOUT = 120
_MRMS_STEM_RE = re.compile(r"^MRMS_(\d{4}-\d{2}-\d{2}-\d{6})$")
_MRMS_SOURCE_RE = re.compile(
    r"^MRMS_MergedBaseReflectivity_00\.50_(\d{8}-\d{6})$"
)


def _timestamp_from_grib(grib_path):
    """Extract UTC datetime from known MRMS grib filename patterns."""
    stem = grib_path.stem
    match = _MRMS_STEM_RE.match(stem)
    if match:
        return datetime.strptime(match.group(1), "%Y-%m-%d-%H%M%S").replace(
            tzinfo=timezone.utc
        )

    match = _MRMS_SOURCE_RE.match(stem)
    if match:
        return datetime.strptime(match.group(1), "%Y%m%d-%H%M%S").replace(
            tzinfo=timezone.utc
        )

    return datetime.fromtimestamp(grib_path.stat().st_mtime, tz=timezone.utc)


def _run_cmd(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=_PIPELINE_TIMEOUT)
    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"Command failed ({' '.join(cmd)}): {stderr}")


def _resolve_clr_path():
    configured = Path(CLR_FILE)
    if configured.is_absolute() and configured.exists():
        return configured

    local = Path(__file__).resolve().parent / CLR_FILE
    if local.exists():
        return local

    cwd = Path.cwd() / CLR_FILE
    if cwd.exists():
        return cwd

    raise FileNotFoundError(f"Color relief file not found: {CLR_FILE}")


def _crop_grib(grib_path, out_tif, bbox_360):
    """Crop MRMS grib in native 0-360 lon space and set nodata."""
    cmd = [
        "gdal_translate",
        "-q",
        "-projwin",
        str(bbox_360["west"]),
        str(bbox_360["north"]),
        str(bbox_360["east"]),
        str(bbox_360["south"]),
        "-a_nodata",
        str(MRMS_NODATA),
        str(grib_path),
        str(out_tif),
    ]
    _run_cmd(cmd)


def _colorize(tif_path, out_png, clr_file):
    """Apply GDAL color-relief and preserve alpha."""
    cmd = [
        "gdaldem",
        "color-relief",
        "-q",
        "-alpha",
        "-nearest_color_entry",
        "-of",
        "PNG",
        str(tif_path),
        str(clr_file),
        str(out_png),
    ]
    _run_cmd(cmd)


def _resize_weather(png_path, width, height):
    """Resize weather image to target dimensions."""
    with Image.open(png_path).convert("RGBA") as weather:
        return weather.resize((width, height), Image.NEAREST)


# -- Stage 1: Extract weather-only transparent PNGs per zoom --

def extract_weather(grib_path, dt, dirs, zoom_name):
    """Extract weather-only transparent PNG for one grib at one zoom level."""
    zoom_cfg = ZOOM_LEVELS[zoom_name]
    fname = frame_name(dt)
    weather_path = dirs[f"weather_{zoom_name}"] / fname

    if weather_path.exists():
        return None

    clr_file = _resolve_clr_path()
    b360 = bbox_to_360(zoom_cfg["bbox"])
    tif_path = dirs["tmp"] / f"{grib_path.stem}.{zoom_name}.crop.tif"
    png_path = dirs["tmp"] / f"{grib_path.stem}.{zoom_name}.weather.png"

    try:
        _crop_grib(grib_path, tif_path, b360)
        _colorize(tif_path, png_path, clr_file)
        weather = _resize_weather(png_path, zoom_cfg["width"], zoom_cfg["height"])

        buf = io.BytesIO()
        weather.save(buf, format="PNG")
        atomic_write(buf.getvalue(), weather_path)
        return weather_path
    finally:
        for tmp in (tif_path, png_path):
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass


def extract_all_weather(dirs):
    """Extract weather-only PNGs for all gribs across all zoom levels."""
    extracted = []
    for grib_path in sorted(dirs["grib"].glob("*.grib2")):
        dt = _timestamp_from_grib(grib_path)
        for zoom_name in dirs["zoom_levels"]:
            try:
                result = extract_weather(grib_path, dt, dirs, zoom_name)
                if result:
                    extracted.append(result)
                    log.info("Weather %s: %s", zoom_name, result.name)
            except Exception:
                log.warning(
                    "Failed weather extract %s/%s", zoom_name, grib_path.name,
                    exc_info=True,
                )
    return extracted


# -- Stage 2: Composite full frames (basemap + weather + skeleton) --

def compose_frame(weather_path, dirs, zoom_name):
    """Composite basemap + weather + skeleton into a full review frame."""
    frame_path = dirs[f"frames_{zoom_name}"] / weather_path.name

    if frame_path.exists():
        weather_mtime = weather_path.stat().st_mtime
        frame_mtime = frame_path.stat().st_mtime
        if frame_mtime >= weather_mtime:
            return None

    basemap_path = dirs[f"basemap_{zoom_name}"] / "dark_basemap.png"
    skeleton_path = dirs[f"basemap_{zoom_name}"] / "skeleton.png"
    if not basemap_path.exists() or not skeleton_path.exists():
        raise FileNotFoundError(
            f"Basemap/skeleton not found for {zoom_name}. Run 'generate-basemap' first."
        )

    with Image.open(basemap_path).convert("RGBA") as bm:
        basemap = bm.copy()
    with Image.open(skeleton_path).convert("RGBA") as sk:
        skeleton = sk.copy()
    with Image.open(weather_path).convert("RGBA") as wt:
        weather = wt.copy()

    canvas = basemap.copy()
    canvas.paste(weather, mask=weather.split()[3])
    canvas.paste(skeleton, mask=skeleton.split()[3])

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    atomic_write(buf.getvalue(), frame_path)
    return frame_path


def compose_all_frames(dirs):
    """Composite all weather PNGs into full frames for all zoom levels."""
    composed = []
    for zoom_name in dirs["zoom_levels"]:
        basemap_path = dirs[f"basemap_{zoom_name}"] / "dark_basemap.png"
        if not basemap_path.exists():
            log.warning("Skipping compose for %s (no basemap)", zoom_name)
            continue

        for weather_path in sorted(dirs[f"weather_{zoom_name}"].glob("MRMS_*.png")):
            try:
                result = compose_frame(weather_path, dirs, zoom_name)
                if result:
                    composed.append(result)
                    log.info("Composed %s: %s", zoom_name, result.name)
            except Exception:
                log.warning(
                    "Failed compose %s/%s", zoom_name, weather_path.name,
                    exc_info=True,
                )
    return composed


# -- Test helper (single grib, weather-only) --

def render_weather_overlay(grib_path, dirs, zoom_name=None):
    """Render weather-only PNG for bbox/projwin calibration."""
    from config import DEFAULT_ZOOM
    if zoom_name is None:
        zoom_name = DEFAULT_ZOOM

    grib_path = Path(grib_path)
    zoom_cfg = ZOOM_LEVELS[zoom_name]
    clr_file = _resolve_clr_path()
    b360 = bbox_to_360(zoom_cfg["bbox"])
    tif_path = dirs["tmp"] / "projwin_test.tif"
    png_path = dirs["tmp"] / "projwin_test.png"
    out_path = dirs["work"] / f"projwin_test_{zoom_name}.png"

    try:
        _crop_grib(grib_path, tif_path, b360)
        _colorize(tif_path, png_path, clr_file)
        weather = _resize_weather(png_path, zoom_cfg["width"], zoom_cfg["height"])
        buf = io.BytesIO()
        weather.save(buf, format="PNG")
        atomic_write(buf.getvalue(), out_path)
        return out_path
    finally:
        for tmp in (tif_path, png_path):
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass
