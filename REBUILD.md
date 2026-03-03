# nws-radar — Rebuild Specification

Everything needed to rebuild nws-radar from scratch. No reference to old code required.

---

## 1. What This Does

Downloads NWS weather radar frames, separates weather from static map features, restyles the map with a dark Gruvbox theme, composites the weather back on, and assembles a rolling-window looping GIF. Runs as a one-shot or daemon.

**Requirements:** Python 3.10+ (stdlib only), ImageMagick 7 (`magick` on PATH).

---

## 2. NWS Data Source

### Endpoint

```
https://radar.weather.gov/ridge/standard/
```

An **nginx autoindex** directory listing. For station KRAX, it contains individual GIF frames and a pre-assembled loop:

```
KRAX_0.gif    24-Feb-2026 17:23   53420
KRAX_1.gif    24-Feb-2026 17:21   53094
...
KRAX_9.gif    24-Feb-2026 17:05   51731
KRAX_loop.gif 24-Feb-2026 17:23   292841
```

### Key behaviors

- **Positional naming:** `_0` = newest, `_9` = oldest. ~10 frames at ~2 min intervals.
- **Rotation:** When a new frame arrives, all positions shift down by one. `_0` becomes `_1`, etc.
- **Race condition:** Between fetching the listing and downloading a specific position, rotation may occur. The frame at `_3` might not be the same one the listing described. This is unavoidable.
- **Timestamps are reliable.** The `DD-MMM-YYYY HH:MM` timestamps in the HTML listing accurately reflect when each position was last updated. Use these for frame naming, not the positional index.
- **Do not validate file sizes.** Size checks cause ~40% frame drops due to the rotation race. Just download what the server gives you.
- **Skip `*_loop.gif`.** The listing includes a pre-assembled loop GIF — ignore it.

### Listing HTML format

Each entry matches this pattern:

```
<a href="KRAX_3.gif">KRAX_3.gif</a>   24-Feb-2026 19:23   53420
```

Fields: filename, timestamp (`DD-MMM-YYYY HH:MM`), file size in bytes.

### HTTP details

| Detail | Value |
|--------|-------|
| User-Agent | `nws-radar-sync/3.0 (+dashboard)` |
| Cache headers | `Cache-Control: no-cache`, `Pragma: no-cache` |
| Timeout | 20 seconds |
| Download URL | `https://radar.weather.gov/ridge/standard/KRAX_3.gif?ts=20260224191200` |
| `ts` param format | `YYYYMMDDHHMM00` (UTC, zero-padded, seconds always `00`) |
| Accept (listing) | `text/html,*/*;q=0.8` |
| Accept (frame) | `image/gif,*/*;q=0.8` |

---

## 3. Frame Naming Convention

```
<STATION>_<YYYY-MM-DD>-<HHMM>.png
```

Example: `KRAX_2026-02-24-1709.png` — station KRAX, 2026-02-24 at 17:09 UTC.

**Alphabetical sort = chronological sort.** This is by design — no parsing needed for ordering.

Regex: `^[A-Za-z0-9]+_\d{4}-\d{2}-\d{2}-\d{4}\.png$`

All timestamps are UTC.

---

## 4. Core Architecture — Four Phases

The entire system is a loop over four phases. Filesystem is the state model: file exists in raw = downloaded, file exists in output = processed.

### Phase 1: Fetch

1. HTTP GET the listing page, parse HTML for frame entries.
2. For each frame in listing:
   - Derive UTC timestamp from listing's `DD-MMM-YYYY HH:MM` field.
   - Convert to local filename: `<STATION>_<YYYY-MM-DD>-<HHMM>.png`
   - If file already exists in `work/raw/` → skip.
   - Otherwise download the GIF, convert to PNG, crop, save to `work/raw/`.
3. Raw cache grows indefinitely (needed for basemap building).

### Phase 2: Process

1. Resolve basemap (see section 6).
2. Determine the **output window**: the newest N frames from `work/raw/` (default N=20).
3. For each frame in the output window:
   - If corresponding file already exists in `output/frames/` → skip.
   - Otherwise run the image processing pipeline (see section 5).
   - Save result to `output/frames/`.

### Phase 3: Assemble GIF

1. Gather all PNGs in `output/frames/`, sorted chronologically (alphabetically).
2. Assemble into a looping GIF.
3. Write atomically (temp file → rename) to `output/<STATION>_loop.gif`.
4. Only reassemble if frames actually changed since last assembly.

### Phase 4: Evict & Archive

1. If `output/frames/` has more than N frames, remove the oldest.
2. Evicted frames move to `archive/<YYYY-MM-DD>/` based on their timestamp.
3. Archive directory per UTC day.
4. Optional: finalize daily archive GIFs (batch frames from a past day into a single GIF, optionally delete source PNGs).

### Daemon mode

Sleep for `interval` seconds (default 120, minimum 10), then repeat from Phase 1.

---

## 5. Image Processing Pipeline

Four steps per frame. The input is a raw radar frame and a clean basemap of the same region.

### Step 1 — Weather Mask (difference extraction)

Compute the pixel-wise difference between the raw frame and the clean basemap. Convert to grayscale. Apply a binary threshold. Clean up with morphological operations.

| Operation | Detail |
|-----------|--------|
| Difference | Raw frame vs. clean basemap (absolute pixel difference) |
| Colorspace | Convert to grayscale |
| Threshold | 4% (binary: pixels >4% brightness become white, rest black) |
| Morph open | Diamond:1 structuring element (removes small noise specks) |
| Morph close | Diamond:1 structuring element (fills small holes in weather regions) |

Output: a binary mask — white where weather exists, black elsewhere.

### Step 2 — Extract Weather Pixels

Use the binary mask as an alpha channel on the original raw frame. Result: an RGBA image with weather pixels opaque and everything else transparent.

| Operation | Detail |
|-----------|--------|
| Method | Copy mask into alpha channel of raw frame |
| Result | RGBA — only weather pixels survive |

### Step 3 — Palette Remap (optional)

Remap the weather pixel colors to the nearest match in the Gruvbox 24-color palette. Preserve the alpha channel throughout.

| Operation | Detail |
|-----------|--------|
| Extract alpha | Save alpha channel separately |
| Remap RGB | Map each pixel to nearest palette color, **no dithering** |
| Restore alpha | Re-apply saved alpha to remapped RGB |

### Step 4 — Composite

Layer the (optionally remapped) weather pixels over the pre-styled dark basemap using standard alpha compositing.

| Operation | Detail |
|-----------|--------|
| Method | Alpha composite (standard "Over" blend) |
| Background | Dark basemap (see section 6) |
| Foreground | Weather RGBA from step 2 or 3 |
| Result | Final themed radar frame |

---

## 6. Basemap

The basemap is the static background — roads, labels, county lines, water bodies — without any weather overlay.

### Two cached artifacts per station

| File | Purpose |
|------|---------|
| `work/<STATION>_clean_basemap.png` | Raw clean basemap (weather-free) |
| `work/<STATION>_dark_basemap.png` | Gruvbox-restyled version |

### Deriving the clean basemap

**Pixel-wise median** of many raw frames. Weather varies frame-to-frame, so the median converges on the static map features. More frames = better quality:

| Frame count | Quality |
|-------------|---------|
| <10 | Poor (weather artifacts likely) |
| 10–49 | Fair |
| 50–99 | Good |
| 100+ | Excellent |

Default minimum for explicit basemap build: 30 frames.

**Alternative:** Supply a known weather-free frame directly (captured during clear skies).

**Fallback:** If no cached basemap exists, compute median from whatever raw frames are available.

### Styling the dark basemap

Sequential color replacements on the clean basemap, each with a fuzz tolerance:

| Target color | Meaning | Replacement | Fuzz % |
|--------------|---------|-------------|--------|
| `#FEFEFE` | White background | `#1d2021` | 5 |
| `#C8E6FF` | Water (light blue) | `#282828` | 12 |
| `#808080` | County lines (gray) | `#504945` | 5 |
| `#000000` | Labels/roads (black) | `#ebdbb2` | 8 |
| `#FF0000` | Highways (red) | `#cc241d` | 10 |

Additionally, a global background swap: `#FEFEFE` → `#1d2021` at 8% fuzz (applied first or as a base pass).

**Cache invalidation:** Basemap must be rebuilt manually when color config changes. Auto-invalidation is a future improvement.

---

## 7. Gruvbox Color Palette

### Full 24-color palette (for weather pixel remapping)

```
#1d2021   dark0 (darkest)
#282828   dark1
#3c3836   dark2
#504945   dark3
#665c54   dark4
#7c6f64   dark4_soft
#928374   gray
#a89984   gray_soft
#bdae93   light4
#d5c4a1   light3
#ebdbb2   light2
#fbf1c7   light1 (lightest neutral)
#cc241d   red
#98971a   green
#d79921   yellow
#458588   blue
#b16286   purple
#689d6a   aqua
#d65d0e   orange
#fb4934   red (light)
#b8bb26   green (light)
#fabd2f   yellow (light)
#83a598   blue (light)
#d3869b   purple (light)
```

### Theme config structure

```json
{
  "palette": ["#1d2021", "#282828", ... ],
  "white_ref": "#FEFEFE",
  "bg_color": "#1d2021",
  "fuzz": 8.0,
  "basemap_rules": [
    {"target": "#FEFEFE", "fill": "#1d2021", "fuzz": 5},
    {"target": "#C8E6FF", "fill": "#282828", "fuzz": 12},
    {"target": "#808080", "fill": "#504945", "fuzz": 5},
    {"target": "#000000", "fill": "#ebdbb2", "fuzz": 8},
    {"target": "#FF0000", "fill": "#cc241d", "fuzz": 10}
  ]
}
```

---

## 8. Known-Good Values

| Parameter | Value | Notes |
|-----------|-------|-------|
| Default station | `KRAX` | Raleigh-Durham, NC |
| Crop geometry | `600x470+0+40` | WxH+X+Y — crops 40px from top of NWS frame |
| Original frame size | ~600x510 | Before crop |
| GIF frame delay | 12 | In 1/100s units → 120ms per frame → ~8.3 fps |
| GIF loop | Infinite | `loop 0` |
| GIF optimization | Layer optimization | Reduces file size significantly |
| Rolling window | 20 frames | Newest 20 in output, oldest evicted |
| Polling interval | 120 seconds | NWS updates every ~2 min |
| Minimum poll interval | 10 seconds | Clamp to prevent hammering |
| NWS frame count | ~10 | Positions `_0` through `_9` |
| Threshold | 4% | For weather mask binarization |
| Morphology element | Diamond:1 | Both open and close steps |
| Min basemap frames | 30 | For explicit basemap build |

---

## 9. Directory Layout

```
<project>/
  config.json                           # color theme
  work/
    raw/                                # downloaded frames (accumulate forever)
      <STATION>_YYYY-MM-DD-HHMM.png
    <STATION>_clean_basemap.png         # cached clean basemap
    <STATION>_dark_basemap.png          # cached styled basemap
    <STATION>_palette.png               # generated palette swatch image
  output/
    frames/                             # processed frames (rolling window of N)
      <STATION>_YYYY-MM-DD-HHMM.png
    <STATION>_loop.gif                  # final output
  archive/
    YYYY-MM-DD/                         # one dir per UTC day
      <STATION>_YYYY-MM-DD-HHMM.png    # evicted frames
      <STATION>_YYYY-MM-DD_archive.gif  # finalized daily GIF (optional)
```

---

## 10. State Model

**Filesystem is the entire state.** No database, no JSON state file needed.

| Question | Answer |
|----------|--------|
| Do we have this frame? | `work/raw/<name>.png` exists |
| Is it processed? | `output/frames/<name>.png` exists |
| What's in the output window? | Sort `work/raw/<STATION>_*.png`, take last N |
| What needs processing? | Window frames without matching output file |
| What needs evicting? | `output/frames/` has more than N files |
| What day does a frame belong to? | Parse `YYYY-MM-DD` from filename |

No init-vs-steady-state distinction. First run is just a normal cycle where all listing frames are new.

---

## 11. Feature Roadmap

### Tier 0 — MVP (core loop)

- [ ] Fetch frames from NWS listing
- [ ] Convert GIF → cropped PNG, name by timestamp
- [ ] Detect new frames via filesystem check
- [ ] Process pipeline: difference → mask → extract → composite over dark basemap
- [ ] Assemble rolling-window GIF
- [ ] One-shot mode

### Tier 1 — Usable

- [ ] Daemon mode with configurable polling interval
- [ ] Basemap building from accumulated raw frames (pixel-wise median)
- [ ] Basemap styling with configurable color rules
- [ ] Frame eviction to enforce rolling window size
- [ ] Config file for color theme
- [ ] Weather pixel palette remapping (optional, toggleable)

### Tier 2 — Archive

- [ ] Evicted frames archived by UTC day
- [ ] Daily archive GIF finalization
- [ ] Option to keep or delete source PNGs after archive GIF
- [ ] Single-day or batch finalization

### Tier 3 — Polish

- [ ] Debug mode: dump all intermediate images (mask, weather extract, etc.)
- [ ] Multi-station support (station prefix scoping)
- [ ] Smart reassembly: skip GIF rebuild if no frames changed
- [ ] Atomic file writes (temp → rename) for crash safety
- [ ] Basemap auto-invalidation when color config changes
- [ ] Graceful NWS error handling (timeouts, partial listings, server errors)

### Tier 4 — Stretch

- [ ] Basemap derivation from clear-sky auto-detection (no manual `--build-basemap`)
- [ ] Automatic basemap refresh as raw frame pool grows
- [ ] Notification on weather activity (significant radar returns detected)
- [ ] Web dashboard or preview endpoint
- [ ] Frame interpolation for smoother GIF output

---

## 12. Design Principles for the Rebuild

1. **Filesystem is state.** No JSON state files, no in-memory caches that drift. If you need to know something, look at the filesystem.
2. **One code path.** No separate init vs. steady-state logic. First run is just a cycle where everything is new.
3. **Phases are independent.** Fetch doesn't need to know about processing. Processing doesn't need to know about GIF assembly. Each phase reads from the filesystem and writes to the filesystem.
4. **Minimal parameter threading.** Configuration is loaded once and accessible where needed. Phases don't pass 14 arguments to each other.
5. **Tool-agnostic image processing.** The pipeline is defined by *operations* (difference, threshold, morphology, composite), not by a specific tool's CLI syntax. ImageMagick, Pillow, wand, or anything else can implement these steps.
6. **Idempotent operations.** Running any phase twice produces the same result. No side effects from re-runs.
