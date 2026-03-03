"""CLI entry point for nws-radar."""

import argparse
import logging
import shutil
import sys

from config import DEFAULT_STATION, make_dirs


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nws-radar",
        description="NWS weather radar → Gruvbox dark-theme looping GIF",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-s", "--station", default=DEFAULT_STATION)
    parser.add_argument("-d", "--data-dir", default=".")

    sub = parser.add_subparsers(dest="command")
    p_restyle = sub.add_parser("restyle-basemap", help="Restyle a clean-sky frame")
    p_restyle.add_argument("frame", help="Path to clean-sky NWS radar frame")
    p_restyle.add_argument("--no-crop", action="store_true")
    sub.add_parser("fetch", help="Download new frames only")

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-5s %(message)s",
        datefmt="%H:%M:%S",
    )

    if not shutil.which("magick"):
        logging.error("ImageMagick 7 not found on PATH")
        return 1

    dirs = make_dirs(args.data_dir)

    if args.command == "restyle-basemap":
        from basemap import restyle_basemap
        result = restyle_basemap(args.frame, args.station, dirs, crop=not args.no_crop)
        print(f"Dark basemap: {result}")
    elif args.command == "fetch":
        from fetch import fetch_frames
        new = fetch_frames(args.station, dirs)
        print(f"Downloaded {len(new)} new frames")
    else:
        from fetch import fetch_frames
        from process import process_frames
        from assemble import assemble_gif
        fetch_frames(args.station, dirs)
        process_frames(args.station, dirs)
        result = assemble_gif(args.station, dirs)
        if result:
            print(f"Output: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
