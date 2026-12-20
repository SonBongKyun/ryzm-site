"""The key cards and the headline parser of the news-first home."""
from datetime import datetime
import tempfile
import unittest
from pathlib import Path

import news_home


def row(i, stamp, tag, url=None):
    return {"id": url or "https://www.saveticker.com/news#news_%d" % i, "stamp": stamp, "tag": tag, "head": "H%d" % i,
            "more": "", "source": "", "day": stamp.split(",")[0], "clock": "00:00"}


ROWS = [row(1, "Dec 20, 09:00 KST", "Tech"), row(2, "Dec 20, 08:00 KST", "Equities"), row(3, "Dec 20, 07:00 KST", "Rates"),
        row(4, "Dec 20, 06:00 KST", "Korea", "https://en.yna.co.kr/view/A1"), row(5, "Dec 18, 06:00 KST", "Rates")]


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


if __name__ == "__main__":
    unittest.main()
