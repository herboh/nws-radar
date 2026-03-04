"""MRMS processing pipeline: GRIB crop -> colorize -> composite."""

import io
import logging
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from config import BBOX_360, CLR_FILE, FRAME_H, FRAME_W, MRMS_NODATA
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


def _crop_grib(grib_path, out_tif):
    """Crop MRMS grib in native 0-360 lon space and set nodata."""
    cmd = [
        "gdal_translate",
        "-q",
        "-projwin",
        str(BBOX_360["west"]),
        str(BBOX_360["north"]),
        str(BBOX_360["east"]),
        str(BBOX_360["south"]),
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


def _resize_weather(png_path):
    """Resize weather image to target output dimensions."""
    with Image.open(png_path).convert("RGBA") as weather:
        return weather.resize((FRAME_W, FRAME_H), Image.NEAREST)


def _composite(weather, basemap, skeleton):
    """Composite basemap + weather + skeleton."""
    canvas = basemap.copy()
    canvas.paste(weather, mask=weather.split()[3])
    canvas.paste(skeleton, mask=skeleton.split()[3])
    return canvas


def render_weather_overlay(grib_path, dirs):
    """Render weather-only PNG for bbox/projwin calibration."""
    grib_path = Path(grib_path)
    clr_file = _resolve_clr_path()
    tif_path = dirs["tmp"] / "projwin_test.tif"
    png_path = dirs["tmp"] / "projwin_test.png"
    out_path = dirs["work"] / "projwin_test_weather.png"

    try:
        _crop_grib(grib_path, tif_path)
        _colorize(tif_path, png_path, clr_file)
        weather = _resize_weather(png_path)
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


def process_grib(grib_path, dt, dirs, basemap, skeleton):
    """Process one grib file into final output frame."""
    output_path = dirs["output_frames"] / frame_name(dt)
    if output_path.exists():
        return None

    clr_file = _resolve_clr_path()
    tif_path = dirs["tmp"] / f"{grib_path.stem}.crop.tif"
    png_path = dirs["tmp"] / f"{grib_path.stem}.weather.png"

    try:
        _crop_grib(grib_path, tif_path)
        _colorize(tif_path, png_path, clr_file)
        weather = _resize_weather(png_path)
        composed = _composite(weather, basemap, skeleton)

        buf = io.BytesIO()
        composed.save(buf, format="PNG")
        atomic_write(buf.getvalue(), output_path)
        return output_path
    finally:
        for tmp in (tif_path, png_path):
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass


def process_frames(dirs):
    """Process all grib files in work/grib into output frames."""
    basemap_path = dirs["work"] / "dark_basemap.png"
    skeleton_path = dirs["work"] / "skeleton.png"
    if not basemap_path.exists() or not skeleton_path.exists():
        raise FileNotFoundError(
            "Basemap or skeleton not found. Run 'generate-basemap' first."
        )

    with Image.open(basemap_path).convert("RGBA") as basemap_img:
        basemap = basemap_img.copy()
    with Image.open(skeleton_path).convert("RGBA") as skeleton_img:
        skeleton = skeleton_img.copy()

    processed = []
    for grib_path in sorted(dirs["grib"].glob("*.grib2")):
        dt = _timestamp_from_grib(grib_path)
        try:
            output_path = process_grib(grib_path, dt, dirs, basemap, skeleton)
            if output_path is None:
                continue
            processed.append(output_path.name)
            log.info("Processed %s -> %s", grib_path.name, output_path.name)
        except Exception:
            log.warning("Failed processing %s", grib_path.name, exc_info=True)

    return processed
