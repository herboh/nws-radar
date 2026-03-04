"""CLI entry point for the MRMS ingest pipeline."""

import argparse
import logging
import shutil
import sys
import time
from pathlib import Path

from config import POLL_INTERVAL, WINDOW_SIZE, make_dirs


def _require_bins(*names):
    missing = [name for name in names if not shutil.which(name)]
    if missing:
        raise RuntimeError(f"Missing required command(s): {', '.join(missing)}")


def _run_cycle(dirs, fetch_count):
    from assemble import archive_daily, assemble_gif
    from fetch import fetch_latest
    from process import process_frames

    fetched = fetch_latest(dirs, count=fetch_count)
    processed = process_frames(dirs)
    loop_path = assemble_gif(dirs)
    archived = archive_daily(dirs)
    return fetched, processed, loop_path, archived


def _latest_grib(dirs):
    gribs = sorted(dirs["grib"].glob("*.grib2"))
    return gribs[-1] if gribs else None


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nws-radar",
        description="MRMS radar ingest and Gruvbox compositing pipeline",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-d", "--data-dir", default=".")

    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="One-shot cycle: fetch, process, assemble")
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
    p_fetch.add_argument("--count", type=int, default=1, help="Number of files to fetch")

    p_daemon = sub.add_parser("daemon", help="Run continuous ingest loop")
    p_daemon.add_argument(
        "--interval",
        type=int,
        default=POLL_INTERVAL,
        help=f"Polling interval seconds (default: {POLL_INTERVAL})",
    )
    p_daemon.add_argument("--count", type=int, default=1, help="Files to fetch per cycle")

    args = parser.parse_args(argv)
    command = args.command or "run"
    run_count = max(1, getattr(args, "count", WINDOW_SIZE))

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-5s %(message)s",
        datefmt="%H:%M:%S",
    )
    dirs = make_dirs(args.data_dir)

    try:
        if command == "generate-basemap":
            from basemap import generate_basemap, generate_skeleton

            basemap_path = generate_basemap(dirs)
            skeleton_path = generate_skeleton(dirs)
            print(f"Basemap: {basemap_path}")
            print(f"Skeleton: {skeleton_path}")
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

            out_path = render_weather_overlay(grib_path, dirs)
            print(f"Weather overlay: {out_path}")
            return 0

        if command == "daemon":
            _require_bins("aws", "gdal_translate", "gdaldem", "magick")
            interval = max(10, args.interval)
            while True:
                fetched, processed, loop_path, archived = _run_cycle(
                    dirs, fetch_count=run_count
                )
                logging.info(
                    "cycle complete: fetched=%d processed=%d archived=%d loop=%s",
                    len(fetched),
                    len(processed),
                    len(archived),
                    loop_path.name if loop_path else "none",
                )
                time.sleep(interval)

        # default: run
        _require_bins("aws", "gdal_translate", "gdaldem", "magick")
        fetched, processed, loop_path, archived = _run_cycle(
            dirs, fetch_count=run_count
        )
        print(f"Fetched: {len(fetched)}")
        print(f"Processed: {len(processed)}")
        print(f"Archived days: {len(archived)}")
        if loop_path:
            print(f"Output: {loop_path}")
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
