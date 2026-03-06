"""CLI entry point for the MRMS ingest pipeline."""

import argparse
import logging
import shutil
import sys
import time
from pathlib import Path

from config import DEFAULT_ZOOM, POLL_INTERVAL, WINDOW_SIZE, ZOOM_LEVELS, make_dirs


def _require_bins(*names):
    missing = [name for name in names if not shutil.which(name)]
    if missing:
        raise RuntimeError(f"Missing required command(s): {', '.join(missing)}")


def _parse_zooms(zoom_arg):
    """Parse --zoom argument into a list of zoom level names."""
    if zoom_arg is None or zoom_arg == "all":
        return list(ZOOM_LEVELS.keys())
    names = [z.strip() for z in zoom_arg.split(",")]
    for name in names:
        if name not in ZOOM_LEVELS:
            raise ValueError(
                f"Unknown zoom level '{name}'. Available: {', '.join(ZOOM_LEVELS)}"
            )
    return names


def _run_cycle(dirs, fetch_count):
    from assemble import assemble_all_gifs, archive_all_daily
    from fetch import fetch_latest, frame_name
    from process import compose_all_frames, extract_all_weather

    fetched = fetch_latest(dirs, count=fetch_count)
    fetched_gribs = [grib_path for _, grib_path in fetched]
    extracted = extract_all_weather(dirs, grib_paths=fetched_gribs)

    compose_candidates = set(extracted)
    for dt, _ in fetched:
        fname = frame_name(dt)
        for zoom_name in dirs["zoom_levels"]:
            weather_path = dirs[f"weather_{zoom_name}"] / fname
            if weather_path.exists():
                compose_candidates.add(weather_path)

    composed = compose_all_frames(dirs, weather_paths=compose_candidates)
    gifs = assemble_all_gifs(dirs)
    archived = archive_all_daily(dirs)
    return fetched, extracted, composed, gifs, archived


def _latest_grib(dirs):
    gribs = sorted(dirs["grib"].glob("*.grib2"))
    return gribs[-1] if gribs else None


def _clear_dir_contents(path):
    """Remove all files/subdirs directly under path; keep path itself."""
    removed = 0
    if not path.exists():
        return removed

    for child in path.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink(missing_ok=True)
        removed += 1
    return removed


def _clear_runtime_data(dirs, clear_basemap=False):
    """Clear transient pipeline data while preserving archive outputs."""
    removed = {
        "output": _clear_dir_contents(dirs["output"]),
        "grib": _clear_dir_contents(dirs["grib"]),
        "tmp": _clear_dir_contents(dirs["tmp"]),
        "frames": 0,
        "basemap": 0,
    }

    for zoom_name in dirs["zoom_levels"]:
        removed["frames"] += _clear_dir_contents(dirs[f"frames_{zoom_name}"])
        if clear_basemap:
            basemap_dir = dirs[f"basemap_{zoom_name}"]
            for name in ("dark_basemap.png", "skeleton.png"):
                path = basemap_dir / name
                if path.exists():
                    path.unlink()
                    removed["basemap"] += 1
    return removed


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nws-radar",
        description="MRMS radar ingest and Gruvbox compositing pipeline",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-d", "--data-dir", default=".")
    parser.add_argument(
        "--clear",
        action="store_true",
        help=(
            "Clear transient data under output/ and work/ (grib/tmp/frames) "
            "before running; archive/ is preserved."
        ),
    )
    parser.add_argument(
        "--clear-basemap",
        action="store_true",
        help=(
            "Used with --clear: also remove work/{zoom}/dark_basemap.png and "
            "work/{zoom}/skeleton.png."
        ),
    )
    parser.add_argument(
        "-z",
        "--zoom",
        default="all",
        help=(
            f"Zoom level(s): comma-separated or 'all'. "
            f"Available: {', '.join(ZOOM_LEVELS)}"
        ),
    )

    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser(
        "run", help="One-shot cycle: fetch, process, compose, assemble"
    )
    p_run.add_argument(
        "--count",
        type=int,
        default=WINDOW_SIZE,
        help=f"Number of latest GRIB files to fetch (default: {WINDOW_SIZE})",
    )

    sub.add_parser("generate-basemap", help="Render cartopy basemap and skeleton")

    p_proj = sub.add_parser(
        "test-projwin",
        help="Fetch/render one weather overlay to calibrate bbox/projwin",
    )
    p_proj.add_argument("--grib", help="Optional local .grib2 path to render")

    p_fetch = sub.add_parser("fetch", help="Download latest GRIB files only")
    p_fetch.add_argument(
        "--count", type=int, default=1, help="Number of files to fetch"
    )

    p_daemon = sub.add_parser("daemon", help="Run continuous ingest loop")
    p_daemon.add_argument(
        "--interval",
        type=int,
        default=POLL_INTERVAL,
        help=f"Polling interval seconds (default: {POLL_INTERVAL})",
    )
    p_daemon.add_argument(
        "--count", type=int, default=1, help="Files to fetch per cycle"
    )

    p_preview = sub.add_parser(
        "preview-loop",
        help="Play a self-updating loop in mpv",
    )
    p_preview.add_argument(
        "--format",
        choices=["gif", "mp4"],
        default="gif",
        help="Loop format under output/{zoom}/MRMS_loop.<format> (default: gif)",
    )
    p_preview.add_argument(
        "--file",
        help="Optional explicit media path to watch instead of output/{zoom}/MRMS_loop.<format>",
    )
    p_preview.add_argument(
        "--check-interval",
        type=float,
        default=1.0,
        help="File change polling interval in seconds (default: 1.0)",
    )
    p_preview.add_argument(
        "--player",
        default="mpv",
        help="Media player executable with mpv JSON IPC support (default: mpv)",
    )

    args = parser.parse_args(argv)
    command = args.command or "run"
    run_count = max(1, getattr(args, "count", WINDOW_SIZE))

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-5s %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        zoom_levels = _parse_zooms(args.zoom)
    except ValueError as exc:
        logging.error(str(exc))
        return 1
    if args.clear_basemap and not args.clear:
        logging.error("--clear-basemap requires --clear")
        return 1

    dirs = make_dirs(args.data_dir, zoom_levels=zoom_levels)
    if args.clear:
        removed = _clear_runtime_data(dirs, clear_basemap=args.clear_basemap)
        logging.info(
            "cleared data: output=%d grib=%d tmp=%d frames=%d basemap=%d (archive kept)",
            removed["output"],
            removed["grib"],
            removed["tmp"],
            removed["frames"],
            removed["basemap"],
        )

    try:
        if command == "generate-basemap":
            from basemap import generate_all_basemaps

            results = generate_all_basemaps(dirs)
            for zoom_name, basemap_path, skeleton_path in results:
                print(f"[{zoom_name}] Basemap: {basemap_path}")
                print(f"[{zoom_name}] Skeleton: {skeleton_path}")
            return 0

        if command == "fetch":
            _require_bins("aws")
            from fetch import fetch_latest

            fetched = fetch_latest(dirs, count=run_count)
            print(f"Fetched {len(fetched)} GRIB file(s)")
            return 0

        if command == "test-projwin":
            _require_bins("aws", "gdal_translate", "gdaldem")
            from fetch import fetch_latest
            from process import render_weather_overlay

            grib_path = Path(args.grib) if args.grib else None
            if grib_path is None:
                fetched = fetch_latest(dirs, count=1)
                if fetched:
                    _, grib_path = fetched[-1]
                else:
                    grib_path = _latest_grib(dirs)

            if grib_path is None or not grib_path.exists():
                raise FileNotFoundError("No grib file available for test-projwin")

            for zoom_name in zoom_levels:
                out_path = render_weather_overlay(grib_path, dirs, zoom_name)
                print(f"[{zoom_name}] Weather overlay: {out_path}")
            return 0

        if command == "daemon":
            _require_bins("aws", "gdal_translate", "gdaldem", "magick")
            interval = max(10, args.interval)
            while True:
                fetched, extracted, composed, gifs, archived = _run_cycle(
                    dirs, fetch_count=run_count
                )
                logging.info(
                    "cycle: fetched=%d extracted=%d composed=%d gifs=%d archived=%d",
                    len(fetched),
                    len(extracted),
                    len(composed),
                    len(gifs),
                    len(archived),
                )
                time.sleep(interval)

        if command == "preview-loop":
            _require_bins(args.player)
            from preview import run_live_loop

            if args.file:
                media_path = Path(args.file)
            else:
                if len(zoom_levels) != 1:
                    logging.error(
                        "preview-loop requires exactly one zoom via -z unless --file is used"
                    )
                    return 1
                zoom_name = zoom_levels[0] if zoom_levels else DEFAULT_ZOOM
                media_path = dirs[f"gif_{zoom_name}"] / f"MRMS_loop.{args.format}"

            run_live_loop(
                media_path=media_path,
                player=args.player,
                check_interval=max(0.2, args.check_interval),
            )
            return 0

        # default: run
        _require_bins("aws", "gdal_translate", "gdaldem", "magick")
        fetched, extracted, composed, gifs, archived = _run_cycle(
            dirs, fetch_count=run_count
        )
        print(f"Fetched: {len(fetched)}")
        print(f"Weather extracted: {len(extracted)}")
        print(f"Frames composed: {len(composed)}")
        print(f"GIFs assembled: {len(gifs)}")
        print(f"Days archived: {len(archived)}")
        for zoom_name, gif_path in gifs:
            print(f"[{zoom_name}] {gif_path}")
        return 0
    except KeyboardInterrupt:
        logging.info("Interrupted")
        return 130
    except Exception as exc:
        logging.error(str(exc))
        logging.debug("Detailed failure", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
