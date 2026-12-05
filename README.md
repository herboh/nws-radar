# NOAA storm radar

Ten-frame radar loops for three views. Each has a self-refreshing HTML widget and an animated GIF for dashboards and Quickshell.

Run a refresh to generate these files in your checkout.

| View | Local widget | Local GIF |
| --- | --- | --- |
| Central North Carolina | `output/live/index.html` | `output/live/radar.gif` |
| Research Triangle | `output/live/triangle/index.html` | `output/live/triangle/radar.gif` |
| New Orleans to New York City | `output/live/southeast/index.html` | `output/live/southeast/radar.gif` |

Each frame shows its Eastern observation time and NOAA’s dBZ legend. The newest frame holds for 1.4 seconds.

## Run on Tower

The live path uses Python 3.11+ with Pillow 10.1+ and system timezone data. Run from the checkout. The provided user service expects it at `~/code/nws-radar` and uses `/usr/bin/python`.

```sh
python live_radar.py --view all
xdg-open output/live/index.html
systemctl --user link "$PWD/systemd/nws-radar.service" "$PWD/systemd/nws-radar.timer"
systemctl --user enable --now nws-radar.timer
systemctl --user list-timers nws-radar.timer
journalctl --user -u nws-radar.service -n 8
```

Use `--view central`, `triangle`, or `southeast` to render one footprint. The default is central. Use `--view krax` for an on-demand central NC single-station comparison under `output/live/krax/`.

The timer checks every two minutes while Tower's user manager is running. The widget page refreshes every two minutes and shows the age when the last scan reaches 30 minutes. A viewer holding the direct GIF keeps playing its loaded copy until it reloads the file.

## Embed

For a local dashboard, point an iframe at the generated page. For a hosted dashboard, serve `index.html` and `radar.gif` together under your existing static root, readable by its web process. Relative URLs below assume the two files are served under `radar/`.

```html
<iframe title="Central North Carolina radar" src="radar/index.html"
        style="display:block;width:100%;max-width:640px;aspect-ratio:640/672;border:0"></iframe>
```

For Quickshell, [Radar.qml](examples/Radar.qml) is a Qt Quick AnimatedImage with a two-minute reload. Import the examples directory and give the component a width and height. If copying it into another project, set its `gifUrl` to the absolute file URL. Tower’s default is `file:///home/chan/code/nws-radar/output/live/radar.gif`.

## Theme and geography

Edit [theme.json](radar_assets/theme.json) and run a refresh. The map, boundaries, roads, type and panel have separate color tokens. NOAA’s echo colors are the default. The GIF encoder derives a fixed color table from the full legend and UI theme. Every frame uses the same table, so changes in storm coverage cannot shift the key. Set `echo_saturation` between 0 (exclusive) and 1 to mute both echoes and the legend together. For a personal theme, copy the JSON elsewhere and pass `--theme /path/to/theme.json`. Use a systemd service override for persistent CLI options.

Each view has its own bounds and labels in [radar_views.py](radar_views.py). All three draw a 640 × 564 north-up map with approximately equal ground scales at the center. The same bounds and pixel dimensions drive the NOAA request and local map projection. Static linework is clipped from public-domain Natural Earth 1:10m coastlines, lakes, states and roads. To regenerate it with GDAL and Cartopy's Natural Earth downloads, run `python scripts/prepare-map.py ~/.local/share/cartopy/shapefiles/natural_earth`.

## Source and chronology

The dashboard uses NOAA’s quality-controlled, 1 km CONUS **base reflectivity** mosaic (`conus_bref_qcd`). This gives the regional view coverage across radar sites. NOAA performs multi-sensor and dual-polarization quality control upstream. Light rain and non-weather returns can look similar in a rendered image. The widget preserves the published echo pixels without an additional strength threshold or smoothing pass. On the Triangle map, the native 1 km cells can be visible. [NOAA service directory](https://opengeo.ncep.noaa.gov/geoserver/index.html) · [NSSL’s MRMS description](https://www.nssl.noaa.gov/projects/mrms/)

One [CONUS capabilities request](https://opengeo.ncep.noaa.gov/geoserver/conus/ows?service=WMS&version=1.3.0&request=GetCapabilities) supplies timestamps for all three views. To show about an hour at the mosaic's roughly two-minute cadence, we take the latest observed time in each of the ten newest populated six-minute UTC intervals. The latest available observation is always included. A region-specific WMS GetMap request downloads only each missing transparent PNG. Identical map dimensions bound local pixel work per view. Compressed transfer and storage depend on the structure and extent of the echoes. Each widget has a separate cache and publishes independently.

The detailed KRAX option reads the ten latest single-station scans and uses the same local renderer. The two layers advertise the same reflectivity style. Their [mosaic legend](https://opengeo.ncep.noaa.gov/geoserver/conus/ows?service=WMS&version=1.3.0&request=GetLegendGraphic&format=image/png&width=500&height=30&layer=conus_bref_qcd) and [station legend](https://opengeo.ncep.noaa.gov/geoserver/krax/ows?service=WMS&version=1.3.0&request=GetLegendGraphic&format=image/png&width=500&height=30&layer=krax_sr_bref) were byte-identical at deployment.

A file lock serializes manual and timer runs. Failed downloads, stale listings and regressing latest timestamps leave the previous GIF available. Successful renders publish via atomic rename. UTC times are embedded in the GIF comment. An unchanged scan list and theme skip re-encoding. Each active cache retains ten source overlays after a successful update. Central NC keeps the legacy KRAX cache and archive separate from new mosaic observations. All generated data stays under `output/live/`. The previous multi-zoom GRIB workflow remains available through `main.py` and is documented in [CLAUDE.md](CLAUDE.md).

## Optional timelapse

Pass `--archive` on refresh to keep each retrieved raw overlay under the selected view’s `archive/conus_bref_qcd/YYYYMMDD/` directory. Storage grows with observations collected. To enable it for the timer, run `systemctl --user edit nws-radar.service` with this override.

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python %h/code/nws-radar/live_radar.py --view all --archive
```

Render an archived UTC day with `python live_radar.py --view triangle --replay YYYY-MM-DD` (choose the desired view). This writes `YYYYMMDD.gif` beside its date directory using the last collected scan in each populated 15-minute interval. Central replay can also read a legacy KRAX day when there is no mosaic archive for that day. Unobserved intervals are skipped. A machine that sleeps for longer than the rolling window will have archive gaps.

## Verify or stop

```sh
python -m unittest discover -s tests -v
systemctl --user status nws-radar.timer
python -c 'from PIL import Image; im = Image.open("output/live/radar.gif"); print(im.n_frames, im.info["comment"])'
```

To stop future refreshes, run `systemctl --user disable --now nws-radar.timer`.
