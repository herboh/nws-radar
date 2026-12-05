import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import live_radar as radar


def listing(times):
    instants = ",".join(t.isoformat() for t in times)
    return (f'<WMS xmlns="urn:test"><Layer><Name>{radar.LAYER}</Name>'
            f'<Dimension name="time">{instants}</Dimension></Layer></WMS>').encode()


class LoopTests(unittest.TestCase):
    def test_midnight_and_shuffled_duplicates(self):
        a = datetime(2026, 12, 31, 23, 58, tzinfo=timezone.utc)
        b = a + timedelta(minutes=5)
        self.assertEqual(radar.observations(listing([b, a, b])), [a, b])

    def test_rolling_publication(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        times = [now - timedelta(minutes=5*i) for i in reversed(range(11))]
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
            self.assertEqual(len(list((dest/"scans").glob("*.png"))), 10)
            self.assertEqual(len(list((dest/"archive").rglob("*.png"))), 11)
            final = gif.read_bytes()
            catalog.return_value = listing(times[:-1])
            with self.assertRaisesRegex(ValueError, "backwards"):
                radar.refresh(dest, theme)
            catalog.return_value = listing([now - timedelta(hours=1)])
            with self.assertRaisesRegex(ValueError, "freshness"):
                radar.refresh(dest, theme)
            self.assertEqual(gif.read_bytes(), final)
