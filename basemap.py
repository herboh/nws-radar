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


def _classify(r, g, b):
    """Classify pixel as 'neutral', 'red', or 'blue' by HSV hue/saturation."""
    mx = max(r, g, b)
    mn = min(r, g, b)
    if mx == 0:
        return "neutral"
    sat = (mx - mn) / mx
    if sat < _SAT_THRESH:
        return "neutral"
    d = mx - mn
    if mx == r:
        h = 60 * (((g - b) / d) % 6)
    elif mx == g:
        h = 60 * ((b - r) / d + 2)
    else:
        h = 60 * ((r - g) / d + 4)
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


def _remap_color(r, g, b):
    """Map one original basemap color to its Gruvbox dark equivalent."""
    cat = _classify(r, g, b)
    px = np.array([r, g, b], dtype=float)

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


def _build_and_apply_lut(img):
    """Build a color LUT from unique pixels and apply it. Returns new Image."""
    arr = np.array(img)
    flat = arr.reshape(-1, 3)
    unique = np.unique(flat, axis=0)
    log.info("Mapping %d unique colors", len(unique))

    # Build LUT dict: (r,g,b) → (nr,ng,nb)
    lut = {}
    for rgb in unique:
        key = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
        lut[key] = _remap_color(*key)

    # Vectorised application via integer key lookup
    keys = flat[:, 0].astype(np.int32) * 65536 + flat[:, 1].astype(np.int32) * 256 + flat[:, 2].astype(np.int32)
    max_key = int(keys.max())
    lookup = np.zeros((max_key + 1, 3), dtype=np.uint8)
    for k_rgb, v_rgb in lut.items():
        idx = k_rgb[0] * 65536 + k_rgb[1] * 256 + k_rgb[2]
        lookup[idx] = v_rgb

    out = lookup[keys].reshape(arr.shape)
    return Image.fromarray(out), lut


def generate_skeleton(station, dirs):
    """Generate a skeleton overlay from the dark basemap.

    Makes Gruvbox background colors (#1d2021 and #282828) transparent,
    leaving only text, roads, and county lines as opaque pixels on a
    transparent background.
    """
    station = station.upper()
    dark_path = dirs["work"] / f"{station}_dark_basemap.png"
    skel_path = dirs["work"] / f"{station}_skeleton.png"

    if not dark_path.exists():
        raise FileNotFoundError(f"Dark basemap not found: {dark_path}")

    img = Image.open(dark_path).convert("RGBA")
    arr = np.array(img)
    rgb = arr[:, :, :3]

    bg0 = np.array(GRUVBOX["dark0"], dtype=np.uint8)
    bg1 = np.array(GRUVBOX["dark1"], dtype=np.uint8)

    mask_bg0 = np.all(rgb == bg0, axis=2)
    mask_bg1 = np.all(rgb == bg1, axis=2)
    arr[mask_bg0 | mask_bg1, 3] = 0

    Image.fromarray(arr).save(skel_path)
    log.info("Saved skeleton: %s", skel_path)
    return skel_path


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
        src = Image.open(clean_frame)
        # Skip crop if source is already the target size (600x470)
        if src.size == (600, 470):
            log.info("Source already 600x470, skipping crop")
            shutil.copy2(clean_frame, clean_dest)
        else:
            r = subprocess.run(
                ["magick", str(clean_frame), "-crop", CROP_GEOMETRY, "+repage", str(clean_dest)],
                capture_output=True, timeout=30,
            )
            if r.returncode != 0:
                raise RuntimeError(f"Failed to crop: {r.stderr.decode()}")
        src.close()
    else:
        shutil.copy2(clean_frame, clean_dest)

    img = Image.open(clean_dest).convert("RGB")
    dark_img, lut = _build_and_apply_lut(img)
    dark_img.save(dark_dest)

    log.info("Saved clean basemap: %s", clean_dest)
    log.info("Saved dark basemap: %s  (%d colors mapped)", dark_dest, len(lut))

    generate_skeleton(station, dirs)
    return dark_dest
