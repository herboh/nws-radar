"""CLI entry point for nws-radar."""

from __future__ import annotations

import argparse
import logging
import sys

from assemble import assemble_gif
from basemap import restyle_basemap
from config import DEFAULT_STATION, make_dirs
from fetch import fetch_frames
from process import process_frames

__version__ = "0.1.0"


def _setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-5s %(message)s",
        datefmt="%H:%M:%S",
    )


def _cmd_run(args: argparse.Namespace) -> int:
    """One-shot: fetch → process → assemble."""
    dirs = make_dirs(args.data_dir)
    dirs.ensure()

    fetch_frames(args.station, dirs)
    process_frames(args.station, dirs)
    result = assemble_gif(args.station, dirs)

    if result:
        print(f"Output: {result}")
    return 0


def _cmd_restyle(args: argparse.Namespace) -> int:
    """One-time basemap restyle."""
    dirs = make_dirs(args.data_dir)
    result = restyle_basemap(
        args.frame,
        args.station,
        dirs,
        crop=not args.no_crop,
    )
    print(f"Dark basemap: {result}")
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    """Fetch only — download new frames."""
    dirs = make_dirs(args.data_dir)
    new = fetch_frames(args.station, dirs)
    print(f"Downloaded {len(new)} new frames")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nws-radar",
        description="NWS weather radar → Gruvbox dark-theme looping GIF",
    )
    parser.add_argument("-V", "--version", action="version", version=__version__)
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument(
        "-s", "--station",
        default=DEFAULT_STATION,
        help=f"Radar station ID (default: {DEFAULT_STATION})",
    )
    parser.add_argument(
        "-d", "--data-dir",
        default=".",
        help="Base directory for work/output (default: current directory)",
    )

    sub = parser.add_subparsers(dest="command")

    # restyle-basemap
    p_restyle = sub.add_parser(
        "restyle-basemap",
        help="Restyle a clean-sky frame into a dark basemap",
    )
    p_restyle.add_argument("frame", help="Path to a clean-sky NWS radar frame")
    p_restyle.add_argument(
        "--no-crop", action="store_true",
        help="Skip cropping (frame is already the right size)",
    )

    # fetch
    sub.add_parser("fetch", help="Download new frames only")

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)

    # Check for magick
    import shutil
    if not shutil.which("magick"):
        logging.error("ImageMagick 7 not found. Install it and ensure 'magick' is on PATH.")
        return 1

    if args.command == "restyle-basemap":
        return _cmd_restyle(args)
    elif args.command == "fetch":
        return _cmd_fetch(args)
    else:
        # Default: one-shot run
        return _cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
