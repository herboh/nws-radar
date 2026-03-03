"""One-time basemap restyling: clean NWS frame → Gruvbox dark theme."""

import logging
import shutil
import subprocess
from pathlib import Path

from config import BASEMAP_RULES, CROP_GEOMETRY

log = logging.getLogger(__name__)


def restyle_basemap(clean_frame, station, dirs, crop=True):
    """Restyle a clean-sky NWS frame into a Gruvbox dark basemap.
    Saves clean + dark basemap to work/. Returns dark basemap path.
    """
    clean_frame = Path(clean_frame)
    if not clean_frame.exists():
        raise FileNotFoundError(f"Clean frame not found: {clean_frame}")

    station = station.upper()
    clean_dest = dirs["work"] / f"{station}_clean_basemap.png"
    dark_dest = dirs["work"] / f"{station}_dark_basemap.png"

    # Crop (or copy) the clean frame
    if crop:
        r = subprocess.run(
            ["magick", str(clean_frame), "-crop", CROP_GEOMETRY, "+repage", str(clean_dest)],
            capture_output=True, timeout=30,
        )
        if r.returncode != 0:
            raise RuntimeError(f"Failed to crop: {r.stderr.decode()}")
    else:
        shutil.copy2(clean_frame, clean_dest)

    # Apply color rules in a single magick command
    cmd = ["magick", str(clean_dest)]
    for target, fill, fuzz in BASEMAP_RULES:
        cmd.extend(["-fuzz", f"{fuzz}%", "-fill", fill, "-opaque", target])
    cmd.append(str(dark_dest))

    r = subprocess.run(cmd, capture_output=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError(f"Failed to restyle: {r.stderr.decode()}")

    log.info("Saved clean basemap: %s", clean_dest)
    log.info("Saved dark basemap: %s", dark_dest)
    return dark_dest
