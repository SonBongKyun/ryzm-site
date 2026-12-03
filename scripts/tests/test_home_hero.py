"""Home hero must stay sourced, conditional and link-honest."""
import html
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import home_hero  # noqa: E402

NUM_RE = re.compile(r"\d[\d,]*\.?\d*")


def _plain(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return html.unescape(s).replace("\u2212", "-")


def _source_text(path):
    """Plain text of a cited site path: an article page or a data file."""
    if path.startswith("/data/"):
        return (ROOT / path.lstrip("/")).read_text(encoding="utf-8")
    page = ROOT / path.strip("/") / "index.html"
    return _plain(page.read_text(encoding="utf-8"))


def _numbers(text):
    out = set()
    for n in NUM_RE.findall(text.replace("\u2212", "-")):
        n = n.rstrip(",.")
        if n:
            out.add(n)
    return out


class HomeHero(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.data = json.loads((ROOT / "data" / "home_hero.json").read_text(encoding="utf-8"))
        m = re.search(r"<!-- home-hero -->(.*?)<!-- /home-hero -->", cls.home, re.S)
        cls.block = m.group(1) if m else ""

    def _items(self):
        d = self.data
        yield "take", d["recap"]["take"]["text"], d["recap"]["take"]["sources"]
        for s in d["recap"]["signal"]:
            yield "signal", s["head"] + " " + s["text"], s["sources"]
        for n in d["recap"]["noise"]:
            yield "noise", n["text"], n["sources"]
        for w in d["watch"]["items"]:
            yield "watch", w["head"] + " " + w["if"], w["sources"]

    def test_block_present_once_and_in_sync_with_data(self):
        self.assertEqual(self.home.count("<!-- home-hero -->"), 1)
        self.assertEqual(self.home.count("<!-- /home-hero -->"), 1)
        self.assertIn(home_hero.block_html(self.data), self.home)

    def test_block_sits_after_ticker_before_intro(self):
        self.assertLess(self.home.index("<!-- /ticker -->"), self.home.index("<!-- home-hero -->"))
        self.assertLess(self.home.index("<!-- /home-hero -->"), self.home.index('<section class="intro">'))

    def test_protected_regions_and_nav_script_intact(self):
        for marker in ("<!-- ticker -->", "<!-- market-read -->", "<!-- ryzm-dash -->", "<!-- regime-summary -->",
                       "<!-- /regime-summary -->", 'id="regime-jsonld"', 'class="breaking-list"', 'class="feed"',
                       "data-ryzm-nav"):
            self.assertEqual(self.home.count(marker), 1, marker)
        self.assertEqual(self.block.count("regime-"), 0)

    def test_every_number_comes_from_its_cited_sources(self):
        for kind, text, sources in self._items():
            self.assertTrue(sources, text)
            pool = set()
            for s in sources:
                pool |= _numbers(_source_text(s))
            for n in _numbers(text):
                self.assertIn(n, pool, "%s: %r not found in %s (%s)" % (kind, n, sources, text))

    def test_sparkline_matches_history_and_final_close(self):
        sp = next(s["spark"] for s in self.data["recap"]["signal"] if s.get("spark"))
        hist = json.loads((ROOT / "data" / "pipeline" / "history_full.json").read_text(encoding="utf-8"))
        kospi = {p["date"]: round(p["value"], 2) for s in hist["series"] if s["key"] == "KOSPI" for p in s["history"]}
        self.assertEqual(len(sp["values"]), len(sp["dates"]))
        for d, v in list(zip(sp["dates"], sp["values"]))[:-1]:
            self.assertEqual(kospi.get(d), v, d)
        # last point is the published final close
        self.assertIn("5,518.27", _source_text(self.data["basis"]["korea_close"]))
        self.assertEqual(sp["values"][-1], 5518.27)

    def test_watch_lines_are_conditional_scenarios(self):
        items = self.data["watch"]["items"]
        self.assertEqual(len(items), 3)
        for w in items:
            self.assertTrue(w["if"].startswith("If "), w["if"])
            self.assertIn("\u2192", w["if"])
        low = _plain(self.block).lower()
        for word in ("will rise", "will fall", "will hike", "price target", "buy ", "sell ", "forecast:", "predict"):
            self.assertNotIn(word, low)
        self.assertNotIn("\u2014", self.block)

    def test_links_are_real_and_missing_destinations_are_not_links(self):
        hrefs = re.findall(r'href="([^"]*)"', self.block)
        self.assertTrue(hrefs)
        for h in hrefs:
            self.assertNotIn(h, ("#", ""), "dead href")
            self.assertTrue(h.startswith("/"), "only on-site links in the hero: %s" % h)
            target = ROOT / h.strip("/") / "index.html" if h != "/" else ROOT / "index.html"
            self.assertTrue(target.exists(), h)
        soon = re.findall(r'<span class="hh-soon[^"]*"[^>]*>(.*?)</span>', self.block, re.S)
        self.assertEqual(len(soon), 2)
        for s in soon:
            self.assertIn("Coming soon", s)

    def test_forbidden_labels_and_links(self):
        low = self.block.lower()
        for bad in ("x.com", "twitter.com", "savepick", "saveticker", "\uc138\uc774\ube0c\ud53d"):
            self.assertNotIn(bad, low)
        self.assertIsNone(re.search(r"[\uac00-\ud7af]", self.block), "site copy is American English")

    def test_regime_is_not_duplicated_into_the_hero(self):
        # the regime label and numbers stay as plain HTML in market-read / regime-summary only
        self.assertNotIn("Stagflation", self.block)

    def test_render_is_idempotent(self):
        once = home_hero.MARK_RE.sub(lambda _m: home_hero.block_html(self.data), self.home, count=1)
        twice = home_hero.MARK_RE.sub(lambda _m: home_hero.block_html(self.data), once, count=1)
        self.assertEqual(once, twice)
        self.assertEqual(once, self.home)


if __name__ == "__main__":
    unittest.main()
