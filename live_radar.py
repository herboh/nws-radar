"""Local, time-indexed NOAA reflectivity loops. Runtime dependency: Pillow."""
import argparse
import fcntl
import hashlib
import io
import json
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFont

from radar_views import CENTRAL, KRAX, MOSAIC, STATION, VIEWS
from util import atomic_write

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "radar_assets"
SIZE = (640, 564)
COUNT = 10
EASTERN = ZoneInfo("America/New_York")


def request(product, **params):
    url = product.url + "?" + urlencode({"service": "WMS", **params})
    with urlopen(Request(url, headers={"User-Agent": "nws-radar/1.0"}), timeout=25) as response:
        if response.headers.get("Warning"):
            raise ValueError(response.headers["Warning"])
        return response.read()


def observations(xml, product):
    """Use only the reflectivity layer's explicit UTC instants."""
    for layer in ET.fromstring(xml).iterfind(".//{*}Layer"):
        if layer.findtext("{*}Name") == product.layer:
            values = layer.findtext("{*}Dimension[@name='time']") or ""
            times = {datetime.fromisoformat(t.strip().replace("Z", "+00:00"))
                     for t in values.split(",") if t.strip()}
            if times and all(t.tzinfo for t in times):
                return sorted(t.astimezone(timezone.utc) for t in times)
    raise ValueError(f"NOAA returned no timestamped {product.layer} observations")


def fetch_scan(t, view):
    return request(view.product, version="1.1.1", request="GetMap", layers=view.product.layer, styles="",
                   srs="EPSG:4326", bbox=",".join(map(str, view.bounds)), width=SIZE[0],
                   height=SIZE[1], format="image/png", transparent="true", time=t.strftime("%Y-%m-%dT%H:%M:%SZ"))


def overlay(data):
    with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
        if image.size != SIZE or ("A" not in image.getbands() and "transparency" not in image.info):
            raise ValueError("NOAA returned an unexpected radar raster")
        return image.convert("RGBA")


def project(lon, lat, view):
    west, south, east, north = view.bounds
    return ((lon - west) * SIZE[0] / (east - west), (north - lat) * SIZE[1] / (north - south))


@lru_cache(maxsize=12)
def font(size, bold=False):
    face = "Bold" if bold else "Regular"
    try:
        return ImageFont.truetype(f"NotoSans-{face}.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def basemap(colors, view):
    base = Image.new("RGB", SIZE, colors["land"])
    draw = ImageDraw.Draw(base)
    geography = json.loads((ASSETS / view.geography).read_bytes())
    for layer in ("lakes", "roads", "shore", "states"):
        for line in geography[layer]:
            draw.line([project(*point, view) for point in line], fill=colors[layer])
    return base


def echo_style(image, colors):
    saturation = float(colors.get("echo_saturation", 1.0))
    if not 0 < saturation <= 1:
        raise ValueError("echo_saturation must be greater than zero and at most one")
    return image if saturation == 1 else ImageEnhance.Color(image).enhance(saturation)


def gif_palette(legend, colors):
    """Reserve colors for the complete echo scale, even on a clear day."""
    ramp = legend.convert("RGB").quantize(colors=192).getpalette()[:192 * 3]
    ui = [ImageColor.getrgb(colors[key]) for key in (
        "land", "roads", "states", "shore", "lakes", "panel", "text", "secondary", "accent"
    )]
    panel = ImageColor.getrgb(colors["panel"])
    # Antialiased glyphs need intermediate shades between the panel and the ink.
    for key in ("text", "secondary", "accent"):
        ink = ImageColor.getrgb(colors[key])
        for step in range(1, 16):
            ui.append(tuple(round(a + (b - a) * step / 16) for a, b in zip(panel, ink)))
    palette = Image.new("P", (1, 1))
    palette.putpalette(ramp + [channel for rgb in ui for channel in rgb])
    return palette


def frame(base, rain, t, index, count, colors, view, legend):
    width, height = SIZE
    map_image = base.copy()
    map_image.paste(echo_style(rain, colors), mask=rain.getchannel("A"))
    draw = ImageDraw.Draw(map_image)
    label = font(12, True)
    for name, lon, lat in view.cities:
        x, y = project(lon, lat, view)
        if 0 <= y < height:
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=colors["text"], outline=colors["panel"])
            align_left = x + 6 + draw.textlength(name, font=label) < width
            draw.text((x + 5 if align_left else x - 5, y - 1), name, font=label,
                      anchor="lm" if align_left else "rm", fill=colors["text"],
                      stroke_width=2, stroke_fill=colors["panel"])
    canvas = Image.new("RGB", (width, height + 108), colors["panel"])
    canvas.paste(map_image, (0, 62))
    draw = ImageDraw.Draw(canvas)
    draw.text((16, 8), f"{view.product.label}   /   BASE REFLECTIVITY", font=font(11, True), fill=colors["accent"])
    draw.text((15, 25), view.title, font=font(22, True), fill=colors["text"])
    local = t.astimezone(EASTERN)
    draw.text((width - 16, 12), local.strftime("%b %d, %Y"), font=font(12),
              anchor="rt", fill=colors["secondary"])
    draw.text((width - 16, 32), local.strftime("%H:%M:%S %Z"), font=font(16, True),
              anchor="rt", fill=colors["text"])
    canvas.paste(legend, (16, height + 72), legend)
    draw.text((527, height + 76), "dBZ", font=font(13), fill=colors["secondary"])
    draw.text((width - 16, height + 76), f"{index + 1} / {count}", anchor="ra", font=font(13),
              fill=colors["text"])
    return canvas


def refresh(dest, theme, archive=False, view=CENTRAL, listings=None):
    # Lock covers discovery, publication and pruning, including manual refreshes.
    dest.mkdir(parents=True, exist_ok=True)
    with (dest / ".refresh.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return update(dest, theme, archive, view, listings if listings is not None else {})


def update(dest, theme, archive, view, listings):
    # A rotating capabilities URL bounds stale responses from intermediary caches.
    now = datetime.now(timezone.utc)
    product = view.product
    if product not in listings:
        xml = request(product, version="1.3.0", request="GetCapabilities",
                      poll=int(now.timestamp()) // 120)
        available = observations(xml, product)
        if product == MOSAIC:
            # Stable UTC buckets retain roughly an hour even at the mosaic's 2-min cadence.
            buckets = {int(t.timestamp()) // 360: t for t in available}
            available = list(buckets.values())
        listings[product] = available[-COUNT:]
    times = listings[product]
    if times[-1] < now - timedelta(minutes=30) or times[-1] > now + timedelta(minutes=2):
        raise ValueError(f"source outside freshness window: {times[-1].isoformat()}")
    stamps = [t.isoformat() for t in times]
    digest = hashlib.sha256()
    for path in (theme, ASSETS / view.geography, ASSETS / "noaa-legend.png", Path(__file__)):
        digest.update(path.read_bytes())
    digest.update(repr(view).encode())
    edition = {"times": stamps, "style": digest.hexdigest(), "layer": product.layer}
    gif = dest / "radar.gif"
    state = {}
    if gif.exists():
        try:
            with Image.open(gif, formats=["GIF"]) as old:
                state = json.loads(old.info["comment"])
            last_published = datetime.fromisoformat(state["times"][-1])
        except (OSError, KeyError, ValueError, TypeError, IndexError):
            # Reconstruct a damaged/replaced output from the source observations.
            state = {}
        else:
            if state.get("layer", KRAX.layer) == product.layer and last_published > times[-1]:
                raise ValueError("source moved backwards; preserving the published loop")

    cache = dest / "scans"
    if product != KRAX:
        cache /= product.layer
    cache.mkdir(parents=True, exist_ok=True)
    if state == edition and not archive:
        publish_page(dest, stamps[-1], view)
        return f"{len(times)} scans through {stamps[-1]} (unchanged)"
    keep = set()
    layers = []
    for t in times:
        name = t.strftime("%Y%m%dT%H%M%SZ.png")
        path = cache / name
        keep.add(path)
        try:
            data = path.read_bytes()
            image = overlay(data)
        except (OSError, ValueError):
            data = fetch_scan(t, view)
            image = overlay(data)
            atomic_write(data, path)
        if archive:
            copy = archive_root(dest, product) / name[:8] / name
            if not copy.exists():
                atomic_write(data, copy)
        layers.append(image)
    if edition != state:
        write_loop(gif, theme, times, layers, edition, view)
    publish_page(dest, stamps[-1], view)
    for old in cache.glob("????????T??????Z.png"):
        if old not in keep:
            old.unlink()
    return f"{len(times)} scans through {stamps[-1]} ({'unchanged' if state == edition else 'published'})"


def write_loop(path, theme, times, layers, metadata, view):
    colors = json.loads(theme.read_bytes())
    base = basemap(colors, view)
    with Image.open(ASSETS / "noaa-legend.png") as source:
        legend = echo_style(source.convert("RGBA"), colors)
    palette = gif_palette(legend, colors)
    frames = []
    for i, (image, t) in enumerate(zip(layers, times)):
        rgb = frame(base, image, t, i, len(times), colors, view, legend)
        frames.append(rgb.quantize(palette=palette, dither=Image.Dither.NONE))
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:],
                   duration=[420] * (len(times) - 1) + [1400], loop=0, optimize=False,
                   comment=json.dumps(metadata).encode())
    atomic_write(buf.getvalue(), path)


def archive_root(dest, product):
    root = dest / "archive"
    return root if product == KRAX else root / product.layer


def replay(dest, theme, day, view=CENTRAL):
    # One actual observation per quarter hour bounds a full day to 96 frames.
    folder = archive_root(dest, view.product) / day.strftime("%Y%m%d")
    legacy = dest / "archive" / day.strftime("%Y%m%d")
    if view == CENTRAL and not folder.exists() and legacy.is_dir():
        view, folder = STATION, legacy
    selected = {}
    for path in sorted(folder.glob("????????T??????Z.png")):
        t = datetime.strptime(path.stem, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        selected[(t.hour, t.minute // 15)] = (t, path)
    if not selected:
        raise ValueError(f"No archived {view.product.label} scans for {day}")
    times, files = zip(*selected.values())
    gif = folder.with_suffix(".gif")
    write_loop(gif, theme, times, (overlay(p.read_bytes()) for p in files),
               {"times": [t.isoformat() for t in times], "layer": view.product.layer}, view)
    return f"{len(times)} observed intervals in {gif}"


def publish_page(dest, observed, view):
    html = (ASSETS / "widget.html").read_text().replace("__OBSERVED__", observed)
    html = html.replace("__TITLE__", view.title).replace("__PRODUCT__", view.product.label)
    page = dest / "index.html"
    if not page.exists() or page.read_text() != html:
        atomic_write(html.encode(), page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output/live")
    parser.add_argument("--theme", type=Path, default=ASSETS / "theme.json")
    parser.add_argument("--archive", action="store_true", help="retain timestamped NOAA overlays by UTC day")
    parser.add_argument("--replay", type=date.fromisoformat, metavar="YYYY-MM-DD",
                        help="render a sampled UTC day from the local archive")
    parser.add_argument("--view", choices=[*VIEWS, "krax", "all"], default="central",
                        help="all refreshes the three dashboard views; krax shows single-station detail")
    args = parser.parse_args()
    selected = VIEWS if args.view == "all" else {
        args.view: STATION if args.view == "krax" else VIEWS[args.view]
    }
    listings = {}
    failed = False
    for name, view in selected.items():
        dest = args.output if name == "central" else args.output / name
        try:
            if args.replay:
                message = replay(dest, args.theme, args.replay, view)
            else:
                message = refresh(dest, args.theme, args.archive, view, listings)
            print(f"{name}: {message}", flush=True)
        except Exception as exc:
            failed = True
            print(f"{name}: {exc}", file=sys.stderr)
    sys.exit(int(failed))
