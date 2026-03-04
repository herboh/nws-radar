"""Assemble rolling and daily MRMS GIF artifacts."""

import logging
import re
import subprocess
from datetime import datetime, timezone

from config import GIF_DELAY, WINDOW_SIZE
from util import atomic_write

log = logging.getLogger(__name__)

_FRAME_RE = re.compile(r"^MRMS_(\d{4}-\d{2}-\d{2}-\d{6})\.png$")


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


def assemble_gif(dirs):
    """Assemble newest MRMS frames into output/MRMS_loop.gif."""
    gif_path = dirs["output"] / "MRMS_loop.gif"
    frames = sorted(dirs["output_frames"].glob("MRMS_*.png"))
    if not frames:
        log.warning("No processed frames to assemble")
        return None

    frames = frames[-WINDOW_SIZE:]
    if gif_path.exists():
        gif_mtime = gif_path.stat().st_mtime
        if gif_mtime >= max(frame.stat().st_mtime for frame in frames):
            log.info("MRMS_loop.gif already up to date (%d frames)", len(frames))
            return gif_path

    gif_data = _run_magick(frames)
    atomic_write(gif_data, gif_path)
    log.info("Wrote %s (%d frames)", gif_path.name, len(frames))
    return gif_path


def archive_daily(dirs):
    """Archive completed UTC days into archive/YYYY/MM/DD.gif and purge frame PNGs."""
    today = datetime.now(timezone.utc).date()
    groups = {}

    for frame in sorted(dirs["output_frames"].glob("MRMS_*.png")):
        dt = _frame_timestamp(frame)
        if dt is None:
            continue
        if dt.date() >= today:
            continue
        groups.setdefault(dt.date(), []).append(frame)

    archived = []
    for day in sorted(groups):
        frames = groups[day]
        day_dir = dirs["archive"] / day.strftime("%Y") / day.strftime("%m")
        day_dir.mkdir(parents=True, exist_ok=True)
        gif_path = day_dir / f"{day.strftime('%d')}.gif"

        rebuild = True
        if gif_path.exists():
            gif_mtime = gif_path.stat().st_mtime
            newest_frame_mtime = max(frame.stat().st_mtime for frame in frames)
            rebuild = gif_mtime < newest_frame_mtime

        if rebuild:
            gif_data = _run_magick(frames)
            atomic_write(gif_data, gif_path)
            log.info("Archived %s with %d frames", gif_path, len(frames))

        for frame in frames:
            frame.unlink(missing_ok=True)

        archived.append(gif_path)

    return archived
