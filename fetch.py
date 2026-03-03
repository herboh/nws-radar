"""Phase 1: Fetch radar frames from NWS."""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from config import (
    CROP_GEOMETRY,
    FRAME_HEADERS,
    HTTP_TIMEOUT,
    LISTING_HEADERS,
    LISTING_RE,
    NWS_BASE,
    Dirs,
)

log = logging.getLogger(__name__)

# Month abbreviation → number
_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4,
    "May": 5, "Jun": 6, "Jul": 7, "Aug": 8,
    "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}


# ---------------------------------------------------------------------------
# Listing parser
# ---------------------------------------------------------------------------

def parse_listing(html: str, station: str) -> list[tuple[str, datetime]]:
    """Parse the NWS autoindex HTML for frame entries.

    Returns a list of (gif_filename, utc_datetime) sorted oldest-first.
    Skips *_loop.gif entries.
    """
    prefix = station.upper() + "_"
    entries: list[tuple[str, datetime]] = []

    for m in LISTING_RE.finditer(html):
        filename = m.group(1)

        # Skip the loop GIF and frames from other stations
        if "_loop" in filename:
            continue
        if not filename.startswith(prefix):
            continue

        day, mon_str, year, hour, minute = (
            int(m.group(2)),
            m.group(3),
            int(m.group(4)),
            int(m.group(5)),
            int(m.group(6)),
        )
        month = _MONTHS.get(mon_str)
        if month is None:
            log.warning("Unknown month abbreviation %r in %s", mon_str, filename)
            continue

        dt = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
        entries.append((filename, dt))

    # Sort oldest-first (chronological)
    entries.sort(key=lambda e: e[1])
    return entries


def frame_name(station: str, dt: datetime) -> str:
    """Build the canonical local filename for a frame.

    Format: <STATION>_YYYY-MM-DD-HHMM.png
    """
    return f"{station.upper()}_{dt.strftime('%Y-%m-%d-%H%M')}.png"


# ---------------------------------------------------------------------------
# Download + convert
# ---------------------------------------------------------------------------

def _cache_bust(dt: datetime) -> str:
    """Build the ts= cache-busting query param value."""
    return dt.strftime("%Y%m%d%H%M00")


def _download_frame(
    station: str,
    gif_filename: str,
    dt: datetime,
    dirs: Dirs,
) -> str | None:
    """Download one frame GIF, convert to cropped PNG, save to raw/.

    Returns the local filename on success, None on failure.
    """
    local_name = frame_name(station, dt)
    dest = dirs.raw / local_name

    # Already have it
    if dest.exists():
        return None

    url = f"{NWS_BASE}{gif_filename}?ts={_cache_bust(dt)}"
    req = Request(url, headers=FRAME_HEADERS)

    try:
        with urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            gif_data = resp.read()
    except Exception:
        log.warning("Failed to download %s", url, exc_info=True)
        return None

    # Convert GIF → cropped PNG via ImageMagick (stdin → stdout)
    try:
        result = subprocess.run(
            [
                "magick", "gif:-",
                "-crop", CROP_GEOMETRY, "+repage",
                "png:-",
            ],
            input=gif_data,
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            log.warning("magick convert failed for %s: %s", gif_filename, result.stderr.decode())
            return None
        png_data = result.stdout
    except Exception:
        log.warning("magick convert error for %s", gif_filename, exc_info=True)
        return None

    # Atomic write
    fd, tmp_path = tempfile.mkstemp(dir=dirs.raw, suffix=".tmp")
    try:
        os.write(fd, png_data)
        os.close(fd)
        os.rename(tmp_path, dest)
    except Exception:
        os.close(fd)
        os.unlink(tmp_path)
        raise

    log.info("Saved %s", local_name)
    return local_name


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fetch_frames(station: str, dirs: Dirs) -> list[str]:
    """Fetch new frames from NWS. Returns list of newly downloaded filenames."""
    dirs.ensure()

    # GET the listing page
    url = NWS_BASE
    req = Request(url, headers=LISTING_HEADERS)
    try:
        with urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    except Exception:
        log.error("Failed to fetch listing from %s", url, exc_info=True)
        raise

    entries = parse_listing(html, station)
    if not entries:
        log.warning("No frames found in listing for station %s", station)
        return []

    log.info("Listing has %d frames for %s", len(entries), station)

    # Download in parallel
    new_frames: list[str] = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(_download_frame, station, gif_name, dt, dirs): gif_name
            for gif_name, dt in entries
        }
        for future in as_completed(futures):
            result = future.result()
            if result:
                new_frames.append(result)

    new_frames.sort()
    if new_frames:
        log.info("Downloaded %d new frames", len(new_frames))
    else:
        log.info("No new frames to download")
    return new_frames
