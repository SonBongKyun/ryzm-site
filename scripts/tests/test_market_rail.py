"""Home market rail: honest numbers, one marked block, and no clobbering by other routines (no network)."""
import html
import json
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import update_market_rail as mr  # noqa: E402
import update_ticker  # noqa: E402
import home_hero  # noqa: E402
import market_read  # noqa: E402
import build_dashboard  # noqa: E402

INDEX = (ROOT / "index.html").read_text(encoding="utf-8")
DATA = json.loads((ROOT / "data" / "market_rail.json").read_text(encoding="utf-8"))
CSS = (ROOT / "assets" / "css" / "palette.css").read_text(encoding="utf-8")
BLOCK = mr.MARK_RE.search(INDEX).group(0)
ALLOWED_KEYS = {
    "KOSPI", "KOSDAQ", "N225", "DAX", "SPX", "IXIC", "DJI",
    "SAMSUNG", "SKHYNIX", "NVDA", "AAPL", "MSFT",
    "USDKRW", "DXY", "US10Y", "US2Y", "GOLD", "WTI", "BTC",
}


def _chart(price, qt, bars, gmtoffset=32400):
    """A minimal Yahoo chart JSON: bars are (epoch seconds, close)."""
    return {"chart": {"result": [{
        "meta": {"regularMarketPrice": price, "regularMarketTime": qt, "gmtoffset": gmtoffset},
        "timestamp": [t for t, _ in bars],
        "indicators": {"quote": [{"close": [c for _, c in bars]}]},
    }]}}


def _plain(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s))


class ChangeIsPriceMinusPreviousClose(unittest.TestCase):
    # 2026-12-01..04 09:00 KST session starts (epoch)
    D = {1: 1796083200, 2: 1796169600, 3: 1796256000, 4: 1796342400}

    def test_change_uses_the_bar_before_the_quote_session(self):
        bars = [(self.D[1], 5221.17), (self.D[2], 5284.58), (self.D[3], 5518.27), (self.D[4], 5241.55)]
        q = mr.parse_chart(_chart(5241.55, self.D[4] + 23000, bars))
        self.assertEqual(q["session"], date(2026, 12, 4))
        self.assertAlmostEqual(q["prev"], 5518.27)
        self.assertAlmostEqual(q["last"] - q["prev"], -276.72, places=2)
        self.assertAlmostEqual((q["last"] - q["prev"]) / q["prev"] * 100, -5.01, places=2)

    def test_live_bar_equal_to_last_price_is_not_used_as_previous_close(self):
        bars = [(self.D[3], 100.0), (self.D[4], 103.0)]
        q = mr.parse_chart(_chart(103.0, self.D[4] + 3600, bars))
        self.assertAlmostEqual(q["prev"], 100.0)

    def test_no_previous_close_means_no_row_not_a_made_up_change(self):
        with self.assertRaises(ValueError):
            mr.parse_chart(_chart(103.0, self.D[4] + 3600, [(self.D[4], 103.0)]))

    def test_null_closes_are_skipped(self):
        bars = [(self.D[2], None), (self.D[3], 100.0), (self.D[4], 101.0)]
        q = mr.parse_chart(_chart(101.0, self.D[4] + 3600, bars))
        self.assertAlmostEqual(q["prev"], 100.0)

    def test_sparkline_series_ends_on_the_quote(self):
        bars = [(self.D[3], 100.0)]
        q = mr.parse_chart(_chart(101.0, self.D[4] + 3600, bars))
        self.assertEqual(q["bars"][-1][1], 101.0)


class Formatting(unittest.TestCase):
    def test_signed_numbers_and_direction(self):
        self.assertEqual(mr._signed(-276.72, 2), ("-276.72", "dn"))
        self.assertEqual(mr._signed(4.724, 2), ("+4.72", "up"))
        self.assertEqual(mr._signed(0.001, 2), ("0.00", "flat"))
        self.assertEqual(mr._signed(-84000, 0), ("-84,000", "dn"))
        self.assertEqual(mr.fmt_num(1253000, 0), "1,253,000")

    def test_group_date_is_the_session_most_rows_share(self):
        rows = [{"date": "2026-12-04", "date_label": "Dec 4"}, {"date": "2026-12-03", "date_label": "Dec 3"},
                {"date": "2026-12-03", "date_label": "Dec 3"}]
        self.assertEqual(mr.group_date(rows), ("2026-12-03", "Dec 3"))

    def test_rows_that_differ_from_their_group_show_their_own_date(self):
        data = {"stamp": "Dec 4 20:00 KST", "groups": [{"key": "fx", "title": "FX & rates", "tone": "sky", "rows": [
            {"key": "USDKRW", "label": "USD/KRW", "name": "n", "decimals": 2, "last": 1322.0, "chg": -3.0, "pct": -0.2,
             "chg_unit": "pt", "date": "2026-12-04", "date_label": "Dec 4", "source": "Yahoo Finance (delayed)"},
            {"key": "DXY", "label": "Dollar index", "name": "n", "decimals": 2, "last": 105.0, "chg": 0.2, "pct": 0.2,
             "chg_unit": "pt", "date": "2026-12-04", "date_label": "Dec 4", "source": "Yahoo Finance (delayed)"},
            {"key": "US10Y", "label": "US 10Y", "name": "n", "decimals": 2, "last": 5.08, "chg": 1.0, "pct": None,
             "chg_unit": "bp", "date": "2026-12-03", "date_label": "Dec 3", "source": "US Treasury"}]}]}
        out = mr.block_html(data)
        self.assertIn('US 10Y <small class="mq-d">Dec 3</small>', out)
        self.assertNotIn('USD/KRW <small', out)
        self.assertIn("+1.0 bp", out)
        self.assertIn("5.08%", out)


class BlockInIndex(unittest.TestCase):
    def test_exactly_one_marked_block_before_the_hero(self):
        self.assertEqual(INDEX.count("<!-- market-rail -->"), 1)
        self.assertEqual(INDEX.count("<!-- /market-rail -->"), 1)
        self.assertEqual(INDEX.count('id="market-rail"'), 1)
        self.assertLess(INDEX.index("<!-- /ticker -->"), INDEX.index("<!-- market-rail -->"))
        self.assertLess(INDEX.index("<!-- /market-rail -->"), INDEX.index("<!-- home-hero -->"))

    def test_block_is_a_direct_child_of_body_and_not_inside_main(self):
        self.assertLess(INDEX.index("<!-- /market-rail -->"), INDEX.index('<main id="main">'))
        self.assertTrue(BLOCK.startswith("<!-- market-rail -->\n<aside "))

    def test_block_matches_the_json_so_it_is_never_stale_or_hand_edited(self):
        self.assertEqual(BLOCK, mr.block_html(DATA))

    def test_rendering_is_idempotent(self):
        once = mr.apply(INDEX, mr.block_html(DATA))
        self.assertEqual(once, INDEX)
        self.assertEqual(mr.apply(once, mr.block_html(DATA)), once)

    def test_apply_inserts_before_hero_when_markers_are_missing(self):
        bare = INDEX.replace(BLOCK + "\n\n", "")
        self.assertNotIn("market-rail", bare)
        self.assertEqual(mr.apply(bare, BLOCK), INDEX)

    def test_no_dead_links_forbidden_names_or_forecast_words(self):
        self.assertNotIn("<a ", BLOCK)
        self.assertNotIn('href="#"', BLOCK)
        low = _plain(BLOCK).lower()
        for bad in ("x.com", "twitter.com", "savepick", "saveticker", "\uc138\uc774\ube0c\ud53d"):
            self.assertNotIn(bad, low)
        for word in ("will rise", "will fall", "price target", "top pick", "buy ", "sell ", "forecast:", "predict", "recommend:"):
            self.assertNotIn(word, low)
        self.assertIsNone(re.search(r"[\uac00-\ud7af]", BLOCK), "site copy is American English")
        self.assertNotIn("\u2014", BLOCK)

    def test_framing_is_delayed_reference_quotes_not_picks(self):
        text = _plain(BLOCK)
        self.assertIn("Delayed", text)
        self.assertIn("Dec 4", text)
        self.assertIn("KST", text)
        self.assertIn("Reference quotes, not recommendations", text)
        self.assertIn("Yahoo Finance", text)
        self.assertIn("Treasury", text)
        self.assertIn("Large caps", text)

    def test_table_markup_is_accessible(self):
        self.assertIn('<aside class="mq-rail" id="market-rail" aria-label="Market quotes">', BLOCK)
        self.assertEqual(BLOCK.count("<table"), len(DATA["groups"]))
        self.assertEqual(BLOCK.count("<caption>"), len(DATA["groups"]))
        self.assertGreaterEqual(BLOCK.count('scope="row"'), 19)
        self.assertEqual(BLOCK.count("<colgroup>"), len(DATA["groups"]))


class DataIsFetchedNotInvented(unittest.TestCase):
    def test_groups_and_rows_are_the_requested_ones_only(self):
        self.assertEqual([g["key"] for g in DATA["groups"]], ["indices", "stocks", "fx", "other"])
        keys = [r["key"] for g in DATA["groups"] for r in g["rows"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertLessEqual(set(keys), ALLOWED_KEYS)
        for must in ("KOSPI", "KOSDAQ", "SPX", "IXIC", "DJI", "N225", "DAX", "SAMSUNG", "SKHYNIX",
                     "USDKRW", "DXY", "US10Y", "US2Y"):
            self.assertIn(must, keys)
        self.assertNotIn("KTB3Y", keys)  # no free machine-readable source; left out rather than guessed

    def test_every_row_has_numbers_a_date_and_a_source(self):
        for g in DATA["groups"]:
            for r in g["rows"]:
                self.assertIsInstance(r["last"], (int, float), r["key"])
                self.assertIsInstance(r["chg"], (int, float), r["key"])
                self.assertGreater(r["last"], 0, r["key"])
                self.assertRegex(r["date"], r"^\d{4}-\d{2}-\d{2}$")
                self.assertTrue(r["date_label"])
                self.assertTrue(r["source"])
                self.assertTrue(r["source_url"].startswith("https://"))
                if r["chg_unit"] == "pt":
                    prev = r["last"] - r["chg"]
                    self.assertGreater(prev, 0, r["key"])
                    self.assertAlmostEqual(r["pct"], r["chg"] / prev * 100, places=2, msg=r["key"])
                else:
                    self.assertEqual(r["chg_unit"], "bp")
                    self.assertIsNone(r["pct"])

    def test_stamp_is_kst_and_matches_generated_at(self):
        self.assertTrue(DATA["stamp"].endswith(" KST"))
        self.assertEqual(DATA["basis"], "delayed")
        self.assertTrue(DATA["generated_at"].endswith("+09:00"))

    def test_spark_is_the_kospi_series_ending_on_the_kospi_row(self):
        sp = DATA["spark"]
        kospi = next(r for r in DATA["groups"][0]["rows"] if r["key"] == "KOSPI")
        self.assertEqual(len(sp["dates"]), len(sp["values"]))
        self.assertGreaterEqual(len(sp["values"]), 10)
        self.assertAlmostEqual(sp["values"][-1], kospi["last"], places=2)
        self.assertEqual(sp["dates"][-1], kospi["date"])

    def test_failed_sources_leave_a_row_out_and_too_few_rows_write_nothing(self):
        self.assertGreaterEqual(mr.MIN_ROWS, 12)
        self.assertLess(mr.MIN_ROWS, sum(len(g["rows"]) for g in DATA["groups"]))


class OtherRoutinesCannotTouchTheRail(unittest.TestCase):
    """Every regex another routine uses on index.html must miss the rail, and the rail's own
    regex must miss their regions."""

    def _spans(self, rx):
        return [m.span() for m in rx.finditer(INDEX)]

    def test_existing_marker_regexes_do_not_overlap_the_rail(self):
        rail = mr.MARK_RE.search(INDEX).span()
        regexes = {
            "ticker": update_ticker.BLOCK_RE,
            "home-hero": home_hero.MARK_RE,
            "market-read": market_read.MARK_RE,
            "regime-summary": re.compile(r"<!-- regime-summary -->.*?<!-- /regime-summary -->", re.S),
            "ryzm-dash": re.compile(r"<!-- ryzm-dash -->.*?<!-- /ryzm-dash -->", re.S),
        }
        for name, rx in build_dashboard.LIVE:
            regexes["dashboard-" + name] = rx
        for name, rx in regexes.items():
            spans = self._spans(rx)
            self.assertTrue(spans, name)
            for a, b in spans:
                self.assertTrue(b <= rail[0] or a >= rail[1], "%s overlaps the market rail" % name)

    def test_running_the_other_writers_leaves_the_rail_byte_for_byte(self):
        # ticker: replace its block with itself plus a change
        block = "\n      <span>x</span>"
        new, n = update_ticker.BLOCK_RE.subn(lambda m: m.group(1) + block + m.group(3), INDEX, count=1)
        self.assertEqual(n, 1)
        self.assertEqual(mr.MARK_RE.search(new).group(0), BLOCK)
        # hero
        new = home_hero.MARK_RE.sub(lambda _m: "<!-- home-hero -->X<!-- /home-hero -->", INDEX, count=1)
        self.assertEqual(mr.MARK_RE.search(new).group(0), BLOCK)
        # dashboard and market read
        new = re.sub(r"<!-- ryzm-dash -->.*?<!-- /ryzm-dash -->", lambda _m: "<!-- ryzm-dash -->Y<!-- /ryzm-dash -->",
                     INDEX, count=1, flags=re.S)
        new = market_read.MARK_RE.sub(lambda _m: "<!-- market-read -->Z<!-- /market-read -->", new, count=1)
        self.assertEqual(mr.MARK_RE.search(new).group(0), BLOCK)

    def test_writing_the_rail_leaves_every_protected_region_byte_for_byte(self):
        changed = mr.apply(INDEX, mr.block_html({**DATA, "stamp": "Dec 9 08:40 KST"}))
        self.assertNotEqual(changed, INDEX)
        strip = lambda s: mr.MARK_RE.sub("", s, count=1)
        self.assertEqual(strip(changed), strip(INDEX))
        for rx in (update_ticker.BLOCK_RE, home_hero.MARK_RE, market_read.MARK_RE):
            self.assertEqual(rx.search(changed).group(0), rx.search(INDEX).group(0))
        for _, rx in build_dashboard.LIVE:
            self.assertEqual(rx.findall(changed), rx.findall(INDEX))
        for marker in ("<!-- regime-summary -->", "<!-- ryzm-dash -->", "data-ryzm-nav", 'class="breaking-list"', 'id="feed"'):
            self.assertEqual(changed.count(marker), INDEX.count(marker), marker)

    def test_rail_markup_has_nothing_the_live_regexes_look_for(self):
        for needle in ("breaking-list", 'class="feed"', "<!-- ticker", "ticker-item", "home-hero", "market-read", "ryzm-dash"):
            self.assertNotIn(needle, BLOCK)


class WideOnlyCss(unittest.TestCase):
    def test_rail_is_hidden_by_default_and_only_shown_from_1780px(self):
        self.assertRegex(CSS, r"\.mq-rail \{ display: none; \}")
        self.assertLess(CSS.index(".mq-rail { display: none; }"), CSS.index("@media (min-width: 1780px)"))
        show = CSS[CSS.index("@media (min-width: 1780px)"):]
        show = show[:show.index("\n.mq-card")]
        self.assertIn("display: block", show)
        self.assertIn("position: fixed", show)
        self.assertIn("body:has(> .mq-rail)", show)
        self.assertNotIn("max-width: ", show.replace("max-height", ""))
        # nothing outside that query shows or positions the rail
        outside = CSS.replace(show, "")
        self.assertNotIn("position: fixed; z-index: 2", outside)

    def test_breakpoint_leaves_the_1100px_column_and_48px_gutters_room_for_the_rail(self):
        sidebar, column, gutter, zone = 248, 1100, 48, 328
        self.assertGreaterEqual(1780, sidebar + column + 2 * gutter + zone)
        self.assertIn("padding-right: 328px", CSS)
        self.assertIn("width: 296px", CSS)

    def test_rail_is_only_on_the_home_page(self):
        for page in ROOT.glob("**/index.html"):
            if page == ROOT / "index.html" or ".git" in page.parts:
                continue
            self.assertNotIn("market-rail", page.read_text(encoding="utf-8"), str(page))


if __name__ == "__main__":
    unittest.main()
