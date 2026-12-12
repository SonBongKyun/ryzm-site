"""Deployment invariants and dial geometry, without a network or a browser."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from xml.etree import ElementTree

import html5lib

from build_home import build
from pipeline.tools_pages import render_compass_svg
from validate_home import validate_document

ROOT = Path(__file__).resolve().parents[2]


class HomeBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "assets/css").mkdir(parents=True)
        self.page = self.root / "index.html"
        self.source = (ROOT / "index.html").read_text(encoding="utf-8")
        self.page.write_text(self.source, encoding="utf-8")

    def test_build_keeps_the_news_and_transfers_every_card_once(self):
        breaking, cards = validate_document(self.source)
        build(self.root)
        home = self.page.read_text(encoding="utf-8")
        rows, feed = validate_document(home)
        self.assertEqual(len(feed), 0)
        self.assertEqual([list(row.itertext()) for row in rows],
                         [list(row.itertext()) for row in breaking])
        self.assertIn('href="/updates/" data-feed-link', home)
        archive = (self.root / "updates/index.html").read_text(encoding="utf-8")
        tree = html5lib.parse(archive, namespaceHTMLElements=False)
        self.assertIn('href="/assets/css/home.css"', archive)
        self.assertIn('href="/assets/css/palette.css"', archive)
        articles = tree.findall(".//div[@class='feed']/article")
        self.assertGreater(len(articles), 0)
        self.assertEqual([(c.attrib, list(c.itertext())) for c in cards],
                         [(c.attrib, list(c.itertext())) for c in articles])
        self.assertNotIn("<style>", home)
        self.assertEqual((self.root / "assets/css/home.css").read_text(encoding="utf-8"),
                         self.source.split("<style>", 1)[1].split("</style>", 1)[0])
        def metadata(s):
            return [json.loads(v) for v in re.findall(
                r'<script type="application/ld\+json"[^>]*>(.*?)</script>', s, re.S)]
        self.assertEqual(metadata(home), metadata(self.source))
        build(self.root)
        self.assertEqual(home, self.page.read_text(encoding="utf-8"))
        self.assertEqual(archive, (self.root / "updates/index.html").read_text(encoding="utf-8"))

    def test_feed_growth_does_not_increase_landing_page_size(self):
        build(self.root)
        original = self.page.read_bytes()
        card = '<article class="card" data-cat="FX"><h3>Example</h3></article>'
        self.page.write_text(self.source.replace('<div class="feed">', '<div class="feed">' + card * 100),
                             encoding="utf-8")
        build(self.root)
        self.assertEqual(self.page.read_bytes(), original)
        self.assertEqual((self.root / "updates/index.html").read_text(encoding="utf-8").count(card), 100)

    def test_changed_boundaries_fail_before_overwriting_the_page(self):
        source = self.source.replace('id="feed-status"', 'id="other"')
        self.page.write_text(source, encoding="utf-8")
        with self.assertRaises(ValueError):
            build(self.root)
        self.assertEqual(source, self.page.read_text(encoding="utf-8"))


class Dial(unittest.TestCase):
    def test_previous_week_label_fits_at_both_rims_and_inside(self):
        # Allow 60 SVG units for six tracked monospace glyphs plus a halo.
        points = [(x, y) for x in range(-50, 51, 5) for y in range(-50, 51, 5)]
        for x, y in points + [(-38.2, 20.4), (38.2, 20.4)]:
            with self.subTest(x=x, y=y):
                svg = render_compass_svg({"compass": {"prev_needle": {"x": x, "y": y}}})
                node = ElementTree.fromstring(svg).find(".//text[@class='cmp-ghost-t']")
                self.assertEqual(node.text, "1W AGO")
                left = float(node.get("x")) - {"start": 0, "middle": 30, "end": 60}[node.get("text-anchor")]
                self.assertGreaterEqual(left, 4)
                self.assertLessEqual(left + 60, 296)
                self.assertTrue(16 <= float(node.get("y")) <= 290)

    def test_dark_dial_overrides_paper_even_when_loaded_first(self):
        css = (ROOT / "assets/css/palette.css").read_text(encoding="utf-8")
        dial = (ROOT / "regime-dial/index.html").read_text(encoding="utf-8")
        self.assertIn('class="ryzm-dash tool-dial', dial)
        rule = css.split('.ryzm-dash.tool-dial[data-theme="paper"] {', 1)[1].split("}", 1)[0]
        def luminance(var):
            color = re.search(var + r": #([0-9a-f]{6});", rule)[1]
            rgb = [int(color[i:i+2], 16) / 255 for i in (0, 2, 4)]
            linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
            return sum(c * w for c, w in zip(linear, (.2126, .7152, .0722)))
        for text in ("--rd-ink", "--rd-text", "--rd-text-2", "--rd-text-muted"):
            self.assertGreaterEqual((luminance(text) + .05) / (luminance("--rd-bg") + .05), 4.5)
