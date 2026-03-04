# CLAUDE.md

## Project Summary

`nws-radar` now ingests MRMS radar data directly from public AWS S3 (`noaa-mrms-pds`) instead of scraping NWS rendered GIFs.

Pipeline:

1. Fetch latest MRMS `.grib2.gz` files from S3.
2. Decompress to `.grib2`.
3. Crop with `gdal_translate` using MRMS-native 0-360 longitude bounds.
4. Colorize with `gdaldem color-relief` using `gruvbox.clr`.
5. Composite weather over generated basemap + skeleton overlays.
6. Build rolling loop GIF and UTC daily archive GIFs.

## Runtime Requirements

- Python 3.10+
- `aws` CLI
- GDAL CLI tools: `gdal_translate`, `gdaldem`
- ImageMagick 7: `magick`
- Python package: `Pillow`
- For basemap generation only:
  - `cartopy`
  - `matplotlib`
  - `shapely`

## Quick Start

From repo root:

```bash
python main.py --help
```

Generate basemap artifacts once:

```bash
python main.py -d . generate-basemap
```

Render one weather-only overlay for bbox calibration:

```bash
python main.py -d . test-projwin
```

Run one full ingest cycle:

```bash
python main.py -d . -v run
```

Run continuously:

```bash
python main.py -d . daemon
```

Important: global flags (`-d`, `-v`) must come before the subcommand.

## CLI Commands

- `run`: one-shot fetch -> process -> assemble -> archive
- `generate-basemap`: render `work/dark_basemap.png` + `work/skeleton.png`
- `test-projwin`: generate `work/projwin_test_weather.png` for calibration
- `fetch`: download only latest GRIB files
- `daemon`: run loop every `POLL_INTERVAL` seconds (default `120`)

## Directory Layout

Within `--data-dir` (default `.`):

- `work/grib/`: downloaded GRIB2 files
- `work/tmp/`: temporary processing files
- `work/dark_basemap.png`: themed geographic basemap
- `work/skeleton.png`: transparent map-feature overlay
- `work/projwin_test_weather.png`: bbox/projwin test output
- `output/frames/`: processed frame PNGs (`MRMS_YYYY-MM-DD-HHMMSS.png`)
- `output/MRMS_loop.gif`: rolling loop GIF (latest `WINDOW_SIZE`, default `30`)
- `archive/YYYY/MM/DD.gif`: daily UTC archive GIFs

## Code Map

- `main.py`: CLI, orchestration, daemon loop
- `config.py`: constants (S3 paths, bbox, dimensions, timing)
- `fetch.py`: S3 listing/download/decompress logic
- `process.py`: GDAL crop/colorize + PIL composite
- `basemap.py`: cartopy rendering + skeleton generation
- `assemble.py`: rolling GIF + daily archive logic
- `util.py`: shared atomic write helper
- `gruvbox.clr`: GDAL color-relief table (`nv` transparent nodata rule)

## Key Configuration Knobs

Edit `config.py`:

- `S3_BUCKET`, `S3_PREFIX`: MRMS product source
- `BBOX` and `BBOX_360`: geographic crop bounds
- `FRAME_W`, `FRAME_H`: target output dimensions
- `WINDOW_SIZE`: loop frame count
- `POLL_INTERVAL`: daemon cycle interval
- `MRMS_NODATA`: nodata marker applied in GDAL crop

## Development Notes

- Keep frame naming stable: `MRMS_YYYY-MM-DD-HHMMSS.png` (UTC).
- Keep MRMS cropping in 0-360 longitude (`BBOX_360`), not -180 to 180.
- Use atomic writes (`util.atomic_write`) for generated artifacts.
- `fetch_latest()` is intentionally idempotent: existing output frame names are skipped.
- Basemap/skeleton are required before `process_frames()` succeeds.

## Troubleshooting

- `generate-basemap requires cartopy, matplotlib, and shapely`:
  install those packages in your environment.
- `Could not connect to the endpoint URL` from `aws s3`:
  transient network/DNS or restricted network environment.
- Empty loop GIF:
  check for frames under `output/frames/` and ensure basemap exists.
