"""Ticker basis labels and the two timestamps (no network)."""
import json
import re
import sys
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import update_ticker as ut  # noqa: E402
from pipeline import common as c  # noqa: E402

KST = timezone(timedelta(hours=9))


def ts(h, m, tz=KST, day=2):
    return int(datetime(2026, 12, day, h, m, tzinfo=tz).timestamp())


class BasisLabels(unittest.TestCase):
    def test_kospi_close_only_at_or_after_1530(self):
        self.assertEqual(ut.yahoo_basis("KOSPI", ts(15, 32), 32400), "close")
        self.assertEqual(ut.yahoo_basis("KOSPI", ts(15, 30), 32400), "close")
        self.assertEqual(ut.yahoo_basis("KOSPI", ts(14, 10), 32400), "delayed")

    def test_kospi_uses_exchange_clock_not_utc(self):
        # 15:32 KST is 06:32 UTC; the exchange offset decides, so a +0 offset reads as 06:32
        self.assertEqual(ut.yahoo_basis("KOSPI", ts(15, 32), 0), "delayed")

    def test_usdkrw_seoul_close_only_at_the_1530_mark(self):
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(15, 30), 0), "Seoul close")
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(15, 33, KST), 32400), "Seoul close")
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(19, 6), 0), "delayed")
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(16, 51), 0), "delayed")
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(15, 29), 0), "delayed")

    def test_usdkrw_says_weekend_while_the_market_is_closed(self):
        utc = timezone.utc
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(3, 30, utc, 20), 0), "weekend")   # Sunday noon in Seoul
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(12, 0, utc, 19), 0), "weekend")
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(20, 0, utc, 18), 0), "delayed")   # Friday in New York
        self.assertEqual(ut.yahoo_basis("USD/KRW", ts(0, 30, utc, 21), 0), "delayed")   # Monday in Seoul

    def test_currency_hours_follow_new_york(self):
        utc = timezone.utc
        at = lambda *t: int(datetime(*t, tzinfo=utc).timestamp())  # noqa: E731
        shut = lambda *t: c.fx_shut(at(*t))  # noqa: E731
        winter, summer = datetime(2026, 12, 18, 22, tzinfo=utc), datetime(2026, 7, 17, 21, tzinfo=utc)
        for t, want in (((2026, 12, 18, 21, 59), None), ((2026, 12, 18, 22, 0), winter), ((2026, 12, 20, 21, 59), winter), ((2026, 12, 20, 22, 0), None),
                        ((2026, 7, 17, 20, 59), None), ((2026, 7, 17, 21, 0), summer), ((2026, 7, 19, 20, 59), summer), ((2026, 7, 19, 21, 0), None),
                        ((2026, 3, 8, 12, 0), datetime(2026, 3, 6, 22, tzinfo=utc)), ((2026, 3, 8, 21, 0), None),       # the clocks change this Sunday
                        ((2026, 11, 1, 12, 0), datetime(2026, 10, 30, 21, tzinfo=utc)), ((2026, 11, 1, 21, 30), datetime(2026, 10, 30, 21, tzinfo=utc))):
            self.assertEqual(shut(*t), want, t)

    def test_a_weekend_shows_the_last_trade_of_friday(self):
        utc = timezone.utc
        def answer(bars):
            return json.dumps({"chart": {"result": [{"timestamp": [b[0] for b in bars], "indicators": {"quote": [{"close": [b[1] for b in bars]}]}}]}})
        bars = [(ts(20, 45, utc, 18), 1341.0), (ts(21, 45, utc, 18), 1342.98), (ts(21, 59, utc, 18), None), (ts(22, 0, utc, 18), 1347.0), (ts(5, 0, utc, 20), 1347.0)]
        shut = c.fx_shut(ts(12, 0, utc, 19))
        with mock.patch.object(c, "get", return_value=answer(bars)):
            self.assertEqual(c.last_trade("KRW%3DX", shut), 1342.98)
        with mock.patch.object(c, "get", return_value=answer(bars[3:])), self.assertRaises(ValueError):  # the caller keeps the previous value
            c.last_trade("KRW%3DX", shut)

    def test_a_weekend_quote_belongs_to_friday(self):
        utc = timezone.utc
        for day, hour, want in ((18, 20, "2026-12-18"), (19, 12, "2026-12-18"), (20, 21, "2026-12-18"), (20, 22, "2026-12-21"), (21, 1, "2026-12-21")):
            self.assertEqual(c.fx_day(ts(hour, 0, utc, day), 0), want)

    def test_history_keeps_friday_over_a_weekend_quote(self):
        utc = timezone.utc
        def history(friday, last, price, found=True):
            days = [(ts(0, 0, utc, 17), 1344.0)] + ([(ts(0, 0, utc, 18), 1343.0)] if friday else []) + [(last, price)]
            data = json.dumps({"chart": {"result": [{"meta": {"gmtoffset": 0}, "timestamp": [d[0] for d in days], "indicators": {"quote": [{"close": [d[1] for d in days]}]}}]}})
            with mock.patch.object(c, "get", return_value=data), mock.patch.object(c, "last_trade", side_effect=[1342.98] if found else ValueError):
                return c.yahoo("KRW%3DX")[-1]
        self.assertEqual(history(True, ts(6, 0, utc, 20), 1347.0), ("2026-12-18", 1342.98))
        self.assertEqual(history(True, ts(6, 0, utc, 20), 1347.0, found=False), ("2026-12-18", 1343.0))
        self.assertEqual(history(True, ts(22, 30, utc, 18), 1347.0), ("2026-12-18", 1342.98))
        with self.assertRaises(ValueError):  # a history without its last day is no history: the saved one stays
            history(False, ts(22, 30, utc, 18), 1347.0, found=False)
        with self.assertRaises(ValueError):
            history(False, ts(6, 0, utc, 20), None, found=False)
        self.assertEqual(history(False, ts(6, 0, utc, 20), None), ("2026-12-18", 1342.98))
        self.assertEqual(history(False, ts(22, 30, utc, 18), 1347.0), ("2026-12-18", 1342.98))
        self.assertEqual(history(True, ts(22, 0, utc, 20), 1350.0), ("2026-12-21", 1350.0))

    def test_the_dashboard_ignores_a_quote_from_a_closed_market(self):
        from pipeline import prepare
        days = [datetime(2026, 12, 18) - timedelta(days=n) for n in range(60, -1, -1)]
        full = {"series": [{"key": "USDKRW", "node_id": "asia_early_signal", "label": "USD/KRW", "unit": "pct", "source": "Y", "source_url": "https://example.com",
                            "history": [{"date": d.strftime("%Y-%m-%d"), "value": 1300.0 + n % 7} for n, d in enumerate(days) if d.weekday() < 5]}]}
        made = lambda day: json.dumps(prepare.code_items(full, {"items": {"USDKRW": {"date": day, "value": 1347.0}}}))  # noqa: E731
        self.assertNotIn("1,347", made("2026-12-20"))
        self.assertIn("1,347", made("2026-12-21"))

    def test_dxy_is_always_delayed(self):
        self.assertEqual(ut.yahoo_basis("DXY", ts(15, 32), -18000), "delayed")


class RenderedBlock(unittest.TestCase):
    NOW = datetime(2026, 12, 2, 16, 51, tzinfo=KST)

    def block(self):
        items = [("US2Y", "4.84%", "Dec 1"), ("SOFR", "4.03%", "Nov 30"),
                 ("USD/KRW", "1,326.2", "Dec 2", "delayed"), ("KOSPI", "5,348.86 +1.2%", "Dec 2", "close")]
        return ut.render(items, "\n", now=self.NOW)

    def test_only_market_data_items_get_a_basis_label(self):
        b = self.block()
        self.assertIn('<em>Dec 1</em></span>', b)           # Treasury keeps just its date
        self.assertIn('<em>Nov 30</em></span>', b)          # SOFR too
        self.assertIn('<em>Dec 2</em> <small class="tk-basis">delayed</small></span>', b)
        self.assertIn('<small class="tk-basis">close</small>', b)

    def test_stamp_says_prices_updated(self):
        self.assertIn('ticker-stamp">Prices updated Dec 2 16:51 KST</span>', self.block())

    def test_parsers_still_read_the_block(self):
        text = "<!-- ticker -->" + self.block() + "\n<!-- /ticker -->"
        items, stamp = c.read_ticker(text)
        self.assertEqual(stamp, "Dec 2 16:51 KST")
        self.assertEqual(items["KOSPI"]["date_label"], "Dec 2")
        self.assertAlmostEqual(items["KOSPI"]["value"], 5348.86)
        self.assertAlmostEqual(items["USDKRW"]["value"], 1326.2)
        self.assertNotIn("delayed", items["USDKRW"]["display"])

    def test_old_stamp_wording_still_parses(self):
        old = '<!-- ticker --><span class="ticker-item ticker-stamp">Updated Nov 27 15:40 KST</span><!-- /ticker -->'
        self.assertEqual(c.read_ticker(old)[1], "Nov 27 15:40 KST")


class HomeTimestamps(unittest.TestCase):
    def setUp(self):
        self.home = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_home_ticker_block_uses_the_new_labels(self):
        blk = re.search(r"<!-- ticker -->(.*?)<!-- /ticker -->", self.home, re.S).group(1)
        self.assertRegex(blk, r'ticker-stamp">Prices updated [A-Z][a-z]{2} \d+ \d\d:\d\d KST</span>')
        labels = re.findall(r'<strong>([^<]+)</strong>[^<]*<em>[^<]+</em>(?: <small class="tk-basis">([^<]+)</small>)?</span>', blk)
        got = dict(labels)
        for k in ("US2Y", "US10Y", "SOFR", "ON RRP"):
            self.assertEqual(got[k], "", k)
        self.assertIn(got["USD/KRW"], ("Seoul close", "delayed", "weekend"))
        self.assertIn(got["KOSPI"], ("close", "delayed"))
        self.assertEqual(got["DXY"], "delayed")

    def test_market_read_stamp_says_dial_computed(self):
        self.assertRegex(self.home, r'class="mr-stamp">Dial computed [A-Z][a-z]{2} \d+ \d\d:\d\d KST')

    def test_dashboard_js_accepts_both_stamp_wordings(self):
        js = (ROOT / "assets" / "js" / "dashboard.js").read_text(encoding="utf-8")
        self.assertIn("(?:Prices\\s+)?updated", js)


if __name__ == "__main__":
    unittest.main()
