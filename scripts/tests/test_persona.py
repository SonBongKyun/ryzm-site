"""Start here page, plain-words lines and the snapshot terms (2026-12-21 persona brief)."""
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "pipeline")]

import glossary  # noqa: E402
import news_home  # noqa: E402
import start_page  # noqa: E402
from pipeline import scoring  # noqa: E402


class Persona(unittest.TestCase):
    def test_every_quadrant_has_plain_words(self):
        self.assertEqual(set(glossary.REGIME_PLAIN), {q["id"] for q in scoring.QUADRANTS})

    def test_every_snapshot_term_is_explained(self):
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        ticker = news_home.between(home, "<!-- ticker -->", "<!-- /ticker -->")
        names = set(re.findall(r'<span class="ticker-item"><strong>([^<]+)</strong>', ticker))
        self.assertTrue(names)
        self.assertLessEqual(names, set(glossary.TERM))
        shown = news_home.quote_basis(ticker)
        self.assertEqual(shown.count('class="tk-term" title='), len(names & set(glossary.TERM)))
        self.assertIn('href="/start/#terms"', news_home.PRICE_LINKS)
        self.assertIn('id="terms"', (ROOT / "start/index.html").read_text(encoding="utf-8"))

    def test_start_page_links_exist(self):
        for _title, _desc, href in start_page.FRAMEWORKS:
            self.assertTrue((ROOT / href.strip("/") / "index.html").is_file(), href)
        for _title, href, _desc in start_page.READ:
            if href in ("/updates/", "/tools/"):  # built from the home page at deploy time
                continue
            self.assertTrue((ROOT / href.strip("/") / "index.html").is_file(), href)

    def test_start_page_matches_about(self):
        page = (ROOT / "start" / "index.html").read_text(encoding="utf-8")
        self.assertIn(start_page.meet_ryzm(), page)
        self.assertIn("illustrated character", page)
        self.assertNotRegex(page, "[\u2013\u2014]")


if __name__ == "__main__":
    unittest.main()
