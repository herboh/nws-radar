"""Assemble rolling and daily MRMS GIF artifacts."""

import logging
import re
import subprocess
from datetime import datetime, timezone

from config import GIF_DELAY, WINDOW_SIZE
from util import atomic_write

log = logging.getLogger(__name__)

_FRAME_RE = re.compile(r"^MRMS_(\d{4}-\d{2}-\d{2}-\d{6})\.png$")
_GRIB_RE = re.compile(r"^MRMS_(\d{4}-\d{2}-\d{2}-\d{6})\.grib2$")


def _run_magick(frames):
    result = subprocess.run(
        [
            "magick",
            "-delay",
            str(GIF_DELAY),
            "-loop",
            "0",
            *[str(frame) for frame in frames],
            "-layers",
            "Optimize",
            "gif:-",
        ],
        capture_output=True,
        timeout=180,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"GIF assembly failed: {stderr}")
    return result.stdout


def _frame_timestamp(frame_path):
    match = _FRAME_RE.match(frame_path.name)
    if not match:
        return None
    return datetime.strptime(match.group(1), "%Y-%m-%d-%H%M%S").replace(
        tzinfo=timezone.utc
    )


def _grib_timestamp(grib_path):
    match = _GRIB_RE.match(grib_path.name)
    if match:
        return datetime.strptime(match.group(1), "%Y-%m-%d-%H%M%S").replace(
            tzinfo=timezone.utc
        )
    return datetime.fromtimestamp(grib_path.stat().st_mtime, tz=timezone.utc)


def assemble_gif(dirs, zoom_name):
    """Assemble newest composed frames into a loop GIF for one zoom level."""
    gif_path = dirs[f"gif_{zoom_name}"] / "MRMS_loop.gif"
    frames_dir = dirs[f"frames_{zoom_name}"]
    frames = sorted(frames_dir.glob("MRMS_*.png"))
    if not frames:
        log.warning("No composed frames for %s", zoom_name)
        return None

    frames = frames[-WINDOW_SIZE:]
    if gif_path.exists():
        gif_mtime = gif_path.stat().st_mtime
        if gif_mtime >= max(frame.stat().st_mtime for frame in frames):
            log.info("%s loop already up to date (%d frames)", zoom_name, len(frames))
            return gif_path

    gif_data = _run_magick(frames)
    atomic_write(gif_data, gif_path)
    log.info("Wrote %s %s (%d frames)", zoom_name, gif_path.name, len(frames))
    return gif_path


def assemble_all_gifs(dirs):
    """Assemble loop GIFs for all zoom levels."""
    results = []
    for zoom_name in dirs["zoom_levels"]:
        try:
            gif_path = assemble_gif(dirs, zoom_name)
            if gif_path:
                results.append((zoom_name, gif_path))
        except Exception:
            log.warning("Failed GIF assembly for %s", zoom_name, exc_info=True)
    return results


def archive_daily(dirs, zoom_name):
    """Archive completed UTC days for one zoom level."""
    today = datetime.now(timezone.utc).date()
    weather_dir = dirs[f"weather_{zoom_name}"]
    frames_dir = dirs[f"frames_{zoom_name}"]
    groups = {}

    for weather_file in sorted(weather_dir.glob("MRMS_*.png")):
        dt = _frame_timestamp(weather_file)
        if dt is None:
            continue
        if dt.date() >= today:
            continue
        groups.setdefault(dt.date(), []).append(weather_file)

    gribs_by_day = {}
    for grib_file in sorted(dirs["grib"].glob("*.grib2")):
        dt = _grib_timestamp(grib_file)
        if dt.date() >= today:
            continue
        gribs_by_day.setdefault(dt.date(), []).append(grib_file)

    archived = []
    for day in sorted(groups):
        weather_files = groups[day]

        # Build archive GIF from composed frames (if they exist)
        composed = [frames_dir / f.name for f in weather_files]
        composed = [f for f in composed if f.exists()]

        day_dir = dirs[f"archive_{zoom_name}"] / day.strftime("%Y") / day.strftime("%m")
        day_dir.mkdir(parents=True, exist_ok=True)
        gif_path = day_dir / f"{day.strftime('%d')}.gif"

        if composed:
            rebuild = True
            if gif_path.exists():
                gif_mtime = gif_path.stat().st_mtime
                newest_mtime = max(f.stat().st_mtime for f in composed)
                rebuild = gif_mtime < newest_mtime

            if rebuild:
                gif_data = _run_magick(composed)
                atomic_write(gif_data, gif_path)
                log.info("Archived %s %s with %d frames", zoom_name, gif_path, len(composed))

        # Clean up composed frames for archived days
        for f in composed:
            f.unlink(missing_ok=True)

        # Clean up weather files for archived days
        for f in weather_files:
            f.unlink(missing_ok=True)

        # Clean up source gribs for archived days.
        for f in gribs_by_day.get(day, []):
            f.unlink(missing_ok=True)

        archived.append(gif_path)

    return archived


def archive_all_daily(dirs):
    """Archive completed UTC days for all zoom levels."""
    all_archived = []
    for zoom_name in dirs["zoom_levels"]:
        try:
            archived = archive_daily(dirs, zoom_name)
            all_archived.extend(archived)
        except Exception:
            log.warning("Failed daily archive for %s", zoom_name, exc_info=True)
    return all_archived
