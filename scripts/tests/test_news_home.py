"""The key cards and the headline parser of the news-first home."""
from datetime import datetime
from pathlib import Path
import re
import tempfile
import unittest

import news_home


def row(i, stamp, tag, url=None):
    return {"id": url or "https://www.saveticker.com/news#news_%d" % i, "stamp": stamp, "tag": tag, "head": "H%d" % i,
            "more": "", "source": "", "day": stamp.split(",")[0], "clock": "00:00"}


ROWS = [row(1, "Dec 20, 09:00 KST", "Tech"), row(2, "Dec 20, 08:00 KST", "Equities"), row(3, "Dec 20, 07:00 KST", "Rates"),
        row(4, "Dec 20, 06:00 KST", "Korea", "https://en.yna.co.kr/view/A1"), row(5, "Dec 18, 06:00 KST", "Rates")]


class OriginalReports(unittest.TestCase):
    def test_only_a_publisher_address_is_a_link(self):
        for address in ("", None, "news_12", "https://www.saveticker.com/news#news_1", "https://saveticker.com/a", "https://saveticker.com./a", "https://ryzm.app/x/",
                        "http://example.com/a", "javascript:alert(1)", 'https://example.com/"onclick=1', "https://[broken"):
            self.assertEqual(news_home.original_link(address), "", address)
        self.assertIn('href="https://en.yna.co.kr/view/A1?a=1&amp;b=2"', news_home.original_link("https://en.yna.co.kr/view/A1?a=1&amp;b=2"))
        self.assertIn('href="https://www.wsj.com/a"', news_home.original_link("https://www.wsj.com/a?mod=rss"))

    def test_the_link_stands_before_the_ryzm_view(self):
        card = '<article class="card" data-src="%s"><h3>H</h3><p class="summary">S</p>%s</article>'
        view = '<p class="ryzm-view">V</p>'
        made = news_home.link_cards(card % ("https://www.cnbc.com/a", view) + card % ("https://www.saveticker.com/news#1", view) + card % ("https://www.cnbc.com/b", ""))
        self.assertEqual(made.count("n-orig"), 2)
        self.assertLess(made.index("n-orig"), made.index("ryzm-view"))
        self.assertTrue(made.endswith("</p></article>"))


class KeyNews(unittest.TestCase):
    def test_picks_lead_then_core_topics_then_newest(self):
        self.assertEqual(news_home.key_rows(ROWS, ["news_2"]), [1, 2, 3])
        self.assertEqual(news_home.key_rows(ROWS, []), [2, 3, 0])
        self.assertEqual(news_home.key_rows(ROWS, ["https://en.yna.co.kr/view/A1", "news_1", "news_2"]), [3, 0, 1])

    def test_an_old_or_unknown_pick_is_ignored(self):
        self.assertEqual(news_home.key_rows(ROWS, ["news_5", "news_77", ""]), [2, 3, 0])

    def test_a_short_id_never_matches_a_longer_one(self):
        self.assertEqual(news_home.key_rows([row(12, "Dec 20, 09:00 KST", "Tech"), row(2, "Dec 20, 08:00 KST", "Tech")], ["news_2"]), [1, 0])

    def test_december_rows_read_in_january_are_a_few_hours_old(self):
        gap = lambda old, new, year: news_home.hours_behind({"stamp": old}, {"stamp": new}, datetime(year, 3, 1))  # noqa: E731
        self.assertEqual(gap("Dec 31, 23:00 KST", "Jan 1, 01:00 KST", 2027), 2)
        self.assertEqual(gap("Feb 28, 02:00 KST", "Mar 1, 01:00 KST", 2027), 23)
        self.assertEqual(gap("Feb 29, 02:00 KST", "Mar 1, 01:00 KST", 2028), 23)
        self.assertEqual(gap("soon", "Mar 1, 01:00 KST", 2027), 0)

    def test_a_fresh_pick_counts_anywhere_in_the_list(self):
        rows = [row(i, "Dec 20, 09:00 KST", "Tech") for i in range(30)]
        self.assertEqual(news_home.key_rows(rows, ["news_25"]), [25, 0, 1])

    def test_a_missing_or_broken_picks_file_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(news_home.load_picks(root), [])
            (root / "data").mkdir()
            for text in ("", "[]", '{"ids": null}', '{"ids": [3]}'):
                (root / "data/key_news.json").write_text(text, encoding="utf-8")
                self.assertEqual(news_home.load_picks(root), [], text)

    def test_every_topic_has_its_own_readable_card_color(self):
        css = (Path(__file__).resolve().parents[2] / "assets/css/palette.css").read_text(encoding="utf-8")
        colors = {"Policy": ("#3d4450", "#fff8ea")}  # the default of .key
        self.assertIn("--fill: #3d4450; --ink: #fff8ea;", css)
        for name, fill, ink in re.findall(r'\.key\[data-cat="(\w+)"\] \{ --fill: (#\w{6});(?: --ink: (#\w{6});)? \}', css):
            colors[name] = (fill, ink or "#fff8ea")
        self.assertEqual(set(colors), set(news_home.CATEGORIES))
        self.assertEqual(len({fill for fill, _ in colors.values()}), len(colors))

        for name, fill, ink in re.findall(r'\.key\[data-fill="([\w-]+)"\] \{ --fill: (#\w{6});(?: --ink: (#\w{6});)? \}', css):
            colors[name] = (fill, ink or "#fff8ea")
        self.assertEqual(len(colors), len(news_home.CATEGORIES) + 6)

        def light(color, shade=1.0):
            parts = [int(color[i:i + 2], 16) / 255 * shade for i in (1, 3, 5)]
            parts = [p / 12.92 if p <= .04045 else ((p + .055) / 1.055) ** 2.4 for p in parts]
            return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]
        for name, (fill, ink) in colors.items():
            for shade in (1, .86):  # the card, and the darker topic label on it
                high, low = sorted((light(fill, shade), light(ink)), reverse=True)
                self.assertGreaterEqual((high + .05) / (low + .05), 4.5, name)


if __name__ == "__main__":
    unittest.main()
