"""Market panel coverage for generated pages and official quote embeds."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG = '<script defer src="/assets/js/rail.js"></script>'


class RailTest(unittest.TestCase):
    def test_pages_with_palette_load_the_rail_once(self):
        for path in ROOT.glob("**/index.html"):
            page = path.read_text(encoding="utf-8")
            if "/assets/css/palette.css" in page:
                self.assertEqual(page.count(TAG), 1, str(path.relative_to(ROOT)))

    def test_the_rail_uses_the_official_embed_and_current_rates_snapshot(self):
        js = (ROOT / "assets/js/rail.js").read_text(encoding="utf-8")
        self.assertIn("https://s3.tradingview.com/external-embedding/embed-widget-", js)
        self.assertIn('name: "symbol-overview"', js)
        self.assertIn('name: "market-overview"', js)
        self.assertNotIn("/api/markets", js)
        self.assertNotIn("\u2014", js)
        symbols = set(re.findall(r's: "([^"]+)"', js))
        self.assertTrue({"INDEX:KSIC", "FOREXCOM:SPXUSD", "FX_IDC:USDKRW"}.issubset(symbols))
        snapshot = json.loads((ROOT / "data/snapshot.json").read_text(encoding="utf-8"))
        self.assertTrue({"US2Y", "US10Y", "SOFR", "ONRRP"}.issubset(snapshot["items"]))
