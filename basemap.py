"""One-time basemap restyling: clean NWS frame → Gruvbox dark theme."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from config import BASEMAP_RULES, CROP_GEOMETRY, Dirs

log = logging.getLogger(__name__)


def restyle_basemap(
    clean_frame: str | Path,
    station: str,
    dirs: Dirs,
    *,
    crop: bool = True,
) -> Path:
    """Restyle a clean-sky NWS frame into a Gruvbox dark basemap.

    Saves two files:
        work/<STATION>_clean_basemap.png  — the clean input (cropped)
        work/<STATION>_dark_basemap.png   — the restyled output

    Returns the path to the dark basemap.
    """
    dirs.ensure()
    clean_frame = Path(clean_frame)
    if not clean_frame.exists():
        raise FileNotFoundError(f"Clean frame not found: {clean_frame}")

    station = station.upper()
    clean_dest = dirs.work / f"{station}_clean_basemap.png"
    dark_dest = dirs.work / f"{station}_dark_basemap.png"

    # Step 1: Copy (and optionally crop) the clean frame
    if crop:
        result = subprocess.run(
            [
                "magick", str(clean_frame),
                "-crop", CROP_GEOMETRY, "+repage",
                str(clean_dest),
            ],
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"Failed to crop clean frame: {result.stderr.decode()}"
            )
    else:
        shutil.copy2(clean_frame, clean_dest)

    log.info("Saved clean basemap: %s", clean_dest)

    # Step 2: Apply color rules sequentially
    # Start from the clean basemap, apply each rule in order
    # Build a single magick command with chained -fill/-fuzz/-opaque ops
    cmd = ["magick", str(clean_dest)]
    for rule in BASEMAP_RULES:
        cmd.extend([
            "-fuzz", f"{rule.fuzz}%",
            "-fill", rule.fill,
            "-opaque", rule.target,
        ])
    cmd.append(str(dark_dest))

    result = subprocess.run(cmd, capture_output=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(
            f"Failed to restyle basemap: {result.stderr.decode()}"
        )

    log.info("Saved dark basemap: %s", dark_dest)
    return dark_dest
