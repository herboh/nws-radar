# Central North Carolina radar

A ten-scan loop from the Raleigh–Durham NEXRAD station (KRAX). Open [the local widget](output/live/index.html) or use [the GIF](output/live/radar.gif) directly after the first refresh. Each frame shows its Eastern observation time, position in the loop and NOAA’s base reflectivity legend in dBZ. The newest frame holds for 1.4 seconds.

## Run on Tower

The live path uses Python 3.11+ with Pillow 10.1+ and system timezone data. Run from the checkout. The provided user service expects it at `~/code/nws-radar` and uses `/usr/bin/python`.

```sh
python live_radar.py
systemctl --user link "$PWD/systemd/nws-radar.service" "$PWD/systemd/nws-radar.timer"
systemctl --user enable --now nws-radar.timer
systemctl --user list-timers nws-radar.timer
journalctl --user -u nws-radar.service -n 8
```

The timer checks every two minutes while Tower's user manager is running. The widget page refreshes every two minutes and shows the age when the last scan reaches 30 minutes. A viewer holding the direct GIF keeps playing its loaded copy until it reloads the file.

## Embed

For a local dashboard, point an iframe at the generated page. For a hosted dashboard, serve `index.html` and `radar.gif` together under your existing static root, readable by its web process. Relative URLs below assume the two files are served under `radar/`.

```html
<iframe title="Central North Carolina radar" src="radar/index.html"
        style="display:block;width:100%;max-width:640px;aspect-ratio:640/672;border:0"></iframe>
```

For Quickshell, [Radar.qml](examples/Radar.qml) is a Qt Quick AnimatedImage with a two-minute reload. Import the examples directory and give the component a width and height. If copying it into another project, set its `gifUrl` to the absolute file URL. Tower’s default is `file:///home/chan/code/nws-radar/output/live/radar.gif`.

## Theme and geography

Edit [theme.json](radar_assets/theme.json) and run a refresh. The map, boundaries, roads, type and panel have separate color tokens. NOAA’s echo colors are the default. Set `echo_saturation` between 0 (exclusive) and 1 to mute both echoes and the legend together. For a personal theme, copy the JSON elsewhere and pass `--theme /path/to/theme.json`. Use a systemd service override for persistent CLI options.

The display uses the existing central NC bounds, with a north-up latitude/longitude map scaled for the region’s central latitude. The same bounds and pixel dimensions drive the NOAA request and local map projection. Static linework is clipped from public-domain Natural Earth 1:10m coastlines, lakes, states and roads. To regenerate it with GDAL and Cartopy's Natural Earth downloads, run `python scripts/prepare-map.py ~/.local/share/cartopy/shapefiles/natural_earth`.

## Source and chronology

NOAA’s [OpenGeo directory](https://opengeo.ncep.noaa.gov/geoserver/index.html) describes the single-site SR_BREF product. The renderer reads the explicit observation instants from the [KRAX capabilities document](https://opengeo.ncep.noaa.gov/geoserver/krax/ows?service=WMS&version=1.3.0&request=GetCapabilities), deduplicates and sorts by UTC, then requests a transparent PNG for each missing instant in the newest ten. The map uses WMS 1.1.1 longitude/latitude axis order. The bundled [NOAA legend](https://opengeo.ncep.noaa.gov/geoserver/krax/ows?service=WMS&version=1.3.0&request=GetLegendGraphic&format=image/png&width=500&height=30&layer=krax_sr_bref) corresponds to that layer. Reflectivity includes weak and non-weather echoes. Frame times show the actual variable scan spacing.

A file lock serializes manual and timer runs. Failed downloads, stale listings and regressing latest timestamps leave the previous GIF available. Successful renders publish via atomic rename. UTC times are embedded in the GIF comment. An unchanged scan list and theme skip re-encoding. Only the current ten raw overlays are retained after a normal successful update. All generated data stays under `output/live/`. The previous multi-zoom GRIB workflow remains available through `main.py` and is documented in [CLAUDE.md](CLAUDE.md).

## Optional timelapse

Pass `--archive` on refresh to keep each retrieved raw overlay in `output/live/archive/YYYYMMDD/`. Storage grows with observations collected. To enable it for the timer, run `systemctl --user edit nws-radar.service` with this override.

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/python %h/code/nws-radar/live_radar.py --archive
```

Render an archived UTC day with `python live_radar.py --replay YYYY-MM-DD`. This writes `output/live/archive/YYYYMMDD.gif` using the last collected scan in each populated 15-minute interval. Unobserved intervals are skipped. A machine that sleeps for longer than the rolling window will have archive gaps.

## Verify or stop

```sh
python -m unittest discover -s tests -v
systemctl --user status nws-radar.timer
python -c 'from PIL import Image; im = Image.open("output/live/radar.gif"); print(im.n_frames, im.info["comment"])'
systemctl --user disable --now nws-radar.timer  # stop future refreshes
```
