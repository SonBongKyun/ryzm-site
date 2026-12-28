"""Regression properties for problems that already reached production once.

Each test states a rule that must hold for every page or every row, not one
fixed example, so the same class of bug cannot come back in a new place.
"""
import html
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "node_modules", "scripts", ".vercel", "sources"}
HOME = ROOT / "index.html"

# Breaking and Feed tags allowed by the publishing tool (add_breaking.py TAGS).
TAXONOMY = {"Rates", "Funding", "FX", "Credit", "Korea", "Equities", "Tech", "Crypto", "Commodities", "Policy"}
INTERNAL_SOURCE_WORDS = ("save pick", "savepick", "세이브픽", "saveticker")


def html_pages():
    for p in sorted(ROOT.rglob("*.html")):
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        if p.parent == ROOT and re.fullmatch(r"google[0-9a-f]+\.html", p.name):
            continue
        yield p


def visible_text(raw):
    raw = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


class RegressionProperties(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = HOME.read_text(encoding="utf-8")

    def test_no_internal_source_name_in_any_visible_text(self):
        # Public pages name the original outlet only; the feed we read from stays internal.
        for p in html_pages():
            text = visible_text(p.read_text(encoding="utf-8")).lower()
            for word in INTERNAL_SOURCE_WORDS:
                self.assertNotIn(word, text, f"{p.relative_to(ROOT)}: shows '{word}'")

    def test_no_internal_address_in_what_a_browser_can_read(self):
        # The page source, stylesheets and data files are public too (operator, 2026-12-27).
        # The publisher stores an opaque key instead (src_key.py in its own tools).
        for p in [*html_pages(), *ROOT.glob("assets/**/*.css"), *ROOT.glob("assets/**/*.js"), *ROOT.glob("data/**/*.json")]:
            self.assertNotRegex(p.read_text(encoding="utf-8").lower(), "saveticker|savepick", p.relative_to(ROOT))

    def test_breaking_and_feed_rows_are_unique(self):
        # data-src is the duplicate key used by the publisher; a repeat means a double post.
        rows = re.findall(r'<li data-src="([^"]+)">', self.home)
        cards = re.findall(r'<article class="card" data-cat="[^"]*" data-src="([^"]+)">', self.home)
        self.assertGreater(len(rows), 0)
        self.assertEqual(len(rows), len(set(rows)), "duplicate Breaking row")
        self.assertEqual(len(cards), len(set(cards)), "duplicate Feed card")

    def test_headlines_have_no_trailing_period_or_em_dash(self):
        heads = re.findall(r"<summary>(.*?)</summary>", self.home, re.S)
        heads += re.findall(r'<article class="card"[^>]*>.*?<h3>(.*?)</h3>', self.home, re.S)
        self.assertGreater(len(heads), 0)
        for h in heads:
            h = html.unescape(re.sub(r"<[^>]+>", "", h)).strip()
            self.assertFalse(h.endswith("."), f"headline ends with a period: {h}")
            self.assertNotIn("—", h, f"em dash in headline: {h}")

    def test_feed_tags_stay_in_taxonomy(self):
        cats = set(re.findall(r'<article class="card" data-cat="([^"]*)"', self.home))
        tags = set(re.findall(r'<span class="tag [a-z]+">([^<]+)</span>', self.home))
        self.assertLessEqual(cats, TAXONOMY, f"unknown Feed category: {cats - TAXONOMY}")
        self.assertLessEqual(tags, TAXONOMY, f"unknown Breaking tag: {tags - TAXONOMY}")

    def test_home_has_no_placeholder_controls(self):
        text = visible_text(self.home).lower()
        for phrase in ("coming later", "coming soon", "not open yet", "lorem ipsum"):
            self.assertNotIn(phrase, text, f"home shows placeholder '{phrase}'")

    def test_home_never_says_the_source_text_was_cut_off(self):
        # A missing detail is left out, not explained. "us" is matched in lower case only,
        # so "available to US companies" is fine.
        text = visible_text(self.home)
        self.assertNotRegex(text, r"\bavailable to us\b", "home says the text was 'available to us'")
        self.assertNotRegex(text, r"(?i)\bcuts off before\b", "home says the text 'cuts off before'")

    def test_no_page_shows_an_unfinished_feature(self):
        for p in html_pages():
            text = " ".join(html.unescape(p.read_text(encoding="utf-8")).lower().split())
            for phrase in ("discussion opens soon", "pricing coming soon"):
                self.assertNotIn(phrase, text, f"{p.relative_to(ROOT)}: shows '{phrase}'")

    def test_home_latest_brief_is_newest_korea_brief(self):
        manifest = ROOT / "briefs" / "manifest.json"
        items = json.loads(manifest.read_text(encoding="utf-8")).get("items") or []
        if not items:
            self.skipTest("no Korea Bridge briefs yet")
        newest = max(items, key=lambda x: x["date"])
        block = self.home.split("<!-- home-latest-brief -->", 1)[1].split("<!-- /home-latest-brief -->", 1)[0]
        self.assertIn('href="%s"' % newest["path"], block)

    def test_search_console_verification_file_is_kept(self):
        # Deleting it drops Search Console ownership for https://ryzm.app/.
        files = sorted(ROOT.glob("google*.html"))
        self.assertTrue(files, "Search Console verification file is missing")
        for f in files:
            self.assertEqual(f.read_text(encoding="utf-8").strip(), "google-site-verification: %s" % f.name)

    def test_mobile_nav_script_never_duplicated(self):
        for p in html_pages():
            n = p.read_text(encoding="utf-8").count("data-ryzm-nav")
            self.assertLessEqual(n, 1, f"{p.relative_to(ROOT)}: nav script added {n} times")


if __name__ == "__main__":
    unittest.main()


class SubscribePromise(unittest.TestCase):
    def test_no_weekly_cadence_promise(self):
        # The list receives several Substack posts a week; pages must not promise one email a week.
        for p in html_pages():
            text = visible_text(p.read_text(encoding="utf-8")).lower()
            for phrase in ("one email a week", "weekly ryzm brief", "free weekly brief"):
                self.assertNotIn(phrase, text, f"{p.relative_to(ROOT)}: promises '{phrase}'")

    def test_the_email_does_not_carry_the_market_desk(self):
        # Substack sends true stories and, from December 28, 2026, a short Monday market note. Briefs, closes and frameworks stay on the site.
        for p in html_pages():
            text = visible_text(p.read_text(encoding="utf-8")).lower()
            for phrase in ("free market brief", "market closes and frameworks as we publish", "new briefs by email", "market reads by email",
                           "frameworks. by email", "funding, fx and korea. by email"):
                self.assertNotIn(phrase, text, f"{p.relative_to(ROOT)}: promises '{phrase}'")
