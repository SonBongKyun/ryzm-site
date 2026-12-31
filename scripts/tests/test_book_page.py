"""Checks for the PRICED IN book landing page at /book/priced-in/."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "book" / "priced-in" / "index.html"
PLAY = "https://play.google.com/store/books/details?id=WT0XEgAAQBAJ"
TITLES = (
    "Why Can Good News Send Markets Lower?",
    "Which Interest Rate Are We Talking About?",
    "How Can a Safe Bond Lose Value?",
    "Why Can Long-Term Yields Rise After a Rate Cut?",
    "A method to take with you",
    "Sources and reading notes",
    "What Is the AI Boom Pricing In?",
)


class BookLandingPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PAGE.read_text(encoding="utf-8")

    def test_page_exists_with_canonical_and_og(self):
        self.assertTrue(PAGE.is_file())
        self.assertIn('rel="canonical" href="https://ryzm.app/book/priced-in/"', self.text)
        self.assertIn('property="og:url" content="https://ryzm.app/book/priced-in/"', self.text)
        self.assertIn('property="og:image" content="https://ryzm.app/assets/og/book-priced-in.png"', self.text)
        self.assertTrue((ROOT / "assets/og/book-priced-in.png.b64").is_file())
        self.assertTrue((ROOT / "assets/book/priced-in-cover.png.b64").is_file())
        self.assertTrue((ROOT / "assets/book/priced-in-rate-map.png.b64").is_file())
        self.assertTrue((ROOT / "assets/book/priced-in-reading-path.png.b64").is_file())

    def test_play_cta_and_facts(self):
        self.assertGreaterEqual(self.text.count(PLAY), 1)
        self.assertIn('href="%s" target="_blank" rel="noopener"' % PLAY, self.text)
        self.assertIn("Buy on Google Play", self.text)
        self.assertIn("Available on the U.S. Google Play Books store", self.text)
        self.assertIn("US$3.99", self.text)
        self.assertIn("110 pages (PDF)", self.text)
        self.assertIn("4 chapters + bonus", self.text)
        self.assertIn('"numberOfPages": 110', self.text)
        self.assertIn('"eligibleRegion": "US"', self.text)
        self.assertEqual(self.text.count('data-ryzm-event="book_buy_click"'), 2)
        self.assertIn('data-ryzm-event="book_preview_pdf_click"', self.text)
        self.assertIn('src="/_vercel/insights/script.js"', self.text)
        self.assertNotIn("101 pages", self.text)
        self.assertIn("October 2026", self.text)
        self.assertIn("English first edition", self.text)
        self.assertIn("free sample", self.text.lower())

    def test_toc_titles_match_the_epub(self):
        for title in TITLES:
            self.assertIn(title, self.text)

    def test_no_placeholders_forecasts_or_hash_hrefs(self):
        self.assertNotIn('href="#"', self.text)
        lower = self.text.lower()
        self.assertNotIn("coming soon", lower)
        self.assertNotIn("savepick", lower)
        self.assertNotIn("saveticker", lower)
        # Standalone x.com / twitter.com links, not host substrings.
        # The only X link allowed is the RYZM profile in the header and footer.
        self.assertIsNone(re.search(r'(?<![A-Za-z0-9])x\.com(?!/ryzm6121")', lower))
        self.assertIsNone(re.search(r'(?<![A-Za-z0-9])twitter\.com', lower))
        self.assertNotIn("\u2014", self.text)

    def test_sitemap_lists_the_page(self):
        sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://ryzm.app/book/priced-in/", sitemap)


if __name__ == "__main__":
    unittest.main()
