"""One-time basemap restyling: clean NWS frame → Gruvbox dark theme.

Uses an exact per-color LUT instead of fuzz-based replacement,
preserving anti-aliased text, road edges, and coastline transitions.
"""

import logging
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from config import CROP_GEOMETRY, GRUVBOX

log = logging.getLogger(__name__)

# --- original basemap anchor colors ---
_O_WHITE = np.array([254, 254, 254], dtype=float)
_O_BLACK = np.array([5, 5, 5], dtype=float)
_O_RED = np.array([155, 14, 14], dtype=float)   # dominant highway red
_O_WATER = np.array([194, 234, 240], dtype=float)

# --- Gruvbox dark targets ---
_D_BG = np.array(GRUVBOX["dark0"], dtype=float)
_D_WATER = np.array(GRUVBOX["dark1"], dtype=float)
_D_TEXT = np.array(GRUVBOX["light2"], dtype=float)
_D_RED = np.array(GRUVBOX["red"], dtype=float)

_SAT_THRESH = 0.10  # below this → neutral
_WEATHER_SAT = 0.25  # saturated non-red/water hues → weather


def _hue_sat(r, g, b):
    """Return (hue 0-360, saturation 0-1) from RGB."""
    mx = max(r, g, b)
    mn = min(r, g, b)
    if mx == 0:
        return 0.0, 0.0
    sat = (mx - mn) / mx
    if sat == 0:
        return 0.0, 0.0
    d = mx - mn
    if mx == r:
        h = 60 * (((g - b) / d) % 6)
    elif mx == g:
        h = 60 * ((b - r) / d + 2)
    else:
        h = 60 * ((r - g) / d + 4)
    return h, sat


def _classify(r, g, b, weather_aware=False):
    """Classify pixel by HSV hue/saturation.

    Returns 'neutral', 'red', 'blue', or (if weather_aware) 'weather'.
    Weather = greens, yellows, saturated blues from radar echoes.
    """
    h, sat = _hue_sat(r, g, b)
    if sat < _SAT_THRESH:
        return "neutral"

    if weather_aware and sat >= _WEATHER_SAT:
        # Green/teal/yellow radar echoes (hue 40–170)
        if 40 <= h <= 170:
            return "weather"
        # Saturated blue radar echoes (hue 170–250, higher sat than water)
        if 170 < h < 250:
            return "weather"

    if h < 40 or h > 330:
        return "red"
    if 150 < h < 250:
        return "blue"
    return "neutral"


def _alpha_between(pixel, fg, bg):
    """Solve pixel = fg*α + bg*(1-α) for α, averaged over valid channels."""
    denom = fg - bg
    valid = np.abs(denom) > 8
    if not valid.any():
        return 0.5
    alphas = (pixel[valid] - bg[valid]) / denom[valid]
    return float(np.clip(np.mean(alphas), 0.0, 1.0))


def _lerp(a, b, t):
    return np.clip(a * (1.0 - t) + b * t, 0, 255).astype(np.uint8)


def _remap_color(r, g, b, weather_aware=False):
    """Map one original basemap color to its Gruvbox dark equivalent.
    If weather_aware, radar echo colors are returned unchanged.
    """
    cat = _classify(r, g, b, weather_aware=weather_aware)
    px = np.array([r, g, b], dtype=float)

    if cat == "weather":
        return (r, g, b)

    if cat == "neutral":
        # t=0 → black (text) → light text;  t=1 → white (bg) → dark bg
        t = _alpha_between(px, _O_WHITE, _O_BLACK)
        return tuple(_lerp(_D_TEXT, _D_BG, t))

    if cat == "red":
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        red_lum = float(0.299 * _O_RED[0] + 0.587 * _O_RED[1] + 0.114 * _O_RED[2])
        if lum >= red_lum:
            # bright side: red ↔ white  →  gruvbox-red ↔ dark-bg
            alpha = _alpha_between(px, _O_RED, _O_WHITE)
            return tuple(_lerp(_D_BG, _D_RED, alpha))
        else:
            # dark side: red ↔ black  →  gruvbox-red ↔ light-text
            alpha = _alpha_between(px, _O_RED, _O_BLACK)
            return tuple(_lerp(_D_TEXT, _D_RED, alpha))

    # blue — water
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    water_lum = float(0.299 * _O_WATER[0] + 0.587 * _O_WATER[1] + 0.114 * _O_WATER[2])
    if lum >= water_lum:
        alpha = _alpha_between(px, _O_WATER, _O_WHITE)
        return tuple(_lerp(_D_BG, _D_WATER, alpha))
    else:
        alpha = _alpha_between(px, _O_WATER, _O_BLACK)
        return tuple(_lerp(_D_TEXT, _D_WATER, alpha))


def apply_lut(img, weather_aware=False):
    """Remap image colors via LUT. Returns new PIL Image.

    weather_aware=False  → restyle basemap (remap everything)
    weather_aware=True   → restyle radar frame (preserve weather echoes)
    """
    arr = np.array(img)
    flat = arr.reshape(-1, 3)
    unique = np.unique(flat, axis=0)
    log.info("Mapping %d unique colors (weather_aware=%s)", len(unique), weather_aware)

    # Build LUT dict: (r,g,b) → (nr,ng,nb)
    lut = {}
    for rgb in unique:
        key = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
        lut[key] = _remap_color(*key, weather_aware=weather_aware)

    # Vectorised application via integer key lookup
    keys = flat[:, 0].astype(np.int32) * 65536 + flat[:, 1].astype(np.int32) * 256 + flat[:, 2].astype(np.int32)
    max_key = int(keys.max())
    lookup = np.zeros((max_key + 1, 3), dtype=np.uint8)
    for k_rgb, v_rgb in lut.items():
        idx = k_rgb[0] * 65536 + k_rgb[1] * 256 + k_rgb[2]
        lookup[idx] = v_rgb

    out = lookup[keys].reshape(arr.shape)
    return Image.fromarray(out)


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

    if crop:
        r = subprocess.run(
            ["magick", str(clean_frame), "-crop", CROP_GEOMETRY, "+repage", str(clean_dest)],
            capture_output=True, timeout=30,
        )
        if r.returncode != 0:
            raise RuntimeError(f"Failed to crop: {r.stderr.decode()}")
    else:
        shutil.copy2(clean_frame, clean_dest)

    img = Image.open(clean_dest).convert("RGB")
    dark_img = apply_lut(img, weather_aware=False)
    dark_img.save(dark_dest)

    log.info("Saved clean basemap: %s", clean_dest)
    log.info("Saved dark basemap: %s", dark_dest)
    return dark_dest
