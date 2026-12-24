"""Home 'Today's market read' must stay sourced, current and forecast-free."""
import html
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

    def test_hero_uses_the_existing_substack_form_and_live_tools(self):
        intro = self.home.split('<section class="intro">')[1].split('</section>')[0]
        actions = re.findall(r'<form [^>]*action="([^"]+)"', self.home)
        self.assertEqual(actions, ["https://ryzm6121.substack.com/subscribe"] * 2)
        self.assertIn('method="get"', intro)
        self.assertIn('type="email" id="intro-email" name="email"', intro)
        self.assertIn('type="submit">Subscribe free on Substack</button>', intro)
        self.assertIn('class="live-proof"', intro)
        for slug in ("regime-dial", "priced-in-map", "briefs"):
            self.assertIn('href="/%s/"' % slug, intro)
            self.assertTrue((ROOT / slug / "index.html").exists())

    def test_live_proof_is_static_and_tracks_the_published_state(self):
        from pipeline.home_proof import with_snapshot
        intro = self.home.split('<section class="intro">')[1].split('</section>')[0]
        self.assertIn('<strong id="proof-regime">%s</strong>' % html.escape(self.state["regime"]["label"]), intro)
        self.assertIn('Explore the live tools →</a>', intro)
        self.assertEqual(with_snapshot(self.home, self.state), self.home)
        for label in ('Risk & funding', 'A < B', 'C "D"', "Today's reading"):
            changed = with_snapshot(self.home, {"regime": {"label": label}})
            self.assertIn('<strong id="proof-regime">%s</strong>' % html.escape(label), changed)
            self.assertEqual(with_snapshot(changed, self.state), self.home)
        for source in ("", intro * 2):
            with self.assertRaises(ValueError):
                with_snapshot(source, self.state)

    def test_builder_is_idempotent(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        from pipeline import market_read
        before = self.home
        out = market_read.block_html(self.state, before)
        self.assertEqual(out.strip(), ("<!-- market-read -->" + self.block + "<!-- /market-read -->").strip())


if __name__ == "__main__":
    unittest.main()
