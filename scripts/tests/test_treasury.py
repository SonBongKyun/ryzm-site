"""Treasury / FRED yield fetch for the ticker and pipeline (no network: get() is mocked)."""
import os
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipeline import common as c  # noqa: E402

HEADER = 'Date,"1 Mo","1.5 Month","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"\n'
CSV_2026 = HEADER + (
    "12/01/2026,4.30,4.32,4.30,4.32,4.41,4.52,4.69,4.84,4.85,4.89,4.96,5.06,5.46,5.41\n"
    "11/30/2026,4.28,4.29,4.31,4.32,4.40,4.50,4.64,4.74,4.74,4.76,4.83,4.93,5.35,5.31\n"
    "11/27/2026,4.27,4.28,4.30,4.35,4.38,4.46,4.61,,4.72,4.74,4.82,4.94,5.36,5.33\n")
CSV_2025 = HEADER + "12/31/2025,3.74,3.75,3.67,3.67,3.63,3.59,3.48,3.47,3.55,3.73,3.94,4.18,4.79,4.84\n"
FRED = {"DGS2": "observation_date,DGS2\n2026-11-30,4.74\n2026-12-01,.\n",
        "DGS10": "observation_date,DGS10\n2026-11-30,4.93\n2026-12-01,.\n"}
NOW = datetime(2026, 12, 2, 16, 0, tzinfo=c.KST)


class Parse(unittest.TestCase):
    def test_parse_rows_and_skip_blank(self):
        rows = c.parse_treasury_csv(CSV_2026)
        self.assertEqual(rows["2026-12-01"], (4.84, 5.06))
        self.assertEqual(rows["2026-11-30"], (4.74, 4.93))
        self.assertNotIn("2026-11-27", rows)  # blank 2 Yr: never filled in

    def test_html_404_page_parses_to_nothing(self):
        self.assertEqual(c.parse_treasury_csv("<!doctype html><title>404</title>"), {})

    def test_urls_use_current_static_files(self):
        with mock.patch.object(c, "now_kst", return_value=NOW):
            urls = c.treasury_urls(2026)
            old = c.treasury_urls(2025)
        self.assertIn("daily-treasury-rate-archives/par-yield-curve-rates-2026.csv", urls[0])
        self.assertTrue(urls[1].endswith("current-month/par-yield-curve/csv/current-month.csv"))
        self.assertEqual(len(old), 1)
        self.assertFalse(any("daily-treasury-rates.csv" in u for u in urls + old))


class Fetch(unittest.TestCase):
    def fake_get(self, fail=()):
        def fn(url, timeout=25, ua=None):
            if any(f in url for f in fail):
                raise OSError("404")
            if "par-yield-curve-rates-2026" in url:
                return CSV_2026
            if "par-yield-curve-rates-2025" in url:
                return CSV_2025
            if "current-month" in url:
                return HEADER + "12/01/2026,4.30,4.32,4.30,4.32,4.41,4.52,4.69,4.84,4.85,4.89,4.96,5.06,5.46,5.41\n"
            for k, v in FRED.items():
                if "id=" + k in url:
                    return v
            raise OSError("unexpected " + url)
        return fn

    def run_latest(self, fail=()):
        with mock.patch.object(c, "now_kst", return_value=NOW), mock.patch.object(c, "get", self.fake_get(fail)):
            return c.treasury_latest()

    def test_latest_from_treasury_uses_source_date(self):
        self.assertEqual(self.run_latest(), ("2026-12-01", 4.84, 5.06))

    def test_year_file_down_uses_current_month(self):
        self.assertEqual(self.run_latest(fail=("par-yield-curve-rates-2026",)), ("2026-12-01", 4.84, 5.06))

    def test_treasury_down_falls_back_to_fred_with_fred_date(self):
        got = self.run_latest(fail=("home.treasury.gov",))
        self.assertEqual(got, ("2026-11-30", 4.74, 4.93))  # FRED's own (older) date, not today's

    def test_everything_down_raises(self):
        with self.assertRaises(RuntimeError):
            self.run_latest(fail=("home.treasury.gov", "fred.stlouisfed.org"))

    def test_series_for_pipeline(self):
        with mock.patch.object(c, "now_kst", return_value=NOW), mock.patch.object(c, "get", self.fake_get()):
            two, ten = c.treasury()
        self.assertEqual(two[0], ("2025-12-31", 3.47))
        self.assertEqual(two[-1], ("2026-12-01", 4.84))
        self.assertEqual(ten[-1], ("2026-12-01", 5.06))

    def test_january_rollover_uses_last_year_file(self):
        jan = datetime(2027, 1, 4, 9, 0, tzinfo=c.KST)
        def fn(url, timeout=25, ua=None):
            if "rates-2027" in url or "current-month" in url:
                return HEADER  # new year, nothing published yet
            return CSV_2026
        with mock.patch.object(c, "now_kst", return_value=jan), mock.patch.object(c, "get", fn):
            self.assertEqual(c.treasury_latest(), ("2026-12-01", 4.84, 5.06))


if __name__ == "__main__":
    unittest.main()
