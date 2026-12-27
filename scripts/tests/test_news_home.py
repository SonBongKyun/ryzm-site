"""The key cards and the headline parser of the news-first home."""
from datetime import datetime
import json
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


class Addresses(unittest.TestCase):
    def test_a_wire_row_keeps_the_address_it_had_and_shows_no_link(self):
        li = '<ul class="breaking-list"><li data-src="%s"><span class="b-time">Dec 20, 09:00 KST</span><span class="tag ink">Tech</span><span class="b-head">H</span></li></ul>'
        old = news_home.rows_of(li % "https://www.saveticker.com/news#news_1")[0]["key"]
        self.assertEqual(old, "n-409e6f533f")
        self.assertEqual(news_home.rows_of(li % old)[0]["key"], old)
        self.assertEqual(news_home.original_link(old), "")
        self.assertNotEqual(news_home.rows_of(li % "n-409e6f533fx")[0]["key"], old)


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


class PriceChanges(unittest.TestCase):
    NOW = datetime(2026, 12, 25, 12)
    ROW = '<span class="ticker-item"><strong>%s</strong> %s <em>%s</em></span>'
    KEYS = {"ON RRP": "ONRRP", "USD/KRW": "USDKRW"}

    def history(self, label, unit, *readings, read="2026-12-25T08:50+09:00", held=()):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "data").mkdir()
            (Path(tmp) / "data/snapshot_history.json").write_text(json.dumps({"series": [{
                "key": self.KEYS.get(label, label), "label": label, "unit": unit, "last_success": read, "held": list(held),
                "history": [{"date": d, "value": v} for d, v in readings]}]}), encoding="utf-8")
            return news_home.load_history(Path(tmp))

    def move(self, label, shown, day, unit, *readings, now=None, **more):
        return news_home.change(label, shown, day, self.history(label, unit, *readings, **more), now or self.NOW)

    def test_the_move_is_against_the_trading_day_before_the_day_shown(self):
        rates = (("2026-12-22", 4.85), ("2026-12-23", 4.86), ("2026-12-24", 4.85))
        self.assertEqual(self.move("US2Y", "4.85%", "Dec 24", "bp", *rates), ("-1bp", "Dec 23"))
        self.assertEqual(self.move("US2Y", "4.86%", "Dec 23", "bp", *rates), ("+1bp", "Dec 22"))
        self.assertEqual(self.move("USD/KRW", "1,333.6", "Dec 24", "pct", ("2026-12-23", 1336.33), ("2026-12-24", 1300.0)), ("-0.2%", "Dec 23"))

    def test_a_missing_day_gives_no_move_instead_of_a_wrong_sign(self):
        self.assertIsNone(self.move("USD/KRW", "1,333.6", "Dec 24", "pct", ("2026-12-22", 1331.51)))  # Dec 23 is gone: +0.2% for a fall
        self.assertIsNone(self.move("US2Y", "4.85%", "Dec 24", "bp", ("2026-12-22", 4.86)))

    def test_weekends_and_holidays_are_not_missing_days(self):
        self.assertEqual(self.move("US2Y", "4.90%", "Dec 28", "bp", ("2026-12-24", 4.85), now=datetime(2026, 12, 29)), ("+5bp", "Dec 24"))
        self.assertEqual(self.move("US2Y", "4.90%", "Jan 4", "bp", ("2026-12-31", 4.85), now=datetime(2027, 1, 5)), ("+5bp", "Dec 31"))
        self.assertEqual(self.move("US10Y", "4.90%", "Oct 13", "bp", ("2026-10-09", 4.85), now=datetime(2026, 10, 14)), ("+5bp", "Oct 9"))
        self.assertEqual(self.move("US10Y", "4.90%", "Nov 12", "bp", ("2026-11-10", 4.85), now=datetime(2026, 11, 13)), ("+5bp", "Nov 10"))
        self.assertEqual(self.move("USD/KRW", "1,340.0", "Dec 28", "pct", ("2026-12-24", 1333.0), now=datetime(2026, 12, 28)), ("+0.5%", "Dec 24"))

    def test_only_a_sure_holiday_may_be_skipped(self):
        # US yields came out on Good Friday 2026, and Seoul trades on US holidays.
        self.assertIsNone(self.move("US10Y", "4.31%", "Apr 6", "bp", ("2026-04-02", 4.28), now=datetime(2026, 4, 7)))
        self.assertIsNone(self.move("KOSPI", "5,000.00", "Nov 12", "pct", ("2026-11-10", 4900.0), now=datetime(2026, 11, 13)))

    def test_a_price_the_source_has_dropped_is_no_base(self):
        self.assertIsNone(self.move("USD/KRW", "1,333.6", "Dec 24", "pct", ("2026-12-23", 1331.5), held=["2026-12-23"]))

    def test_a_price_stored_in_the_middle_of_its_day_is_no_base(self):
        for read, wanted in (("2026-12-24T06:30+09:00", None), ("2026-12-24T07:00+09:00", ("+0.2%", "Dec 23"))):  # 17:00 in New York
            self.assertEqual(self.move("USD/KRW", "1,333.6", "Dec 24", "pct", ("2026-12-23", 1331.5), read=read), wanted, read)
        day = ("2026-07-07", 1300.0), ("2026-07-08", 1310.0)
        for read, wanted in (("2026-07-08T08:50+09:00", None), ("2026-07-09T08:50+09:00", ("+0.8%", "Jul 8")), (None, None), ("soon", None)):
            self.assertEqual(self.move("USD/KRW", "1,320.0", "Jul 9", "pct", *day, now=datetime(2026, 7, 9), read=read), wanted, read)

    def test_on_rrp_uses_the_unrounded_reading(self):
        self.assertEqual(self.move("ON RRP", "$0.85bn", "Dec 24", "usd_bn", ("2026-12-23", 1.415), ("2026-12-24", 0.85)), ("-0.57bn", "Dec 23"))
        self.assertEqual(self.move("ON RRP", "$12bn", "Sep 30", "usd_bn", ("2026-09-29", 11.446), ("2026-09-30", 11.539), now=datetime(2026, 10, 1)), ("+0.09bn", "Sep 29"))
        self.assertIsNone(self.move("ON RRP", "$0.26bn", "Dec 22", "usd_bn", ("2026-12-21", 0.296)))  # -0.04 from rounded numbers, -0.03 in fact
        self.assertIsNone(self.move("ON RRP", "$12bn", "Sep 30", "usd_bn", ("2026-09-29", 11.446), now=datetime(2026, 10, 1)))
        self.assertIsNone(self.move("ON RRP", "$0.85bn", "Dec 24", "usd_bn", ("2026-12-23", 0.9), ("2026-12-24", 0.95)))  # two answers for one day
        self.assertIsNone(self.move("ON RRP", "$1.41bn", "Dec 24", "usd_bn", ("2026-12-23", 0.9), ("2026-12-24", 1.419)))

    def test_no_move_has_no_sign(self):
        self.assertEqual(self.move("US2Y", "4.85%", "Dec 24", "bp", ("2026-12-23", 4.85)), ("0bp", "Dec 23"))
        self.assertEqual(self.move("DXY", "106.05", "Dec 24", "pct", ("2026-12-23", 106.06)), ("0.0%", "Dec 23"))
        self.assertIn('tk-ch">0.0%<', news_home.with_changes(self.ROW % ("KOSPI", "5,300.10 -0.0%", "Dec 24"), {}))

    def test_an_unknown_reading_gives_no_move(self):
        for shown, day, unit, readings in (("4.85%", "Dec 24", "bp", ()), ("4.85%", "Dec 24", "bp", (("2026-12-24", 4.8),)), ("4.85%", "Dec 24", "bp", (("2026-12-11", 4.8),)),
                                           ("n/a", "Dec 24", "bp", (("2026-12-23", 4.8),)), ("4.85%", "soon", "bp", (("2026-12-23", 4.8),)), ("4", "Dec 24", "level", (("2026-12-23", 4.8),)),
                                           ("4", "Dec 24", "pct", (("2026-12-23", 0.0),))):
            self.assertIsNone(self.move("US2Y", shown, day, unit, *readings), (shown, day, unit))
        self.assertIsNone(news_home.change("GOLD", "4", "Dec 24", {}, self.NOW))

    def test_a_bad_reading_is_left_out(self):
        bad = ((None, 4.0), ("2026-12-00", 4.0), ("soon", 4.0), ("2026-12-24", None), ("2026-12-24", "x"), ("2026-12-24", float("nan")), (7, 4.0))
        self.assertEqual(self.move("US2Y", "4.85%", "Dec 24", "bp", *bad, ("2026-12-23", 4.86)), ("-1bp", "Dec 23"))
        self.assertIsNone(self.move("US2Y", "4.85%", "Dec 24", "bp", *bad))

    def test_the_price_row_keeps_every_value_date_and_basis(self):
        raw = "\n".join(self.ROW % x for x in (("US2Y", "4.85%", "Dec 24"), ("KOSPI", "5,246.43 +0.4%", "Dec 24"), ("GOLD", "4,000", "Dec 24")))
        plain = news_home.quote_basis(raw)
        made = news_home.with_changes(plain, {**self.history("US2Y", "bp", ("2026-12-23", 4.86)), **self.history("KOSPI", "pct", ("2026-12-23", 1.0))}, self.NOW)
        self.assertIn('4.85% <span class="tk-ch" title="Change from Dec 23">-1bp</span> <em>Dec 24</em> <small class="tk-basis">official</small>', made)
        self.assertIn('5,246.43 <span class="tk-ch">+0.4%</span> <em>Dec 24</em>', made)  # its own number, never a second one
        self.assertIn("4,000 <em>Dec 24</em>", made)
        self.assertEqual(re.sub(r' <span class="tk-ch"[^>]*>[^<]*</span>', "", made), plain.replace(" +0.4%", ""))
        self.assertEqual(news_home.with_changes(self.ROW % ("US2Y", "4.85%", "Dec 24"), {}), self.ROW % ("US2Y", "4.85%", "Dec 24"))

    def test_a_missing_or_broken_history_file_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(news_home.load_history(root), {})
            (root / "data").mkdir()
            for text in ("", "[]", "{}", '{"series": 4}', '{"series": [3]}', '{"series": [{"label": "US2Y"}]}'):
                (root / "data/snapshot_history.json").write_text(text, encoding="utf-8")
                self.assertEqual(news_home.load_history(root), {}, text)


class Headlines(unittest.TestCase):
    def test_marks_never_change_the_words(self):
        for head in ("Fed cuts 25bp to 3.75% as won hits 1,480 won", "S&amp;P 500 &#39;s 5% rise", "H200 and 5G in 2027", "A $1.2 trillion plan, €30 bond, 150 trillion yen",
                     'A <a href="/x/?a=50%">50%</a> stake'):
            self.assertEqual(re.sub(r"</?mark[^>]*>", "", news_home.marked(head)), head)
        self.assertEqual(news_home.marked("Up 1.5% and 2.5% and 3.5%").count("<mark"), 2)
        self.assertEqual(re.findall(r"<mark[^>]*>(.*?)</mark>", news_home.marked("A $1.2 trillion plan of 150 trillion yen")), ["$1.2 trillion", "150 trillion yen"])
        for quiet in ("H200 and 5G in 2027", "S&amp;P 500 closes higher", 'A <a href="/x/?a=50%">link</a>'):
            self.assertNotIn("<mark", news_home.marked(quiet), quiet)

    def names(self, *heads):
        made = [dict(row(i, "Dec 20, 09:00 KST", "Tech"), head=h) for i, h in enumerate(heads)]
        return re.findall(r'data-q="([^"]+)"><span>([^<]+)</span> <i>(\d+)<', news_home.topic_row(made))

    def test_a_name_counts_what_the_search_box_finds(self):
        self.assertEqual(self.names("Nvidia up", "China &amp; NVIDIA", "Nvidia chip", "China"), [("nvidia", "Nvidia", "3")])
        self.assertEqual(self.names("One chip", "Chips", "Chipmaker"), [("chip", "Chips", "3")])
        self.assertEqual(self.names("Oil", "Oil up", "Oil down", "Turmoil"), [])  # the box would also show the last one
        self.assertEqual(self.names("a", "b"), [])

    def test_ryzm_blocks_follow_the_first_headlines(self):
        for n in (1, 5, 30):
            made = news_home.day_list([dict(row(i, "Dec 20, 09:00 KST", "Tech"), key="n-%d" % i) for i in range(n)], "BLOCK")
            self.assertEqual(made.count("BLOCK"), 1)
            self.assertEqual(made[:made.index("BLOCK")].count("data-cat"), min(n, news_home.BREAK))
        self.assertNotIn("n-break", news_home.day_list([dict(row(1, "Dec 20, 09:00 KST", "Tech"), key="n-1")]))

    def test_a_row_carries_its_moment_for_other_clocks(self):
        self.assertRegex(news_home.list_row(0, dict(row(1, "Dec 20, 09:05 KST", "Tech"), key="n-1", clock="09:05")), r'<time datetime="20\d\d-12-20T09:05\+09:00">09:05</time>')
        self.assertIn("<time>", news_home.list_row(0, dict(row(1, "soon, now", "Tech"), key="n-1")))


if __name__ == "__main__":
    unittest.main()
