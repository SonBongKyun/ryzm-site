"""Markets rail: data file shape, failure handling, and every page loads the script."""
import json
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import markets  # noqa: E402

TAG = '<script defer src="/assets/js/rail.js"></script>'


class RailTest(unittest.TestCase):
    def test_markets_json_shape(self):
        d = json.loads((ROOT / "data" / "markets.json").read_text(encoding="utf-8"))
        self.assertTrue(d["stamp"].endswith("KST"))
        labels = []
        for g in d["groups"]:
            self.assertTrue(g["items"], g["name"])
            for it in g["items"]:
                labels.append(it["label"])
                self.assertTrue(it["display"] and it["date_label"] and it["date"], it)
                self.assertIn("Yahoo Finance", it["source"])
                if it["change_pct"] is not None:
                    self.assertLess(abs(it["change_pct"]), 60, it)  # a daily move, never a multi-day one
        self.assertIn("KOSPI", labels)
        self.assertIn("S&P 500", labels)
        text = json.dumps(d, ensure_ascii=False)
        self.assertNotIn("—", text)
        self.assertNotIn("–", text)

    def test_failed_fetch_keeps_old_values_and_too_few_writes_nothing(self):
        real = markets.fetch
        old = {"groups": [{"name": "Korea", "items": [{"label": "KOSPI", "symbol": "^KS11", "display": "1.00", "value": 1, "change_pct": None, "date": "2026-01-02", "date_label": "Jan 2", "source": "Yahoo Finance (^KS11), delayed"}]}]}
        try:
            def only_kospi_fails(sym):
                if sym == "^KS11":
                    raise OSError("down")
                return 100.0, 1.0, datetime(2026, 12, 4, tzinfo=timezone.utc), [99.0, 100.0]
            markets.fetch = only_kospi_fails
            data, got = markets.build(old)
            kospi = [i for g in data["groups"] for i in g["items"] if i["symbol"] == "^KS11"][0]
            self.assertEqual(kospi["date_label"], "Jan 2")  # old value keeps its own old date
            self.assertEqual(got, len(markets.SYMBOLS) - 1)

            def all_fail(sym):
                raise OSError("down")
            markets.fetch = all_fail
            data, got = markets.build(old)
            self.assertIsNone(data)
        finally:
            markets.fetch = real

    def test_pages_with_palette_load_the_rail(self):
        for p in ROOT.glob("**/index.html"):
            s = p.read_text(encoding="utf-8")
            if "/assets/css/palette.css" in s:
                self.assertIn(TAG, s, str(p.relative_to(ROOT)))

    def test_rail_reads_only_existing_public_data(self):
        js = (ROOT / "assets" / "js" / "rail.js").read_text(encoding="utf-8")
        urls = re.findall(r'getJSON\("(/[^"]+)"', js)
        self.assertIn("/api/markets", urls)
        for url in urls:
            path = ROOT / (url.lstrip("/") + ".js" if url.startswith("/api/") else url.lstrip("/"))
            self.assertTrue(path.exists(), url)
        self.assertNotIn("—", js)


    def test_live_function_and_fallback_share_symbols(self):
        js = (ROOT / "api" / "markets.js").read_text(encoding="utf-8")
        live = re.findall(r'\["[^"]+", "([^"]+)", "([^"]+)", \d, "\$?"\]', js)
        self.assertEqual(live, [(label, sym) for _, label, sym, *_ in markets.SYMBOLS])
        self.assertIn("s-maxage=300", js)
        self.assertNotIn("\u2014", js)

    def test_markets_json_has_sparklines(self):
        d = json.loads((ROOT / "data" / "markets.json").read_text(encoding="utf-8"))
        for g in d["groups"]:
            for it in g["items"]:
                self.assertGreaterEqual(len(it.get("spark") or []), 2, it["label"])
                self.assertAlmostEqual(it["spark"][-1], it["value"], places=2)


if __name__ == "__main__":
    unittest.main()
