"""Phase 1: Fetch radar frames from NWS."""

import logging
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from config import CROP_GEOMETRY, HTTP_HEADERS, HTTP_TIMEOUT, LISTING_RE, NWS_BASE

log = logging.getLogger(__name__)


def parse_listing(html, station):
    """Parse NWS autoindex HTML for frame entries.
    Returns list of (gif_filename, utc_datetime) sorted oldest-first.
    """
    prefix = station.upper() + "_"
    entries = []
    for m in LISTING_RE.finditer(html):
        filename = m.group(1)
        if "_loop" in filename or not filename.startswith(prefix):
            continue
        dt = datetime.strptime(
            f"{m.group(2)}-{m.group(3)}-{m.group(4)} {m.group(5)}:{m.group(6)}",
            "%d-%b-%Y %H:%M",
        ).replace(tzinfo=timezone.utc)
        entries.append((filename, dt))
    entries.sort(key=lambda e: e[1])
    return entries


def frame_name(station, dt):
    """STATION_YYYY-MM-DD-HHMM.png"""
    return f"{station.upper()}_{dt.strftime('%Y-%m-%d-%H%M')}.png"


def _atomic_write(data, dest):
    """Write bytes to dest via temp file + rename."""
    fd, tmp = tempfile.mkstemp(dir=dest.parent, suffix=".tmp")
    try:
        os.write(fd, data)
        os.close(fd)
        os.rename(tmp, dest)
    except Exception:
        os.close(fd)
        os.unlink(tmp)
        raise


def _download_frame(station, gif_filename, dt, dirs):
    """Download one GIF, convert to cropped PNG, save to raw/. Returns filename or None."""
    local = frame_name(station, dt)
    dest = dirs["raw"] / local
    if dest.exists():
        return None

    url = f"{NWS_BASE}{gif_filename}?ts={dt.strftime('%Y%m%d%H%M00')}"
    req = Request(url, headers={**HTTP_HEADERS, "Accept": "image/gif,*/*;q=0.8"})
    try:
        with urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            gif_data = resp.read()
    except Exception:
        log.warning("Failed to download %s", url, exc_info=True)
        return None

    result = subprocess.run(
        ["magick", "gif:-", "-crop", CROP_GEOMETRY, "+repage", "png:-"],
        input=gif_data, capture_output=True, timeout=30,
    )
    if result.returncode != 0:
        log.warning("magick failed for %s: %s", gif_filename, result.stderr.decode())
        return None

    _atomic_write(result.stdout, dest)
    log.info("Saved %s", local)
    return local


def fetch_frames(station, dirs):
    """Fetch new frames from NWS. Returns list of newly downloaded filenames."""
    url = NWS_BASE
    req = Request(url, headers={**HTTP_HEADERS, "Accept": "text/html,*/*;q=0.8"})
    with urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        html = resp.read().decode("utf-8", errors="replace")

    entries = parse_listing(html, station)
    if not entries:
        log.warning("No frames found for station %s", station)
        return []
    log.info("Listing has %d frames for %s", len(entries), station)

    new = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(_download_frame, station, f, dt, dirs) for f, dt in entries]
        for fut in as_completed(futures):
            name = fut.result()
            if name:
                new.append(name)

    new.sort()
    log.info("Downloaded %d new frames", len(new))
    return new
