import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import live_radar as radar


def listing(times, product=radar.MOSAIC):
    instants = ",".join(t.isoformat() for t in times)
    return (f'<WMS xmlns="urn:test"><Layer><Name>{product.layer}</Name>'
            f'<Dimension name="time">{instants}</Dimension></Layer></WMS>').encode()


class LoopTests(unittest.TestCase):
    def test_midnight_and_shuffled_duplicates(self):
        a = datetime(2026, 12, 31, 23, 58, tzinfo=timezone.utc)
        b = a + timedelta(minutes=5)
        self.assertEqual(radar.observations(listing([b, a, b]), radar.MOSAIC), [a, b])

    def test_rolling_publication(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        times = [now - timedelta(minutes=6*i) for i in reversed(range(11))]
        # Identical clear-sky observations still have distinct visible times.
        data = io.BytesIO()
        Image.new("RGBA", radar.SIZE).save(data, format="PNG")
        theme = radar.ASSETS / "theme.json"
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "request") as catalog, \
                patch.object(radar, "fetch_scan", return_value=data.getvalue()) as fetch:
            dest = Path(tmp)
            catalog.return_value = listing(reversed(times[:-1]))
            radar.refresh(dest, theme, archive=True)
            gif = dest / "radar.gif"
            original = gif.read_bytes()
            self.assertEqual(fetch.call_count, 10)
            radar.refresh(dest, theme)
            self.assertEqual(fetch.call_count, 10)
            catalog.return_value = listing(times)
            fetch.return_value = b"<ServiceException/>"
            with self.assertRaises(OSError):
                radar.refresh(dest, theme)
            self.assertEqual(gif.read_bytes(), original)
            fetch.return_value = data.getvalue()
            radar.refresh(dest, theme, archive=True)
            with Image.open(gif) as result:
                self.assertEqual(result.n_frames, 10)
                self.assertEqual(json.loads(result.info["comment"])["times"],
                                 [t.isoformat() for t in times[1:]])
                result.seek(9)
                self.assertEqual(result.info["duration"], 1400)
            self.assertEqual(len(list((dest/"scans").rglob("*.png"))), 10)
            self.assertEqual(len(list((dest/"archive").rglob("*.png"))), 11)
            final = gif.read_bytes()
            catalog.return_value = listing(times[:-1])
            with self.assertRaisesRegex(ValueError, "backwards"):
                radar.refresh(dest, theme)
            catalog.return_value = listing([now - timedelta(hours=1)])
            with self.assertRaisesRegex(ValueError, "freshness"):
                radar.refresh(dest, theme)
            self.assertEqual(gif.read_bytes(), final)

    def test_views_share_discovery_and_isolate_frames(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        available = [now - timedelta(minutes=2*i) for i in reversed(range(35))]
        buf = io.BytesIO()
        Image.new("RGBA", radar.SIZE).save(buf, format="PNG")
        listings = {}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(radar, "request", return_value=listing(available)) as catalog, \
                patch.object(radar, "fetch_scan", return_value=buf.getvalue()) as fetch:
            for name, view in radar.VIEWS.items():
                dest = Path(tmp) / name
                radar.refresh(dest, radar.ASSETS / "theme.json", view=view, listings=listings)
                with Image.open(dest / "radar.gif") as gif:
                    meta = json.loads(gif.info["comment"])
                    self.assertEqual(meta["layer"], radar.MOSAIC.layer)
                    times = [datetime.fromisoformat(t) for t in meta["times"]]
                    self.assertEqual(times[-1], available[-1])
                    self.assertEqual(len({int(t.timestamp()) // 360 for t in times}), 10)
                self.assertIn(view.title, (dest / "index.html").read_text())
                self.assertEqual(fetch.call_args.args[1], view)
            catalog.assert_called_once()
            self.assertEqual(fetch.call_count, 30)

    def test_encoded_legend_is_stable_with_changing_echoes(self):
        times = [datetime(2026, 12, 4, 12, m, tzinfo=timezone.utc) for m in (0, 6)]
        # A broad gradient changes the competing colors available to a per-frame encoder.
        storm = Image.linear_gradient("L").resize(radar.SIZE)
        layers = [Image.new("RGBA", radar.SIZE), Image.merge("RGB", (storm, storm, storm)).convert("RGBA")]
        with tempfile.TemporaryDirectory() as tmp:
            gif = Path(tmp) / "radar.gif"
            radar.write_loop(gif, radar.ASSETS / "theme.json", times, layers, {}, radar.CENTRAL)
            with Image.open(gif) as result:
                box = (16, 636, 516, 666)
                legend = result.convert("RGB").crop(box).tobytes()
                result.seek(1)
                self.assertEqual(result.convert("RGB").crop(box).tobytes(), legend)

    def test_legacy_station_archive_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            day = datetime(2026, 12, 4).date()
            folder = dest / "archive" / "20261204"
            folder.mkdir(parents=True)
            Image.new("RGBA", radar.SIZE).save(folder / "20261204T230000Z.png")
            radar.replay(dest, radar.ASSETS / "theme.json", day)
            with Image.open(folder.with_suffix(".gif")) as gif:
                self.assertEqual(json.loads(gif.info["comment"])["layer"], radar.KRAX.layer)
