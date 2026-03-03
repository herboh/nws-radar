"""Phase 2: Process raw frames through the image pipeline."""

import logging
import subprocess

from config import MORPH_KERNEL, THRESHOLD_PCT
from fetch import _atomic_write

log = logging.getLogger(__name__)


def _process_frame(raw_path, clean_basemap, dark_basemap, output_path):
    """Diff → mask → extract weather → composite over dark basemap.
    Single magick command, no temp files (uses mpr: registers).
    """
    cmd = [
        "magick",
        str(raw_path),
        "(", str(clean_basemap), ")",
        "-compose", "Difference", "-composite",
        "-colorspace", "Gray",
        "-threshold", f"{THRESHOLD_PCT}%",
        "-morphology", "Open", MORPH_KERNEL,
        "-morphology", "Close", MORPH_KERNEL,
        "-write", "mpr:mask", "+delete",
        str(raw_path), "mpr:mask",
        "-alpha", "Off",
        "-compose", "CopyOpacity", "-composite",
        str(dark_basemap), "+swap",
        "-compose", "Over", "-composite",
        "png:-",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    if result.returncode != 0:
        log.warning("Failed %s: %s", raw_path.name, result.stderr.decode(errors="replace"))
        return False

    _atomic_write(result.stdout, output_path)
    return True


def process_frames(station, dirs):
    """Process raw frames that don't yet have output counterparts."""
    station = station.upper()
    clean = dirs["work"] / f"{station}_clean_basemap.png"
    dark = dirs["work"] / f"{station}_dark_basemap.png"

    if not clean.exists() or not dark.exists():
        raise FileNotFoundError("Basemap not found. Run 'restyle-basemap' first.")

    raw_frames = sorted(dirs["raw"].glob(f"{station}_*.png"))
    new = []
    for raw in raw_frames:
        out = dirs["output_frames"] / raw.name
        if out.exists():
            continue
        if _process_frame(raw, clean, dark, out):
            log.info("Processed %s", raw.name)
            new.append(raw.name)
        else:
            log.warning("Skipped %s", raw.name)

    log.info("Processed %d new frames", len(new))
    return new
