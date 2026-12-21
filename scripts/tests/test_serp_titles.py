"""Search-result titles for close pages (scripts/serp_titles.py). Fixed strings only, never live pages."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import serp_titles as s  # noqa: E402


class CloseTitles(unittest.TestCase):
    def test_korea_moves(self):
        cases = {
            "The KOSPI fell 6.16 percent to 4,697.51 as Samsung slid.": "KOSPI Close Nov 25, 2026: Falls 6.16% to 4,697.51 · RYZM",
            "The KOSPI closed at 6,384.24, down 241.69 points (-3.65%), its fourth decline.": "KOSPI Close Nov 25, 2026: Falls 3.65% to 6,384.24 · RYZM",
            "The KOSPI reversed a 2.95 percent drop to close up 0.59 percent at 5,039.69, while bonds rose.": "KOSPI Close Nov 25, 2026: Rises 0.59% to 5,039.69 · RYZM",
            "Foreign buying lifted the KOSPI 4.34 percent to 4,915.68 on fund hopes.": "KOSPI Close Nov 25, 2026: Rises 4.34% to 4,915.68 · RYZM",
            "The Bank of Korea raised its policy rate to 3.25 percent.": "KOSPI Close Nov 25, 2026: Korea Market Recap · RYZM",
        }
        for desc, want in cases.items():
            self.assertEqual(s.close_title("korea-close-november-25-2026", desc), want)

    def test_ambiguous_text_falls_back(self):
        slug = "korea-close-november-25-2026"
        self.assertEqual(s.close_title(slug, "The KOSPI fell 2% intraday but closed up 1%."),
                         "KOSPI Close Nov 25, 2026: Korea Market Recap · RYZM")
        self.assertEqual(s.close_title(slug, "The KOSPI fell and the KOSDAQ rallied to close up 2% at 850.00."),
                         "KOSPI Close Nov 25, 2026: Korea Market Recap · RYZM")

    def test_us_moves(self):
        slug = "us-close-december-9-2026"
        self.assertEqual(s.close_title(slug, "Yet the S&P 500 closed flat at 7,258.07 as Micron rose."),
                         "US Stock Market Close Dec 9, 2026: S&P 500 Flat · RYZM")
        self.assertEqual(s.close_title(slug, "Stock markets were open. The S&P 500 was down 0.1% at 7,807.24."),
                         "US Stock Market Close Dec 9, 2026: S&P 500 Falls 0.1% · RYZM")
        self.assertEqual(s.close_title(slug, "Nvidia fell 3 percent and dragged chip stocks lower."),
                         "US Stock Market Close Dec 9, 2026: S&P 500, Nasdaq, Dow · RYZM")

    def test_other_pages(self):
        self.assertIsNone(s.close_title("how-us-treasury-yields-affect-korean-equities", "The KOSPI fell 1 percent."))
        self.assertEqual(s.short_title("Prices Have Capitulated, Positioning Hasn’t: Hartnett’s Two Questions | November 21, 2026 · RYZM"),
                         "Prices Have Capitulated, Positioning Hasn’t: Hartnett’s Two Questions · RYZM")
        self.assertIsNone(s.short_title("Short title | November 21, 2026 · RYZM"))

    def test_set_title_escapes(self):
        page = '<title>x</title><meta property="og:title" content="x"><meta name="twitter:title" content="x">'
        out = s.set_title(page, "US Stock Market Close Dec 9, 2026: S&P 500 Flat · RYZM")
        self.assertEqual(out.count("S&amp;P 500"), 3)


if __name__ == "__main__":
    unittest.main()
