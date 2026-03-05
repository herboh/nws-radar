"""MRMS processing pipeline: GRIB crop -> colorize -> composite."""

import io
import logging
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

from config import (
    CLR_FILE,
    ENABLE_DENOISE,
    MRMS_NODATA,
    SPATIAL_FILTER_WINDOW,
    SPATIAL_MIN_NEIGHBORS,
    TEMPORAL_FILTER_WINDOW,
    TEMPORAL_SOFT_NEIGHBORS,
    ZOOM_LEVELS,
)
from fetch import frame_name
from util import atomic_write

log = logging.getLogger(__name__)

_PIPELINE_TIMEOUT = 120
_MRMS_STEM_RE = re.compile(r"^MRMS_(\d{4}-\d{2}-\d{2}-\d{6})$")
_MRMS_SOURCE_RE = re.compile(
    r"^MRMS_MergedBaseReflectivity(?:QC)?_00\.50_(\d{8}-\d{6})$"
)


def _box_sum(mask, window_size):
    """Fast neighborhood sums for a binary mask using integral image."""
    if window_size <= 1:
        return mask.astype(np.int32)

    radius = window_size // 2
    padded = np.pad(mask.astype(np.int32), radius, mode="constant", constant_values=0)
    integral = (
        np.pad(padded, ((1, 0), (1, 0)), mode="constant", constant_values=0)
        .cumsum(0)
        .cumsum(1)
    )
    return (
        integral[window_size:, window_size:]
        - integral[:-window_size, window_size:]
        - integral[window_size:, :-window_size]
        + integral[:-window_size, :-window_size]
    )


def _latest_prior_weather(weather_dir, current_name):
    candidates = [
        path for path in weather_dir.glob("MRMS_*.png") if path.name < current_name
    ]
    return max(candidates, default=None)


def _load_alpha_mask(path):
    with Image.open(path).convert("RGBA") as image:
        alpha = np.array(image, dtype=np.uint8)[:, :, 3]
    return alpha > 0


def _denoise_weather(weather_img, weather_dir, current_name):
    """Apply spatial/temporal coherence filtering to reduce radar speckle."""
    if not ENABLE_DENOISE:
        return weather_img

    rgba = np.array(weather_img, dtype=np.uint8)
    alpha = rgba[:, :, 3]
    mask = alpha > 0
    if not np.any(mask):
        return weather_img

    spatial_window = (
        SPATIAL_FILTER_WINDOW
        if SPATIAL_FILTER_WINDOW % 2 == 1
        else SPATIAL_FILTER_WINDOW + 1
    )
    temporal_window = (
        TEMPORAL_FILTER_WINDOW
        if TEMPORAL_FILTER_WINDOW % 2 == 1
        else TEMPORAL_FILTER_WINDOW + 1
    )

    spatial_support = _box_sum(mask, spatial_window)
    keep = mask & (spatial_support >= SPATIAL_MIN_NEIGHBORS)

    prior = _latest_prior_weather(weather_dir, current_name)
    if prior is not None:
        prev_mask = _load_alpha_mask(prior)
        temporal_support = _box_sum(prev_mask, temporal_window)
        persisted = temporal_support > 0
        coherent_now = spatial_support >= TEMPORAL_SOFT_NEIGHBORS
        keep = keep & (coherent_now | persisted)

    rgba[~keep, 3] = 0
    return Image.fromarray(rgba, mode="RGBA")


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
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=_PIPELINE_TIMEOUT
    )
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


def _crop_grib(grib_path, out_tif, bbox):
    """Crop MRMS grib to bbox and set nodata."""
    cmd = [
        "gdal_translate",
        "-q",
        "-projwin",
        str(bbox["west"]),
        str(bbox["north"]),
        str(bbox["east"]),
        str(bbox["south"]),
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
        return weather.resize((width, height), Image.Resampling.NEAREST)


# -- Stage 1: Extract weather-only transparent PNGs per zoom --


def extract_weather(grib_path, dt, dirs, zoom_name):
    """Extract weather-only transparent PNG for one grib at one zoom level."""
    zoom_cfg = ZOOM_LEVELS[zoom_name]
    fname = frame_name(dt)
    weather_path = dirs[f"weather_{zoom_name}"] / fname

    if weather_path.exists():
        return None

    clr_file = _resolve_clr_path()
    bbox = zoom_cfg["bbox"]
    tif_path = dirs["tmp"] / f"{grib_path.stem}.{zoom_name}.crop.tif"
    png_path = dirs["tmp"] / f"{grib_path.stem}.{zoom_name}.weather.png"

    try:
        _crop_grib(grib_path, tif_path, bbox)
        _colorize(tif_path, png_path, clr_file)
        weather = _resize_weather(png_path, zoom_cfg["width"], zoom_cfg["height"])
        weather = _denoise_weather(weather, dirs[f"weather_{zoom_name}"], fname)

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


def extract_all_weather(dirs, grib_paths=None):
    """Extract weather-only PNGs for specified gribs across all zoom levels."""
    if grib_paths is None:
        grib_paths = sorted(dirs["grib"].glob("*.grib2"))
    else:
        grib_paths = sorted(Path(path) for path in grib_paths)

    extracted = []
    for grib_path in grib_paths:
        if not grib_path.exists():
            continue
        dt = _timestamp_from_grib(grib_path)
        for zoom_name in dirs["zoom_levels"]:
            try:
                result = extract_weather(grib_path, dt, dirs, zoom_name)
                if result:
                    extracted.append(result)
                    log.info("Weather %s: %s", zoom_name, result.name)
            except Exception:
                log.warning(
                    "Failed weather extract %s/%s",
                    zoom_name,
                    grib_path.name,
                    exc_info=True,
                )
    return extracted


# -- Stage 2: Composite full frames (basemap + weather + skeleton) --


def compose_frame(weather_path, dirs, zoom_name):
    """Composite basemap + weather + overlays into a full review frame."""
    frame_path = dirs[f"frames_{zoom_name}"] / weather_path.name

    if frame_path.exists():
        weather_mtime = weather_path.stat().st_mtime
        frame_mtime = frame_path.stat().st_mtime
        if frame_mtime >= weather_mtime:
            return None

    basemap_path = dirs[f"basemap_{zoom_name}"] / "dark_basemap.png"
    skeleton_path = dirs[f"basemap_{zoom_name}"] / "skeleton.png"
    city_overlay_path = dirs[f"basemap_{zoom_name}"] / "city_overlay.png"
    if not basemap_path.exists() or not skeleton_path.exists():
        raise FileNotFoundError(
            f"Basemap/skeleton not found for {zoom_name}. Run 'generate-basemap' first."
        )

    with Image.open(basemap_path).convert("RGBA") as bm:
        basemap = bm.copy()
    with Image.open(skeleton_path).convert("RGBA") as sk:
        skeleton = sk.copy()
    city_overlay = None
    if city_overlay_path.exists():
        with Image.open(city_overlay_path).convert("RGBA") as co:
            city_overlay = co.copy()
    with Image.open(weather_path).convert("RGBA") as wt:
        weather = wt.copy()

    canvas = basemap.copy()
    canvas.paste(weather, mask=weather.split()[3])
    canvas.paste(skeleton, mask=skeleton.split()[3])
    if city_overlay is not None:
        canvas.paste(city_overlay, mask=city_overlay.split()[3])

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    atomic_write(buf.getvalue(), frame_path)
    return frame_path


def compose_all_frames(dirs, weather_paths=None):
    """Composite weather PNGs into full frames for all zoom levels."""
    weather_by_zoom = {zoom_name: [] for zoom_name in dirs["zoom_levels"]}
    if weather_paths is not None:
        for weather_path in weather_paths:
            weather_path = Path(weather_path)
            for zoom_name in dirs["zoom_levels"]:
                if weather_path.parent == dirs[f"weather_{zoom_name}"]:
                    weather_by_zoom[zoom_name].append(weather_path)
                    break

    composed = []
    for zoom_name in dirs["zoom_levels"]:
        basemap_path = dirs[f"basemap_{zoom_name}"] / "dark_basemap.png"
        if not basemap_path.exists():
            log.warning("Skipping compose for %s (no basemap)", zoom_name)
            continue

        if weather_paths is None:
            candidates = sorted(dirs[f"weather_{zoom_name}"].glob("MRMS_*.png"))
        else:
            candidates = sorted(weather_by_zoom[zoom_name])

        for weather_path in candidates:
            frame_path = dirs[f"frames_{zoom_name}"] / weather_path.name
            if (
                frame_path.exists()
                and frame_path.stat().st_mtime >= weather_path.stat().st_mtime
            ):
                continue
            try:
                result = compose_frame(weather_path, dirs, zoom_name)
                if result:
                    composed.append(result)
                    log.info("Composed %s: %s", zoom_name, result.name)
            except Exception:
                log.warning(
                    "Failed compose %s/%s",
                    zoom_name,
                    weather_path.name,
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
    bbox = zoom_cfg["bbox"]
    tif_path = dirs["tmp"] / "projwin_test.tif"
    png_path = dirs["tmp"] / "projwin_test.png"
    out_path = dirs["work"] / f"projwin_test_{zoom_name}.png"

    try:
        _crop_grib(grib_path, tif_path, bbox)
        _colorize(tif_path, png_path, clr_file)
        weather = _resize_weather(png_path, zoom_cfg["width"], zoom_cfg["height"])
        weather = _denoise_weather(weather, dirs[f"weather_{zoom_name}"], out_path.name)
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
