"""Phase 3: Assemble processed frames into a looping GIF."""

import logging
import subprocess

from config import GIF_DELAY
from fetch import _atomic_write

log = logging.getLogger(__name__)


def assemble_gif(station, dirs):
    """Assemble output frames into a looping GIF. Returns path or None."""
    station = station.upper()
    gif_path = dirs["output"] / f"{station}_loop.gif"

    frames = sorted(dirs["output_frames"].glob(f"{station}_*.png"))
    if not frames:
        log.warning("No processed frames to assemble")
        return None

    # Skip if GIF is newer than all frames
    if gif_path.exists():
        gif_mtime = gif_path.stat().st_mtime
        if gif_mtime >= max(f.stat().st_mtime for f in frames):
            log.info("GIF is up to date (%d frames)", len(frames))
            return gif_path

    log.info("Assembling %d frames into %s", len(frames), gif_path.name)
    result = subprocess.run(
        ["magick", "-delay", str(GIF_DELAY), "-loop", "0",
         *[str(f) for f in frames], "-layers", "Optimize", "gif:-"],
        capture_output=True, timeout=120,
    )
    if result.returncode != 0:
        log.error("GIF assembly failed: %s", result.stderr.decode(errors="replace"))
        return None

    _atomic_write(result.stdout, gif_path)
    log.info("Wrote %s (%.1f KB, %d frames)", gif_path.name, gif_path.stat().st_size / 1024, len(frames))
    return gif_path
