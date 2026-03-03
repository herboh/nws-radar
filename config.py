"""Constants, defaults, and path helpers."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# NWS endpoint
# ---------------------------------------------------------------------------

NWS_BASE = "https://radar.weather.gov/ridge/standard/"

# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

USER_AGENT = "nws-radar-sync/3.0 (+dashboard)"
HTTP_TIMEOUT = 20  # seconds

LISTING_HEADERS = {
    "User-Agent": USER_AGENT,
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Accept": "text/html,*/*;q=0.8",
}

FRAME_HEADERS = {
    "User-Agent": USER_AGENT,
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Accept": "image/gif,*/*;q=0.8",
}

# ---------------------------------------------------------------------------
# Frame naming
# ---------------------------------------------------------------------------

# Matches: KRAX_2026-02-24-1709.png
FRAME_RE = re.compile(r"^[A-Za-z0-9]+_\d{4}-\d{2}-\d{2}-\d{4}\.png$")

# Listing HTML entry: <a href="KRAX_3.gif">KRAX_3.gif</a>  24-Feb-2026 19:23  53420
LISTING_RE = re.compile(
    r'<a href="([^"]+\.gif)">[^<]+</a>\s+'
    r"(\d{2})-([A-Za-z]{3})-(\d{4})\s+(\d{2}):(\d{2})\s+\d+"
)

# ---------------------------------------------------------------------------
# Image geometry
# ---------------------------------------------------------------------------

CROP_GEOMETRY = "600x470+0+40"

# ---------------------------------------------------------------------------
# GIF
# ---------------------------------------------------------------------------

GIF_DELAY = 12  # centiseconds (120ms per frame)
GIF_LOOP = 0  # infinite

# ---------------------------------------------------------------------------
# Gruvbox basemap color rules
# ---------------------------------------------------------------------------

@dataclass
class ColorRule:
    """A single target→fill color replacement with fuzz tolerance."""
    target: str
    fill: str
    fuzz: float  # percent


# Applied in order. First pass is a broad background swap.
BASEMAP_RULES: list[ColorRule] = [
    ColorRule("#FEFEFE", "#1d2021", 8.0),   # white bg → dark (broad pass)
    ColorRule("#C8E6FF", "#282828", 12.0),   # water → dark1
    ColorRule("#808080", "#504945", 5.0),    # county lines → dark3
    ColorRule("#000000", "#ebdbb2", 8.0),    # labels/roads → light2
    ColorRule("#FF0000", "#cc241d", 10.0),   # highways → gruvbox red
]

# ---------------------------------------------------------------------------
# Processing
# ---------------------------------------------------------------------------

THRESHOLD_PCT = 4  # percent, for weather mask binarization
MORPH_KERNEL = "Diamond:1"

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_STATION = "KRAX"
DEFAULT_WINDOW = 20  # frames in rolling window


# ---------------------------------------------------------------------------
# Directory helpers
# ---------------------------------------------------------------------------

@dataclass
class Dirs:
    """Resolved directory paths for a station run."""
    base: Path
    raw: Path
    output_frames: Path
    output: Path
    work: Path

    def ensure(self) -> None:
        """Create all directories if they don't exist."""
        for d in (self.raw, self.output_frames, self.work):
            d.mkdir(parents=True, exist_ok=True)


def make_dirs(data_dir: str | Path, station: str | None = None) -> Dirs:
    """Build directory paths from a base data directory."""
    base = Path(data_dir)
    return Dirs(
        base=base,
        raw=base / "work" / "raw",
        work=base / "work",
        output_frames=base / "output" / "frames",
        output=base / "output",
    )
