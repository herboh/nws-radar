"""Phase 2: Process raw frames through the image pipeline."""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from pathlib import Path

from config import MORPH_KERNEL, THRESHOLD_PCT, Dirs

log = logging.getLogger(__name__)


def _dark_basemap_path(station: str, dirs: Dirs) -> Path:
    return dirs.work / f"{station.upper()}_dark_basemap.png"


def _clean_basemap_path(station: str, dirs: Dirs) -> Path:
    return dirs.work / f"{station.upper()}_clean_basemap.png"


def _process_frame(
    raw_path: Path,
    clean_basemap: Path,
    dark_basemap: Path,
    output_path: Path,
) -> bool:
    """Run the 4-step pipeline on one frame via a single magick command.

    1. Difference: raw vs clean basemap
    2. Mask: grayscale → threshold → morphology open/close
    3. Extract: mask as alpha on raw frame
    4. Composite: weather over dark basemap

    Returns True on success.
    """
    # Single magick command using MPR (in-memory named registers):
    #
    #   1. Load raw and clean basemap, compute difference
    #   2. Convert to grayscale, threshold, morph open+close → mask
    #   3. Save mask to mpr:mask, delete from stack
    #   4. Load raw again, apply mask as alpha → weather-only RGBA
    #   5. Composite weather over dark basemap → output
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

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        log.warning("Processing timed out for %s", raw_path.name)
        return False

    if result.returncode != 0:
        log.warning(
            "Processing failed for %s: %s",
            raw_path.name,
            result.stderr.decode(errors="replace"),
        )
        return False

    # Atomic write
    fd, tmp_path = tempfile.mkstemp(dir=output_path.parent, suffix=".tmp")
    try:
        os.write(fd, result.stdout)
        os.close(fd)
        os.rename(tmp_path, output_path)
    except Exception:
        os.close(fd)
        os.unlink(tmp_path)
        raise

    return True


def process_frames(station: str, dirs: Dirs) -> list[str]:
    """Process raw frames that don't yet have output counterparts.

    Returns list of newly processed filenames.
    """
    dirs.ensure()
    station = station.upper()

    clean = _clean_basemap_path(station, dirs)
    dark = _dark_basemap_path(station, dirs)

    if not clean.exists() or not dark.exists():
        raise FileNotFoundError(
            f"Basemap not found. Run 'restyle-basemap' first.\n"
            f"  Expected: {clean}\n"
            f"       and: {dark}"
        )

    # Find raw frames for this station
    raw_frames = sorted(dirs.raw.glob(f"{station}_*.png"))
    if not raw_frames:
        log.info("No raw frames to process")
        return []

    new_frames: list[str] = []
    for raw_path in raw_frames:
        output_path = dirs.output_frames / raw_path.name

        if output_path.exists():
            continue

        if _process_frame(raw_path, clean, dark, output_path):
            log.info("Processed %s", raw_path.name)
            new_frames.append(raw_path.name)
        else:
            log.warning("Skipped %s (processing failed)", raw_path.name)

    if new_frames:
        log.info("Processed %d new frames", len(new_frames))
    else:
        log.info("No new frames to process")
    return new_frames
