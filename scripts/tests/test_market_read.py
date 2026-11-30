"""Home 'Today's market read' must stay sourced, current and forecast-free."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class MarketReadProperties(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.state = json.loads((ROOT / "data" / "dashboard_state.json").read_text(encoding="utf-8"))
        m = re.search(r"<!-- market-read -->(.*?)<!-- /market-read -->", cls.home, re.S)
        cls.block = m.group(1) if m else ""

    def test_block_sits_between_intro_and_dashboard(self):
        self.assertTrue(self.block)
        self.assertLess(self.home.index('<section class="intro">'), self.home.index("<!-- market-read -->"))
        self.assertLess(self.home.index("<!-- /market-read -->"), self.home.index('<section class="ryzm-dash"'))

    def test_block_matches_published_state(self):
        cp, rg = self.state["compass"], self.state["regime"]
        self.assertIn(rg["label"], self.block)
        self.assertIn(cp.get("snapshot_stamp") or "", self.block)
        for v in (cp["x"], cp["y"]):
            self.assertIn(("%+.1f" % v).replace("-", "−"), self.block)

    def test_five_rows_and_no_forecast_language(self):
        self.assertEqual(self.block.count('class="mr-row"'), 5)
        low = re.sub(r"<[^>]+>", " ", self.block).lower()
        for word in ("will rise", "will fall", "target price", "buy ", "sell ", "expect", "forecast:"):
            self.assertNotIn(word, low)
        self.assertNotIn("—", self.block)

    def test_hero_ctas_point_to_live_pages(self):
        self.assertIn('href="/subscribe/">Get the free market brief</a>', self.home)
        self.assertIn('href="/articles/frameworks/">Explore our frameworks</a>', self.home)
        self.assertTrue((ROOT / "subscribe" / "index.html").exists())
        self.assertTrue((ROOT / "articles" / "frameworks" / "index.html").exists())

    def test_builder_is_idempotent(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        from pipeline import market_read
        before = self.home
        out = market_read.block_html(self.state, before)
        self.assertEqual(out.strip(), ("<!-- market-read -->" + self.block + "<!-- /market-read -->").strip())


if __name__ == "__main__":
    unittest.main()
