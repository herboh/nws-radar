"""Phase 2: 3-layer composite pipeline.

Each output frame = three layers stacked:
  3. Skeleton  (top)    — text, roads, county lines (RGBA, transparent bg)
  2. Weather   (middle) — radar echoes from raw frame (RGBA, transparent bg)
  1. Dark base (bottom) — full dark basemap, opaque
"""

import io
import logging

import numpy as np
from PIL import Image

from config import GRUVBOX_WEATHER, NWS_BG_WATER, NWS_BG_WHITE
from fetch import _atomic_write

log = logging.getLogger(__name__)

# Pre-compute weather palette as float array for distance calc
_PALETTE = np.array(GRUVBOX_WEATHER, dtype=float)


def _extract_weather(raw_path):
    """Load raw NWS frame, make background pixels transparent.

    White bg (254,254,254) and water bg pixels become transparent.
    Everything else (weather echoes, text, roads) stays opaque.
    """
    img = Image.open(raw_path).convert("RGBA")
    arr = np.array(img)
    rgb = arr[:, :, :3]

    # Exact match for white background
    white = np.array(NWS_BG_WHITE, dtype=np.uint8)
    mask = np.all(rgb == white, axis=2)

    # Tolerance match for water background (handles 1-unit drift)
    for water_color in NWS_BG_WATER:
        wc = np.array(water_color, dtype=np.int16)
        diff = np.abs(rgb.astype(np.int16) - wc)
        mask |= np.all(diff <= 2, axis=2)

    arr[mask, 3] = 0
    return Image.fromarray(arr)


def _remap_weather(weather_rgba):
    """Remap opaque weather pixel colors to nearest Gruvbox palette entry.

    Transparent pixels are left unchanged. Uses Euclidean distance in RGB.
    """
    arr = np.array(weather_rgba)
    alpha = arr[:, :, 3]
    rgb = arr[:, :, :3]

    opaque = alpha > 0
    if not opaque.any():
        return weather_rgba

    opaque_pixels = rgb[opaque].astype(float)

    # Find unique opaque colors for efficient LUT
    flat = opaque_pixels.reshape(-1, 3)
    unique = np.unique(flat.astype(np.uint8), axis=0)
    log.info("Remapping %d unique weather colors", len(unique))

    # Build LUT: for each unique color, find nearest palette entry
    lut = {}
    for u in unique:
        key = (int(u[0]), int(u[1]), int(u[2]))
        dists = np.sum((_PALETTE - u.astype(float)) ** 2, axis=1)
        nearest = _PALETTE[np.argmin(dists)].astype(np.uint8)
        lut[key] = (int(nearest[0]), int(nearest[1]), int(nearest[2]))

    # Apply via vectorized integer key lookup
    opaque_flat = rgb[opaque]
    keys = (opaque_flat[:, 0].astype(np.int32) * 65536
            + opaque_flat[:, 1].astype(np.int32) * 256
            + opaque_flat[:, 2].astype(np.int32))
    max_key = int(keys.max()) if len(keys) > 0 else 0
    lookup = np.zeros((max_key + 1, 3), dtype=np.uint8)
    for k_rgb, v_rgb in lut.items():
        idx = k_rgb[0] * 65536 + k_rgb[1] * 256 + k_rgb[2]
        if idx <= max_key:
            lookup[idx] = v_rgb

    rgb[opaque] = lookup[keys]
    arr[:, :, :3] = rgb
    return Image.fromarray(arr)


def _composite_frame(raw_path, dark_basemap, skeleton, output_path):
    """Build one output frame via 3-layer composite."""
    weather = _extract_weather(raw_path)
    weather = _remap_weather(weather)

    base = dark_basemap.copy()
    base.paste(weather, mask=weather.split()[3])
    base.paste(skeleton, mask=skeleton.split()[3])

    buf = io.BytesIO()
    base.save(buf, format="PNG")
    _atomic_write(buf.getvalue(), output_path)
    return True


def process_frames(station, dirs):
    """Process raw frames that don't yet have output counterparts."""
    station = station.upper()
    dark_path = dirs["work"] / f"{station}_dark_basemap.png"
    skel_path = dirs["work"] / f"{station}_skeleton.png"

    if not dark_path.exists() or not skel_path.exists():
        raise FileNotFoundError(
            "Basemap/skeleton not found. Run 'restyle-basemap' first."
        )

    dark_basemap = Image.open(dark_path).convert("RGBA")
    skeleton = Image.open(skel_path).convert("RGBA")

    raw_frames = sorted(dirs["raw"].glob(f"{station}_*.png"))
    new = []
    for raw in raw_frames:
        out = dirs["output_frames"] / raw.name
        if out.exists():
            continue
        try:
            if _composite_frame(raw, dark_basemap, skeleton, out):
                log.info("Processed %s", raw.name)
                new.append(raw.name)
        except Exception:
            log.warning("Skipped %s", raw.name, exc_info=True)

    log.info("Processed %d new frames", len(new))
    return new
