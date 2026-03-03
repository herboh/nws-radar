"""Constants, defaults, and path helpers."""

import re
from pathlib import Path

NWS_BASE = "https://radar.weather.gov/ridge/standard/"
HTTP_TIMEOUT = 20
DEFAULT_STATION = "KRAX"
CROP_GEOMETRY = "600x470+0+40"
GIF_DELAY = 12  # centiseconds (120ms per frame)

NWS_BG_WHITE = (254, 254, 254)
NWS_BG_WATER = [(194, 234, 240), (194, 233, 239)]  # varies by 1 unit between frames

USER_AGENT = "nws-radar-sync/3.0 (+dashboard)"
HTTP_HEADERS = {
    "User-Agent": USER_AGENT,
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

# Listing HTML entry: <a href="KRAX_3.gif">KRAX_3.gif</a>  24-Feb-2026 19:23  53420
LISTING_RE = re.compile(
    r'<a href="([^"]+\.gif)">[^<]+</a>\s+'
    r"(\d{2})-([A-Za-z]{3})-(\d{4})\s+(\d{2}):(\d{2})\s+\d+"
)

# Gruvbox palette (RGB tuples)
GRUVBOX = {
    "dark0":  (29, 32, 33),    # #1d2021
    "dark1":  (40, 40, 40),    # #282828
    "dark3":  (80, 73, 69),    # #504945
    "light2": (235, 219, 178), # #ebdbb2
    "red":    (204, 36, 29),   # #cc241d
}

# Full Gruvbox 16-color palette for weather remapping (dark + bright variants)
GRUVBOX_WEATHER = [
    (204, 36,  29),   # red
    (251, 73,  52),   # bright red
    (215, 153, 33),   # yellow/orange
    (250, 189, 47),   # bright yellow
    (152, 151, 26),   # green
    (184, 187, 38),   # bright green
    (104, 157, 106),  # aqua
    (142, 192, 124),  # bright aqua
    (69,  133, 136),  # blue
    (131, 165, 152),  # bright blue
    (177, 98,  134),  # purple
    (211, 134, 155),  # bright purple
    (214, 93,  14),   # orange
    (254, 128, 25),   # bright orange
    (235, 219, 178),  # light (fg)
    (80,  73,  69),   # dark3 (dim)
]

# Legacy fuzz rules (kept for reference; LUT approach is preferred)
BASEMAP_RULES = [
    ("#FEFEFE", "#1d2021", 8.0),   # white bg → dark
    ("#C8E6FF", "#282828", 12.0),   # water → dark1
    ("#808080", "#504945", 5.0),    # county lines → dark3
    ("#000000", "#ebdbb2", 8.0),    # labels/roads → light2
    ("#FF0000", "#cc241d", 10.0),   # highways → gruvbox red
]


def make_dirs(data_dir):
    """Return dict of paths and ensure they exist."""
    base = Path(data_dir)
    dirs = {
        "base": base,
        "raw": base / "work" / "raw",
        "work": base / "work",
        "output_frames": base / "output" / "frames",
        "output": base / "output",
    }
    for d in (dirs["raw"], dirs["output_frames"]):
        d.mkdir(parents=True, exist_ok=True)
    return dirs
