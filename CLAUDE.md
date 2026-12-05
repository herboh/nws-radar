# CLAUDE.md

The deployed NOAA radar widgets use `live_radar.py`. See [README.md](README.md) for usage and verification. The notes below cover the multi-zoom MRMS pipeline.

## MRMS project summary

`nws-radar` ingests MRMS radar data from public AWS S3 (`noaa-mrms-pds`) and renders Gruvbox-themed radar composites at multiple zoom levels.

Pipeline (3-stage):

1. **Fetch**: Download latest MRMS `.grib2.gz` from S3, decompress to `.grib2`.
2. **Extract**: Crop + colorize per zoom level → transparent weather-only PNGs (archival backbone).
3. **Compose**: Layer basemap + weather + skeleton → full frames in work dir (for review).
4. **Assemble**: Build rolling loop GIF and UTC daily archive GIFs from composed frames.

## Zoom Levels

Defined in `config.py` `ZOOM_LEVELS` dict:

| Name | Bounds | Dimensions | Coverage |
|---|---|---|---|
| `eastern_us` | -90 to -72, 25 to 45 | 720x800 | VA to FL, Ohio to coast |
| `southeast` | -85 to -75, 30 to 38 | 640x512 | NC/SC/VA/TN/GA |
| `central_nc` | -80.5 to -75.5, 33.7 to 37.3 | 600x470 | Central NC (default) |
| `triangle` | -79.5 to -78.2, 35.5 to 36.3 | 520x320 | Durham/Raleigh/CH |

Use `-z` flag to select: `-z triangle`, `-z central_nc,triangle`, or `-z all` (default).

## Runtime Requirements

- Python 3.10+ (use `.venv`)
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

Generate basemap artifacts (once per zoom level):

```bash
python main.py -d . generate-basemap          # all zoom levels
python main.py -d . -z triangle generate-basemap  # single zoom
```

Run one full ingest cycle:

```bash
python main.py -d . -v run
python main.py -d . -v -z central_nc run      # single zoom
```

Run continuously:

```bash
python main.py -d . daemon
```

Important: global flags (`-d`, `-v`, `-z`) must come before the subcommand.

## CLI Commands

- `run`: one-shot fetch -> extract -> compose -> assemble -> archive
- `generate-basemap`: render basemap + skeleton per zoom level
- `test-projwin`: generate weather-only overlay per zoom for calibration
- `fetch`: download only latest GRIB files
- `daemon`: run loop every `POLL_INTERVAL` seconds (default `120`)

## Directory Layout

Within `--data-dir` (default `.`):

```
work/
  grib/                          # downloaded GRIB2 files (shared across zooms)
  tmp/                           # temporary GDAL intermediates
  {zoom}/dark_basemap.png        # themed geographic basemap
  {zoom}/skeleton.png            # transparent map-feature overlay
  {zoom}/frames/MRMS_*.png       # composed full frames (basemap+weather+skeleton)
output/
  {zoom}/weather/MRMS_*.png      # weather-only transparent PNGs (archive backbone)
  {zoom}/MRMS_loop.gif           # rolling loop GIF
archive/
  {zoom}/YYYY/MM/DD.gif          # daily UTC archive GIFs
```

## Code Map

- `main.py`: CLI, orchestration, daemon loop
- `config.py`: zoom levels, constants (S3 paths, dimensions, timing), `make_dirs()`
- `fetch.py`: S3 listing/download/decompress logic
- `process.py`: weather extraction (GDAL crop/colorize) + frame composition (PIL)
- `basemap.py`: cartopy rendering + skeleton generation per zoom
- `assemble.py`: rolling GIF + daily archive logic per zoom
- `util.py`: shared atomic write helper
- `gruvbox.clr`: GDAL color-relief table (`nv` transparent nodata rule)

## Key Configuration Knobs

Edit `config.py`:

- `ZOOM_LEVELS`: bbox, width, height per zoom level
- `DEFAULT_ZOOM`: fallback zoom for test-projwin
- `S3_BUCKET`, `S3_PREFIX`: MRMS product source
- `WINDOW_SIZE`: loop frame count (default 30)
- `POLL_INTERVAL`: daemon cycle interval (default 120s)
- `MRMS_NODATA`: nodata marker applied in GDAL crop

## Development Notes

- Keep frame naming stable: `MRMS_YYYY-MM-DD-HHMMSS.png` (UTC).
- MRMS GRIB data uses standard -180..180 longitude (not 0-360).
- Use atomic writes (`util.atomic_write`) for generated artifacts.
- `fetch_latest()` is idempotent: existing GRIB files are reused.
- Weather-only PNGs are the archival backbone; composed frames are ephemeral.
- Basemap/skeleton per zoom required before `compose_all_frames()` succeeds.
- One GRIB download serves all zoom levels (full CONUS, ~4MB each).

## Troubleshooting

- `generate-basemap requires cartopy, matplotlib, and shapely`:
  install those packages in your environment.
- `Could not connect to the endpoint URL` from `aws s3`:
  transient network/DNS or restricted network environment.
- Empty loop GIF:
  check for composed frames under `work/{zoom}/frames/` and ensure basemap exists.
- Missing counties/states on `triangle` zoom:
  local shapefiles for `cb_2022_us_*` aren't bundled; only Natural Earth data auto-downloads.
