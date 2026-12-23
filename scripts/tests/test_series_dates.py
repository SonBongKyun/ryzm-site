"""A refresh never moves a series back in time (the Dec 22 -> Dec 21 SOX case of Dec 23, 2026)."""
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import update_ticker as ut  # noqa: E402
from pipeline import aggregate, check, common as c, prepare, render, sessions as s, snapshot  # noqa: E402

KST = c.KST
RUN = datetime(2026, 12, 23, 15, 51, tzinfo=KST)   # the run that published Dec 21
SOX_OLD = [("2026-12-18", 10194.41), ("2026-12-21", 10125.62), ("2026-12-22", 9662.63)]


def weekdays(n, end=date(2026, 12, 22)):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out[::-1]


def yahoo_answer(closes, price, quoted, off=-18000, period=("2026-12-23T09:30", "2026-12-23T16:00")):
    """closes: [(ISO day, close or None)], quoted: exchange-local datetime of the last trade."""
    z = timezone(timedelta(seconds=off))
    start, end = [int(datetime.fromisoformat(p).replace(tzinfo=z).timestamp()) for p in period]
    ts = [int(datetime.fromisoformat(d + "T09:30").replace(tzinfo=z).timestamp()) for d, _ in closes]
    return json.dumps({"chart": {"result": [{
        "meta": {"gmtoffset": off, "regularMarketPrice": price, "regularMarketTime": int(quoted.replace(tzinfo=z).timestamp()),
                 "currentTradingPeriod": {"regular": {"start": start, "end": end}}},
        "timestamp": ts, "indicators": {"quote": [{"close": [v for _, v in closes]}]}}]}})


class EmptyClose(unittest.TestCase):
    BARS = [("2026-12-21", 10125.62), ("2026-12-22", None)]

    def read(self, bars, price, quoted, **kw):
        with patch.object(c, "get", return_value=yahoo_answer(bars, price, quoted, **kw)):
            return c.yahoo("%5ESOX")

    def test_an_intraday_quote_never_becomes_the_close(self):
        same_day = ("2026-12-22T09:30", "2026-12-22T16:00")
        for hour, minute, filled in ((12, 0, False), (16, 0, False), (16, 30, True), (17, 15, True)):
            rows = self.read(self.BARS, 9999.0, datetime(2026, 12, 22, hour, minute), period=same_day)
            self.assertEqual(rows[-1][0] == "2026-12-22", filled, (hour, minute))
            merged, held = s.settle("SOX", rows, SOX_OLD, RUN)
            self.assertEqual(merged[-1], ("2026-12-22", 9999.0 if filled else 9662.63))
            self.assertEqual(held, [] if filled else ["2026-12-22"])

    def test_a_quote_without_session_times_is_not_used(self):
        doc = json.loads(yahoo_answer(self.BARS, 9662.635, datetime(2026, 12, 22, 17, 15)))
        del doc["chart"]["result"][0]["meta"]["currentTradingPeriod"]
        with patch.object(c, "get", return_value=json.dumps(doc)):
            self.assertEqual(c.yahoo("%5ESOX").gaps, {"2026-12-22"})

    def test_summer_midnight_bars_keep_their_monday(self):
        utc = lambda *a: int(datetime(*a, tzinfo=timezone.utc).timestamp())  # noqa: E731
        stamps = [utc(2026, 6, 7, 23), utc(2026, 6, 8, 23), utc(2026, 12, 21), utc(2026, 12, 22), utc(2026, 12, 23, 9)]
        doc = {"chart": {"result": [{"meta": {"gmtoffset": 0}, "timestamp": stamps,
                                     "indicators": {"quote": [{"close": [1.0, 2.0, 3.0, 4.0, 5.0]}]}}]}}
        with patch.object(c, "get", return_value=json.dumps(doc)):
            rows = c.yahoo("KRW%3DX")
        self.assertEqual([d for d, _ in rows], ["2026-06-08", "2026-06-09", "2026-12-21", "2026-12-22", "2026-12-23"])
        self.assertEqual(s.settle("USDKRW", rows, [], RUN)[0], list(rows))   # nothing is filtered out

    def test_the_quote_fills_the_finished_session(self):
        rows = self.read(self.BARS, 9662.635, datetime(2026, 12, 22, 17, 15))
        self.assertEqual(rows[-1], ("2026-12-22", 9662.635))
        self.assertFalse(rows.gaps)

    def test_a_quote_from_another_day_does_not(self):
        rows = self.read(self.BARS, 10125.62, datetime(2026, 12, 21, 17, 15))
        self.assertEqual(rows[-1], ("2026-12-21", 10125.62))
        self.assertEqual(rows.gaps, {"2026-12-22"})

    def test_a_real_close_beats_the_quote_and_a_middle_gap_is_reported(self):
        rows = self.read([("2026-12-21", None), ("2026-12-22", 9662.0)], 1.0, datetime(2026, 12, 22, 17, 15))
        self.assertEqual(list(rows), [("2026-12-22", 9662.0)])
        self.assertEqual(rows.gaps, {"2026-12-21"})

    def test_basket_keeps_the_gap_of_either_stock(self):
        a = c.Rows([("2026-12-21", 10.0), ("2026-12-22", 11.0)])
        b = c.Rows([("2026-12-21", 20.0)], {"2026-12-22"})
        self.assertEqual(c.basket(a, b).gaps, {"2026-12-22"})


class TradingDays(unittest.TestCase):
    def test_nyse_calendar(self):
        self.assertEqual(sorted(d.isoformat() for d in s.nyse_holidays(2026)), [
            "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
            "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25"])
        self.assertEqual(sorted(d.isoformat() for d in s.nyse_holidays(2027)), [
            "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
            "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"])
        self.assertFalse(any(d.month in (1, 12) and d.day == 31 for y in range(2020, 2035) for d in s.nyse_holidays(y)))

    def test_each_series_uses_its_own_calendar(self):
        now = datetime(2026, 12, 26, 9, 0, tzinfo=KST)
        self.assertFalse(s.valid_day("SOX", "2026-12-25", now))      # NYSE closed
        self.assertTrue(s.valid_day("US10Y", "2026-12-24", now))
        self.assertFalse(s.valid_day("DXY", "2026-12-20", now))      # Sunday evening stamp
        self.assertTrue(s.valid_day("BTCFUND", "2026-12-20", now))   # crypto trades on Sunday
        self.assertFalse(s.valid_day("KOSPI", "2026-12-28", now))    # future
        self.assertFalse(s.valid_day("KOSPI", "not a date", now))

    def test_month_end_credit_values_on_a_weekend_are_real(self):
        self.assertTrue(s.valid_day("HYOAS", "2026-05-31", RUN))     # a Sunday
        self.assertFalse(s.valid_day("HYOAS", "2026-05-30", RUN))
        self.assertFalse(s.valid_day("US10Y", "2026-05-31", RUN))

    def test_korean_closures(self):
        for day, ok in (("2025-12-31", False), ("2025-12-30", True), ("2026-01-01", False), ("2026-12-24", True)):
            self.assertEqual(s.valid_day("KOSPI", day, RUN + timedelta(days=3)), ok, day)
        after = datetime(2027, 1, 4, 8, 40, tzinfo=KST)
        self.assertFalse(s.valid_day("KOSPI", "2026-12-25", after))
        self.assertEqual(s.overdue("KOSPI", "2026-12-30", after), 0)
        self.assertFalse(s.lagging("KOSPI", "2025-10-02", datetime(2025, 10, 10, 8, 40, tzinfo=KST)))   # Chuseok week
        self.assertTrue(s.lagging("KOSPI", "2025-10-02", datetime(2025, 10, 16, 8, 40, tzinfo=KST)))
        self.assertTrue(s.lagging("KOSPI", "2026-12-17", RUN + timedelta(hours=7)))

    def test_a_us_reading_cannot_carry_the_seoul_date(self):
        now = datetime(2026, 12, 23, 8, 50, tzinfo=KST)              # still Dec 22 in New York
        self.assertFalse(s.valid_day("SOX", "2026-12-23", now))
        self.assertTrue(s.valid_day("KOSPI", "2026-12-23", now))

    def test_lagging(self):
        self.assertTrue(s.lagging("SOX", "2026-12-21", RUN))
        self.assertFalse(s.lagging("SOX", "2026-12-22", RUN))
        self.assertFalse(s.lagging("SOX", "2026-12-21", datetime(2026, 12, 23, 4, 0, tzinfo=KST)))    # Dec 22 still trading
        self.assertFalse(s.lagging("SOX", "2026-12-24", datetime(2026, 12, 28, 15, 0, tzinfo=KST)))   # Christmas and a weekend
        self.assertFalse(s.lagging("SOFR", "2026-12-21", RUN))       # published a day later by design
        self.assertTrue(s.lagging("US10Y", "2026-12-15", RUN))
        for day in ("2026-12-24", "2026-12-31"):                     # a Friday holiday, then late Monday evening
            monday = datetime.fromisoformat(day + "T22:40").replace(tzinfo=KST) + timedelta(days=4)
            self.assertFalse(s.lagging("DXY", day, monday))

    def test_every_series_has_a_rule(self):
        self.assertEqual(set(s.RULES), {row[0] for row in snapshot.SERIES})


class Settle(unittest.TestCase):
    def test_an_older_fetch_does_not_replace_the_newer_reading(self):
        rows, held = s.settle("SOX", SOX_OLD[:2], SOX_OLD, RUN)
        self.assertEqual(rows, SOX_OLD)
        self.assertEqual(held, ["2026-12-22"])

    def test_a_revision_of_the_same_day_lands(self):
        rows, held = s.settle("SOX", SOX_OLD[:2] + [("2026-12-22", 9700.0)], SOX_OLD, RUN)
        self.assertEqual((rows[-1], held), (("2026-12-22", 9700.0), []))

    def test_an_emptied_middle_day_is_kept_and_a_withdrawn_one_is_not(self):
        old = [("2026-12-21", 105.9), ("2026-12-22", 106.1)]
        new = [("2026-12-21", 105.9), ("2026-12-23", 106.3)]
        self.assertEqual(s.settle("DXY", c.Rows(new, {"2026-12-22"}), old, RUN)[1], ["2026-12-22"])
        self.assertEqual(s.settle("DXY", c.Rows(new), old, RUN), (new, []))

    def test_a_bad_stored_date_can_still_be_corrected(self):
        old = [("2026-12-18", 1342.98), ("2026-12-19", 1347.0)]      # the Saturday stamp of Dec 19
        self.assertEqual(s.settle("USDKRW", old[:1], old, RUN), (old[:1], []))

    def test_a_rebased_index_is_never_spliced(self):
        old = [("2026-12-21", 200.0), ("2026-12-22", 190.0)]
        self.assertEqual(s.settle("MEMORY", [("2026-12-21", 180.0)], old, RUN), (old, ["2026-12-22"]))
        self.assertEqual(s.settle("MEMORY", [("2026-12-18", 180.0)], old, RUN), (old, ["2026-12-21", "2026-12-22"]))   # no shared day
        long = [(d, 100.0 + i) for i, d in enumerate(weekdays(60))]
        self.assertEqual(s.settle("MEMORY", long[-20:], long, RUN), (long, ["2026-12-22"]))              # cut-off answer
        new = [("2026-12-21", 180.0), ("2026-12-22", 171.0)]
        self.assertEqual(s.settle("MEMORY", new, old, RUN), (new, []))

    def test_a_shortened_fetch_keeps_the_older_history(self):
        self.assertEqual(s.settle("SOX", SOX_OLD[2:], SOX_OLD, RUN), (SOX_OLD, []))

    def test_property_no_refresh_order_moves_a_series_back(self):
        rng, days = random.Random(1223), weekdays(30)
        for key in s.RULES:
            good = [d for d in days if s.valid_day(key, d, RUN)]
            for _ in range(60):
                stored = []
                for _run in range(8):
                    end = rng.randint(1, len(good))
                    gaps = set(rng.sample(good[:end], rng.randint(0, min(3, end - 1))))
                    got = c.Rows([(d, 100.0 + rng.random()) for d in good[:end] if d not in gaps], gaps)
                    rows, held = s.settle(key, got, stored, RUN)
                    dates = [d for d, _ in rows]
                    self.assertEqual(dates, sorted(set(dates)))
                    if stored:
                        self.assertGreaterEqual(dates[-1], stored[-1][0])
                    if not (key in s.REBASED and held):
                        self.assertTrue(set(got) <= set(rows))       # the fetch always wins on its own days
                    self.assertFalse(set(held) & {d for d, _ in got})
                    stored = rows


class Refresh(unittest.TestCase):
    """The whole path: stored history -> refresh -> node item -> bubble."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        days = weekdays(60)
        self.full = {key: [(d, 100.0 + i % 7) for i, d in enumerate(days)] for key, *_ in snapshot.SERIES}
        ticker = {"KOSPI": {"label": "KOSPI", "display": "100", "value": 100.0, "date_label": "Dec 22"}}
        for p in (patch.object(c, "DATA", str(self.root)), patch.object(c, "PIPE", str(self.root / "pipeline")),
                  patch.object(c, "now_kst", return_value=RUN), patch.object(c, "read_ticker", return_value=(ticker, "Dec 23 15:40 KST"))):
            p.start()
            self.addCleanup(p.stop)

    def run_with(self, got):
        with patch.object(snapshot, "fetch_all", return_value=(got, [])):
            result = snapshot.refresh()
        full = c.read_json(os.path.join(c.PIPE, "history_full.json"))
        items = prepare.code_items(full, c.read_json(os.path.join(c.DATA, "snapshot.json")))
        return result, full, {i["id"]: i for i in items["asia_early_signal"]}, items

    def test_sox_stays_on_dec_22(self):
        self.run_with(self.full)
        behind = dict(self.full, SOX=c.Rows(self.full["SOX"][:-1], {"2026-12-22"}))
        result, full, asia, items = self.run_with(behind)
        self.assertEqual(asia["sox"]["published_at"], "2026-12-22")
        self.assertEqual((asia["sox"]["held"], asia["sox"]["stale"]), (True, False))
        self.assertFalse(asia["krw"]["held"])
        self.assertEqual(result["warnings"], ["WARNING series SOX: source has no value for 2026-12-22; kept the stored reading"])
        self.assertEqual(prepare.node_status(items["asia_early_signal"], full, "asia_early_signal"), "ok")
        self.assertTrue(render.bubble_out(asia["sox"])["held"])

    def test_a_series_behind_its_calendar_is_marked_without_failing_the_node(self):
        behind = dict(self.full, SOX=self.full["SOX"][:-1])
        result, full, asia, items = self.run_with(behind)       # nothing stored that could be kept
        self.assertEqual(asia["sox"]["published_at"], "2026-12-21")
        self.assertTrue(asia["sox"]["stale"])
        self.assertFalse(asia["kospi"]["stale"])
        self.assertEqual(result["warnings"], ["WARNING series SOX: last reading 2026-12-21 is 1 sessions behind"])
        self.assertEqual(prepare.node_status(items["asia_early_signal"], full, "asia_early_signal"), "ok")

    def test_the_middle_gap_reaches_the_history_file(self):
        self.run_with(self.full)
        gap = [r for r in self.full["DXY"] if r[0] != "2026-12-18"]
        result, full, _asia, _items = self.run_with(dict(self.full, DXY=c.Rows(gap, {"2026-12-18"})))
        dxy = next(x for x in full["series"] if x["key"] == "DXY")
        self.assertEqual((dxy["held"], len(dxy["history"])), (["2026-12-18"], 60))
        self.assertEqual(len(result["warnings"]), 1)

    def test_a_failed_source_that_is_still_current_is_cached_but_not_old(self):
        self.run_with(self.full)
        _r, _f, asia, _i = self.run_with({k: v for k, v in self.full.items() if k != "SOX"})
        self.assertEqual((asia["sox"]["stale"], asia["sox"]["held"], asia["sox"]["lagging"]), (True, True, False))

    def test_a_ticker_day_the_market_does_not_trade_is_ignored(self):
        self.run_with(self.full)
        full = c.read_json(os.path.join(c.PIPE, "history_full.json"))
        for day in ("2026-12-20", "2027-01-05"):                 # a Sunday, a future day
            items = prepare.code_items(full, {"items": {"KOSPI": {"date": day, "value": 999.0}}})
            kospi = next(i for i in items["asia_early_signal"] if i["id"] == "kospi")
            self.assertEqual((kospi["published_at"], "999" in kospi["metric_value"]), ("2026-12-22", False))

    def test_a_clean_refresh_has_no_warnings(self):
        self.run_with(self.full)
        self.assertEqual(self.run_with(self.full)[0]["warnings"], [])


def item(bid, key, day, **kw):
    return dict({"node_id": "asia_early_signal", "id": bid, "series_key": key, "asset_or_theme": "Asset " + bid, "metric_value": 1.0,
                 "delta": None, "priced_in_score": 50, "momentum_score": 0, "tension_score": 0, "claim": "A sourced value.",
                 "source_url": "https://example.com/" + bid, "published_at": day, "stale": False}, **kw)


class Nodes(unittest.TestCase):
    def load(self, status, current, cached, root=None):
        root = self.root = root or tempfile.mkdtemp()
        with patch.object(c, "NODES", root), patch.object(c, "LASTGOOD", os.path.join(root, "_lastgood")), \
                patch.object(c, "NODE_IDS", ("asia_early_signal",)), patch.object(c, "now_kst", return_value=RUN):
            doc = {"node_id": "asia_early_signal", "status": status, "items": current}
            c.write_json(os.path.join(c.NODES, "asia_early_signal.json"), doc)
            if cached is not None:
                c.write_json(os.path.join(c.LASTGOOD, "asia_early_signal.json"), dict(doc, status="ok", items=cached))
            warnings = []
            _used, items, _n = aggregate.load_nodes(warnings)
            saved = c.read_json(os.path.join(c.LASTGOOD, "asia_early_signal.json"))
        return {i["id"]: i for i in items}, warnings, {i["id"]: i["published_at"] for i in saved["items"]}

    def test_an_older_item_does_not_replace_the_cached_one(self):
        items, warnings, saved = self.load("ok", [item("sox", "SOX", "2026-12-21"), item("krw", "USDKRW", "2026-12-23")],
                                           [item("sox", "SOX", "2026-12-22"), item("krw", "USDKRW", "2026-12-22")])
        self.assertEqual((items["sox"]["published_at"], items["sox"]["stale"]), ("2026-12-22", True))
        self.assertEqual((items["krw"]["published_at"], items["krw"]["stale"]), ("2026-12-23", False))
        self.assertEqual(warnings, ["WARNING SOX went back from 2026-12-22 to 2026-12-21; kept 2026-12-22"])
        self.assertEqual(saved, {"sox": "2026-12-22", "krw": "2026-12-23"})

    def test_a_cache_for_one_failed_source_does_not_take_the_others_back(self):
        items, _w, _s = self.load("stale", [item("sox", "SOX", "2026-12-21", stale=True), item("krw", "USDKRW", "2026-12-23")],
                                  [item("sox", "SOX", "2026-12-22"), item("krw", "USDKRW", "2026-12-22")])
        self.assertEqual((items["sox"]["published_at"], items["sox"]["stale"]), ("2026-12-22", True))
        self.assertEqual((items["krw"]["published_at"], items["krw"]["stale"]), ("2026-12-23", False))


    def test_two_failures_in_a_row_do_not_undo_the_first(self):
        """KRW reached Dec 23 while SOX failed; the next run fails for KRW and must not return to Dec 22."""
        _i, _w, saved = self.load("stale", [item("sox", "SOX", "2026-12-22", stale=True), item("krw", "USDKRW", "2026-12-23")],
                                  [item("sox", "SOX", "2026-12-22"), item("krw", "USDKRW", "2026-12-22")])
        self.assertEqual(saved["krw"], "2026-12-23")
        for current in ([item("sox", "SOX", "2026-12-22"), item("krw", "USDKRW", "2026-12-23", stale=True)],
                        [item("sox", "SOX", "2026-12-22")]):
            items, _w, saved = self.load("stale", current, None, self.root)
            self.assertEqual((items["krw"]["published_at"], items["krw"]["stale"], saved["krw"]), ("2026-12-23", True, "2026-12-23"))

    def test_an_asset_missing_from_a_healthy_node_stays(self):
        items, warnings, saved = self.load("ok", [item("krw", "USDKRW", "2026-12-23")],
                                           [item("sox", "SOX", "2026-12-22"), item("krw", "USDKRW", "2026-12-22")])
        self.assertEqual((items["sox"]["published_at"], items["sox"]["stale"], saved["sox"]), ("2026-12-22", True, "2026-12-22"))
        self.assertEqual(warnings, ["WARNING SOX is missing; kept 2026-12-22"])


class Ticker(unittest.TestCase):
    def merge(self, old, new, label="US10Y"):
        raw = "<!-- ticker -->" + ut.render([(label, "5.02%", old)], "\n") + "\n<!-- /ticker -->"

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return RUN.astimezone(tz)
        with patch.object(ut, "datetime", Clock), patch.object(c, "now_kst", return_value=RUN):
            return ut.carry_over([(label, "4.90%", new)], raw)

    def test_an_older_day_keeps_the_shown_value(self):   # the FRED fallback trails Treasury by a day
        merged, kept = self.merge("Dec 22", "Dec 21")
        self.assertEqual((merged[0][:3], kept), (("US10Y", "5.02%", "Dec 22"), ["US10Y"]))

    def test_last_years_yields_do_not_pass_for_today(self):
        with patch.object(c, "treasury_latest", return_value=("2025-12-31", 3.5, 4.1)):
            self.assertRaises(ValueError, ut.treasury)

    def test_a_weekend_stamp_keeps_the_shown_value(self):
        self.assertEqual(self.merge("Dec 18", "Dec 20", "DXY")[1], ["DXY"])

    def test_same_day_or_newer_or_a_weekend_correction_lands(self):
        for old, new in (("Dec 22", "Dec 22"), ("Dec 21", "Dec 22"), ("Dec 19", "Dec 18")):
            merged, kept = self.merge(old, new)
            self.assertEqual((merged[0][1:3], kept), (("4.90%", new), []))


class CommitCheck(unittest.TestCase):
    def test_every_file_shape(self):
        shapes = [lambda d: {"series": [{"key": "SOX", "history": [{"date": d, "value": 1}]}]},
                  lambda d: {"items": [item("sox", "SOX", d)]},
                  lambda d: {"bubble_map": {"bubbles": [{"id": "sox", "published_at": d}]}}]
        for shape in shapes:
            self.assertEqual(check.went_back(shape("2026-12-22"), shape("2026-12-21"), RUN), ["SOX 2026-12-22 -> 2026-12-21"])
            self.assertEqual(check.went_back(shape("2026-12-21"), shape("2026-12-22"), RUN), [])
            self.assertEqual(check.went_back(shape("2026-12-22"), None, RUN), ["SOX 2026-12-22 -> missing"])
            self.assertEqual(check.went_back(shape("2026-12-22"), None, RUN, complete=False), [])
        for empty in (None, ""):
            self.assertEqual(check.went_back({"items": {"KOSPI": {"date": "2026-12-22"}}}, {"items": {"KOSPI": {"date": empty}}}, RUN),
                             ["KOSPI 2026-12-22 -> missing"])
        snap = lambda d: {"items": {"KOSPI": {"date": d}}}  # noqa: E731
        self.assertEqual(check.went_back(snap("2026-12-22"), snap("2026-12-21"), RUN), ["KOSPI 2026-12-22 -> 2026-12-21"])
        self.assertEqual(check.went_back(snap("2026-12-19"), snap("2026-12-18"), RUN), [])   # a Saturday stamp

    def test_the_command_finds_a_step_back_in_every_file(self):
        """A real git comparison of all files that carry a reading."""
        root = Path(tempfile.mkdtemp())
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a],  # noqa: E731
                                        cwd=root, check=True, capture_output=True)

        def write(day):
            for path in check.DATED:
                doc = {"items": [item("sox", "SOX", day)]}
                if path.endswith(("history_full.json", "snapshot_history.json")):
                    doc = {"series": [{"key": "SOX", "history": [{"date": day, "value": 1}]}]}
                elif path.endswith("snapshot.json"):
                    doc = {"items": {"KOSPI": {"date": day}}}
                elif path.endswith("dashboard_state.json"):
                    doc = {"bubble_map": {"bubbles": [{"id": "sox", "published_at": day}]}}
                c.write_json(str(root / path), doc)
        with patch.object(c, "ROOT", str(root)), patch.object(c, "now_kst", return_value=RUN):
            write("2026-12-22")
            git("init", "-q")
            git("add", "-A")
            git("commit", "-qm", "before")
            self.assertEqual(check.check_dates(), [])
            write("2026-12-21")
            errs = check.check_dates()
        self.assertEqual(sorted(e.split(":")[0] for e in errs), sorted(check.DATED))
        self.assertEqual(len(check.DATED), 4 + 2 * len(c.NODE_IDS))

    def test_an_unknown_ref_fails(self):
        self.assertTrue(check.check_dates("no-such-ref"))


if __name__ == "__main__":
    unittest.main()
