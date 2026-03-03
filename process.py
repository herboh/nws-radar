"""Phase 2: Process raw frames through the color LUT pipeline.

Each raw NWS frame is restyled in-place: basemap colors are remapped
to Gruvbox dark mode while weather echo colors pass through unchanged.
No diff/mask/composite needed — color classification handles everything.
"""

import io
import logging
from pathlib import Path

from PIL import Image

from basemap import apply_lut
from fetch import _atomic_write

log = logging.getLogger(__name__)


def _process_frame(raw_path, output_path):
    """Restyle a single raw frame via weather-aware LUT."""
    output_path = Path(output_path)
    img = Image.open(raw_path).convert("RGB")
    out = apply_lut(img, weather_aware=True)

    buf = io.BytesIO()
    out.save(buf, format="PNG")
    _atomic_write(buf.getvalue(), output_path)
    return True


def process_frames(station, dirs):
    """Process raw frames that don't yet have output counterparts."""
    station = station.upper()

    raw_frames = sorted(dirs["raw"].glob(f"{station}_*.png"))
    new = []
    for raw in raw_frames:
        out = dirs["output_frames"] / raw.name
        if out.exists():
            continue
        try:
            if _process_frame(raw, out):
                log.info("Processed %s", raw.name)
                new.append(raw.name)
        except Exception:
            log.warning("Skipped %s", raw.name, exc_info=True)

    log.info("Processed %d new frames", len(new))
    return new
