"""Tests for the /briefs Markdown builder."""
import base64
import json
import re
import struct
import unittest
from pathlib import Path

import build_briefs
import render_share_card

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "content" / "briefs" / "dollar-liquidity-and-the-won-2026-11-28.md"
PAGE = ROOT / "briefs" / "dollar-liquidity-and-the-won-2026-11-28" / "index.html"
JSONLD_RE = re.compile(r'<script\s+type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


class BriefBuilderTests(unittest.TestCase):
    def test_sample_source_has_no_dashes_and_enough_words(self):
        text = SAMPLE.read_text(encoding="utf-8")
        self.assertNotIn("\u2014", text)
        self.assertNotIn("\u2013", text)
        item = build_briefs._parse_front_matter(text, str(SAMPLE))
        words = re.findall(r"[A-Za-z0-9]+", re.sub(r"\{\{[^}]+\}\}", " ", item["body"]))
        self.assertGreaterEqual(len(words), 500)

    def test_em_dash_fails_closed(self):
        bad = "---\ntitle: Bad\ndate: 2026-11-28\ndescription: x\n---\n\nA line with an em dash \u2014 here.\n"
        with self.assertRaises(ValueError):
            build_briefs._parse_front_matter(bad, "bad.md")

    def test_shortcode_renders_svg_in_initial_html(self):
        state = json.loads((ROOT / "data" / "dashboard_state.json").read_text(encoding="utf-8"))
        html_out, has_embeds = build_briefs.render_markdown("{{regime-dial}}\n\n{{priced-in-map}}\n", state)
        self.assertTrue(has_embeds)
        self.assertIn('data-embed="regime-dial"', html_out)
        self.assertIn('data-embed="priced-in-map"', html_out)
        self.assertIn("<svg", html_out)
        self.assertIn("embed-compass-1", html_out)
        self.assertIn("embed-bubble-2", html_out)
        self.assertNotIn("\u2014", html_out)
        self.assertNotIn("\u2013", html_out)

    def test_built_pages_are_article_ssg_with_form_and_discovery(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn('rel="canonical" href="https://ryzm.app/briefs/dollar-liquidity-and-the-won-2026-11-28/"', page)
        self.assertIn('data-provider="substack"', page)
        self.assertIn(
            "https://ryzm.app/assets/og/briefs/dollar-liquidity-and-the-won-2026-11-28.png",
            page,
        )
        self.assertNotIn("regime-dial.png", page)
        self.assertIn('property="og:image:alt"', page)
        self.assertIn('name="twitter:description"', page)
        self.assertIn('property="article:published_time" content="2026-11-28T09:00:00+09:00"', page)
        self.assertIn('href="/briefs/" class="active"', page)
        self.assertNotIn("\u2014", page)
        self.assertNotIn("\u2013", page)
        types = set()
        for m in JSONLD_RE.finditer(page):
            doc = json.loads(m.group(1))
            types.add(doc.get("@type"))
        self.assertIn("Article", types)

        index = (ROOT / "briefs" / "index.html").read_text(encoding="utf-8")
        self.assertIn("/briefs/dollar-liquidity-and-the-won-2026-11-28/", index)
        self.assertIn('data-provider="substack"', index)

        sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://ryzm.app/briefs/", sitemap)
        self.assertIn("https://ryzm.app/briefs/dollar-liquidity-and-the-won-2026-11-28/", sitemap)

        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("https://ryzm.app/briefs/", llms)
        self.assertNotIn("ryzm9.wordpress.com", llms)

        rss = (ROOT / "rss.xml").read_text(encoding="utf-8")
        self.assertIn("https://ryzm.app/briefs/dollar-liquidity-and-the-won-2026-11-28/", rss)

        home = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/briefs/"', home)
        self.assertIn("Daily briefs archive", home)
        latest = home.split("<!-- home-latest-brief -->", 1)[1].split("<!-- /home-latest-brief -->", 1)[0]
        newest = max(json.loads((ROOT / "briefs" / "manifest.json").read_text(encoding="utf-8"))["items"], key=lambda x: x["date"])
        self.assertIn('href="%s"' % newest["path"], latest)
        self.assertNotIn("RYZM Daily Brief |", latest)
        self.assertNotIn("ap-room", home)

        page = (ROOT / "briefs" / "dollar-liquidity-and-the-won-2026-11-28" / "index.html").read_text(encoding="utf-8")
        self.assertIn('By <a href="/about/">RYZM</a>', page)
        self.assertIn('href="/regime-dial/">RYZM Regime Dial</a>', page)
        self.assertIn('"logo"', page)
        self.assertIn("data-ryzm-nav", page)

    def test_share_card_png_is_1200x630(self):
        rel = "assets/og/briefs/dollar-liquidity-and-the-won-2026-11-28.png"
        raw = base64.b64decode((ROOT / (rel + ".b64")).read_text(encoding="utf-8"))
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", raw[16:24]), (1200, 630))
        self.assertLess(len(raw), 900_000)
        item = build_briefs._parse_front_matter(SAMPLE.read_text(encoding="utf-8"), str(SAMPLE))
        lines = render_share_card.card_lines(item)
        self.assertEqual(len(lines), 3)
        self.assertIn("1,333.90", lines[2])
        with self.assertRaises(ValueError):
            render_share_card.card_lines({"card": "bad \u2013 dash"})


if __name__ == "__main__":
    unittest.main()
