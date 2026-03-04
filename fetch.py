"""Fetch MRMS GRIB2 files from AWS S3."""

import gzip
import logging
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import S3_BUCKET, S3_PREFIX
from util import atomic_write

log = logging.getLogger(__name__)

_AWS_LS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\s+\d+\s+(\S+)$")
_FILENAME_RE = re.compile(
    r"^MRMS_MergedBaseReflectivity_00\.50_(\d{8}-\d{6})\.grib2\.gz$"
)


def frame_name(dt):
    """MRMS_YYYY-MM-DD-HHMMSS.png"""
    return f"MRMS_{dt.strftime('%Y-%m-%d-%H%M%S')}.png"


def _grib_name(dt):
    return f"MRMS_{dt.strftime('%Y-%m-%d-%H%M%S')}.grib2"


def _run_aws_ls(prefix):
    cmd = [
        "aws",
        "s3",
        "ls",
        "--no-sign-request",
        f"s3://{S3_BUCKET}/{prefix}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"aws s3 ls failed: {result.stderr.strip()}")
    return result.stdout


def _parse_listing(prefix, output):
    entries = []
    for line in output.splitlines():
        match = _AWS_LS_RE.match(line.strip())
        if not match:
            continue
        filename = match.group(1)
        stamp_match = _FILENAME_RE.match(filename)
        if not stamp_match:
            continue
        dt = datetime.strptime(stamp_match.group(1), "%Y%m%d-%H%M%S").replace(
            tzinfo=timezone.utc
        )
        key = f"{prefix}{filename}"
        entries.append((key, dt))
    entries.sort(key=lambda item: item[1])
    return entries


def list_available(date_str=None):
    """Return available MRMS keys/timestamps for one UTC date."""
    if date_str is None:
        date_str = datetime.now(timezone.utc).strftime("%Y%m%d")

    prefix = f"{S3_PREFIX}/{date_str}/"
    output = _run_aws_ls(prefix)
    return _parse_listing(prefix, output)


def _candidate_dates():
    now = datetime.now(timezone.utc).date()
    return [
        now.strftime("%Y%m%d"),
        (now - timedelta(days=1)).strftime("%Y%m%d"),
    ]


def _download_grib(key, dest):
    """Download and gunzip a single .grib2.gz object to a .grib2 file."""
    cmd = [
        "aws",
        "s3",
        "cp",
        "--no-sign-request",
        f"s3://{S3_BUCKET}/{key}",
        "-",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=120)
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"aws s3 cp failed for {key}: {stderr}")

    data = gzip.decompress(result.stdout)
    atomic_write(data, dest)


def fetch_latest(dirs, count=1):
    """Fetch latest N MRMS files and return list of (datetime, local_grib_path)."""
    if count < 1:
        return []

    entries = []
    for date_str in _candidate_dates():
        try:
            entries.extend(list_available(date_str))
        except Exception:
            log.warning("Failed listing for %s", date_str, exc_info=True)

    if not entries:
        log.warning("No MRMS files found in S3 listing")
        return []

    entries.sort(key=lambda item: item[1])
    selected = entries[-count:]
    fetched = []

    for key, dt in selected:
        out_frame = dirs["output_frames"] / frame_name(dt)
        if out_frame.exists():
            log.debug("Skipping %s (output frame already exists)", out_frame.name)
            continue

        grib_path = dirs["grib"] / _grib_name(dt)
        if grib_path.exists():
            fetched.append((dt, grib_path))
            continue

        try:
            _download_grib(key, grib_path)
            log.info("Fetched %s", Path(key).name)
            fetched.append((dt, grib_path))
        except Exception:
            log.warning("Failed to fetch %s", key, exc_info=True)

    fetched.sort(key=lambda item: item[0])
    return fetched
