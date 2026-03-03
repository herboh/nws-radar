"""Phase 3: Assemble processed frames into a looping GIF."""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from pathlib import Path

from config import GIF_DELAY, GIF_LOOP, Dirs

log = logging.getLogger(__name__)


def assemble_gif(station: str, dirs: Dirs) -> Path | None:
    """Assemble output frames into a looping GIF.

    Returns the GIF path on success, None if no frames or unchanged.
    """
    dirs.ensure()
    station = station.upper()

    gif_path = dirs.output / f"{station}_loop.gif"

    # Gather frames sorted alphabetically (= chronologically)
    frames = sorted(dirs.output_frames.glob(f"{station}_*.png"))
    if not frames:
        log.warning("No processed frames to assemble")
        return None

    # Skip reassembly if GIF is newer than all frames
    if gif_path.exists():
        gif_mtime = gif_path.stat().st_mtime
        newest_frame = max(f.stat().st_mtime for f in frames)
        if gif_mtime >= newest_frame:
            log.info("GIF is up to date (%d frames)", len(frames))
            return gif_path

    log.info("Assembling %d frames into %s", len(frames), gif_path.name)

    cmd = [
        "magick",
        "-delay", str(GIF_DELAY),
        "-loop", str(GIF_LOOP),
        *[str(f) for f in frames],
        "-layers", "Optimize",
        "gif:-",
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        log.error("GIF assembly timed out")
        return None

    if result.returncode != 0:
        log.error("GIF assembly failed: %s", result.stderr.decode(errors="replace"))
        return None

    # Atomic write
    fd, tmp_path = tempfile.mkstemp(dir=dirs.output, suffix=".tmp")
    try:
        os.write(fd, result.stdout)
        os.close(fd)
        os.rename(tmp_path, gif_path)
    except Exception:
        os.close(fd)
        os.unlink(tmp_path)
        raise

    size_kb = gif_path.stat().st_size / 1024
    log.info("Wrote %s (%.1f KB, %d frames)", gif_path.name, size_kb, len(frames))
    return gif_path
