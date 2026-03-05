"""Constants, defaults, and path helpers for MRMS ingest."""

from pathlib import Path

S3_BUCKET = "noaa-mrms-pds"
S3_PREFIX = "CONUS/MergedBaseReflectivity_00.50"

ZOOM_LEVELS = {
    "eastern_us": {
        "bbox": {"west": -90.0, "east": -72.0, "north": 45.0, "south": 25.0},
        "width": 720,
        "height": 800,
    },
    "southeast": {
        "bbox": {"west": -85.0, "east": -75.0, "north": 38.0, "south": 30.0},
        "width": 640,
        "height": 512,
    },
    "central_nc": {
        "bbox": {"west": -80.5, "east": -75.5, "north": 37.3, "south": 33.7},
        "width": 600,
        "height": 470,
    },
    "triangle": {
        "bbox": {"west": -79.5, "east": -78.2, "north": 36.3, "south": 35.5},
        "width": 520,
        "height": 320,
    },
}

DEFAULT_ZOOM = "central_nc"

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


def bbox_to_360(bbox):
    """Convert a -180..180 bbox to 0..360 longitude space."""
    return {
        "west": bbox["west"] + 360,
        "east": bbox["east"] + 360,
        "north": bbox["north"],
        "south": bbox["south"],
    }


def make_dirs(data_dir, zoom_levels=None):
    """Return dict of paths and ensure they exist."""
    if zoom_levels is None:
        zoom_levels = list(ZOOM_LEVELS.keys())

    base = Path(data_dir)
    dirs = {
        "base": base,
        "work": base / "work",
        "grib": base / "work" / "grib",
        "tmp": base / "work" / "tmp",
        "output": base / "output",
        "archive": base / "archive",
        "zoom_levels": zoom_levels,
    }

    for zoom in zoom_levels:
        dirs[f"weather_{zoom}"] = base / "output" / zoom / "weather"
        dirs[f"frames_{zoom}"] = base / "work" / zoom / "frames"
        dirs[f"basemap_{zoom}"] = base / "work" / zoom
        dirs[f"gif_{zoom}"] = base / "output" / zoom
        dirs[f"archive_{zoom}"] = base / "archive" / zoom

    ensure = ["work", "grib", "tmp", "output", "archive"]
    for zoom in zoom_levels:
        ensure.extend([
            f"weather_{zoom}", f"frames_{zoom}",
            f"basemap_{zoom}", f"gif_{zoom}", f"archive_{zoom}",
        ])

    for key in ensure:
        dirs[key].mkdir(parents=True, exist_ok=True)

    return dirs
