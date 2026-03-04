"""Constants, defaults, and path helpers for MRMS ingest."""

from pathlib import Path

REGION_NAME = "KRAX"

S3_BUCKET = "noaa-mrms-pds"
S3_PREFIX = "CONUS/MergedBaseReflectivity_00.50"

BBOX = {
    "west": -80.5,
    "east": -75.5,
    "north": 37.3,
    "south": 33.7,
}
BBOX_360 = {
    "west": 279.5,
    "east": 284.5,
    "north": 37.3,
    "south": 33.7,
}

FRAME_W = 600
FRAME_H = 470

MRMS_NODATA = -999.0
CLR_FILE = "gruvbox.clr"

WINDOW_SIZE = 30
POLL_INTERVAL = 120

GIF_DELAY = 12  # centiseconds (120ms per frame)

GRUVBOX = {
    "dark0": (29, 32, 33),  # #1d2021
    "dark1": (40, 40, 40),  # #282828
    "dark3": (80, 73, 69),  # #504945
    "light2": (235, 219, 178),  # #ebdbb2
    "red": (204, 36, 29),  # #cc241d
}


def make_dirs(data_dir):
    """Return dict of paths and ensure they exist."""
    base = Path(data_dir)
    dirs = {
        "base": base,
        "work": base / "work",
        "grib": base / "work" / "grib",
        "tmp": base / "work" / "tmp",
        "output": base / "output",
        "output_frames": base / "output" / "frames",
        "archive": base / "archive",
    }
    for key in ("work", "grib", "tmp", "output", "output_frames", "archive"):
        dirs[key].mkdir(parents=True, exist_ok=True)
    return dirs
