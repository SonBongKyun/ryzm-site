"""The kept reading inside a brief, the names on the map and the USD/KRW comparison. Fixed data only."""
import json
from pathlib import Path
import re
import tempfile
import unittest

import brief_snapshots
import build_briefs
import build_home
import reading_aids
from pipeline import tools_pages


def state(made="2026-12-18T08:54+09:00", stamp="Dec 18 08:40 KST", won="1,339.50", day="2026-12-17", x=-32.8):
    bubbles = [{"id": i, "label": n, "short": n, "node_id": "asia_early_signal", "metric_value": v, "priced_in": p, "flow": f, "tension": t,
                "source": "Yahoo", "source_url": "https://finance.yahoo.com/quote/KRW%3DX/", "published_at": day, "range_label": "1-year", "notes": ["x"]}
               for i, n, v, p, f, t in (("krw", "KRW", won, 88.6, -4.0, 64.0), ("kospi", "KOSPI", "5,150.48", 22.0, 1.0, 40.0), ("us10y", "US 10Y", "4.99%", 24.0, 6.0, 44.0))]
    return {"generated_at": made, "as_of": stamp, "compass": {"x": x, "y": 5.5, "snapshot_stamp": stamp},
            "regime": {"label": "Stagflation Defense", "drivers": [{"text": "DXY up", "source_url": "x"}]}, "bubble_map": {"bubbles": bubbles}}


class KeptReading(unittest.TestCase):
    def test_the_reading_is_found_by_the_time_the_brief_quotes(self):
        new, old = state("2026-12-19T22:53+09:00", "Dec 19 22:40 KST"), state()
        for body in ("In the RYZM dashboard snapshot of Dec 18 08:40 KST, the dial", "The RYZM Regime Dial snapshot at Dec 18, 08:40 KST sits", "- RYZM dashboard_state.json, 2026-12-18T08:54+09:00",
                     "Updated 2026-12-19T22:53+09:00. In the RYZM dashboard snapshot of Dec 18 08:40 KST"):
            got = brief_snapshots.find(body, states=[new, {}, None, old])
            self.assertEqual(got["as_of"], "Dec 18 08:40 KST", body)
        self.assertNotIn("notes", got["bubble_map"]["bubbles"][0])
        self.assertIsNone(brief_snapshots.find("No time here", states=[old]))
        self.assertIsNone(brief_snapshots.find("dashboard_state.json, 2026-12-18T09:00+09:00", states=[new, old]))

    def test_keep_saves_once_and_never_changes_a_kept_reading(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            put = lambda s: (root / brief_snapshots.STATE).write_text(json.dumps(s), encoding="utf-8")  # noqa: E731
            brief = {"slug": "a", "body": "dashboard snapshot of Dec 18 08:40 KST\n{{priced-in-map}}"}
            put(state())
            self.assertEqual(brief_snapshots.keep([brief, {"slug": "b", "body": "no tool"}], root), [])
            put(state(x=1.0))
            self.assertEqual(brief_snapshots.keep([brief], root), [])
            self.assertEqual(brief_snapshots.load(root)["a"]["compass"]["x"], -32.8)
            self.assertEqual(brief_snapshots.keep([{"slug": "c", "body": "dashboard snapshot of Dec 1 08:40 KST {{regime-dial}}"}], root), ["c"])
            (root / brief_snapshots.FILE).write_text("{", encoding="utf-8")
            self.assertEqual(brief_snapshots.load(root), {})

    def test_a_brief_that_names_another_reading_gets_that_one(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            dial_only = dict(state(), bubble_map={"bubbles": []})
            for s, text in ((dial_only, "Dec 18 08:40 KST"), (state("2026-12-19T22:53+09:00", "Dec 19 22:40 KST"), "Dec 19 22:40 KST")):
                (root / brief_snapshots.STATE).write_text(json.dumps(s), encoding="utf-8")
                self.assertEqual(brief_snapshots.keep([{"slug": "a", "body": "dashboard snapshot of %s {{regime-dial}}" % text}], root), [])
                self.assertEqual(brief_snapshots.load(root)["a"]["as_of"], text)

    def test_a_wrong_reading_never_poses_as_the_one_the_brief_names(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            (root / brief_snapshots.STATE).write_text(json.dumps(state()), encoding="utf-8")
            body = "dashboard snapshot of %s {{regime-dial}}"
            brief_snapshots.keep([{"slug": "a", "body": body % "Dec 18 08:40 KST"}], root)
            self.assertEqual(brief_snapshots.keep([{"slug": "a", "body": body % "Dec 5 08:40 KST"}], root), ["a"])
            self.assertEqual(brief_snapshots.load(root), {})
        runs = [state("2026-11-28T15:31+09:00", x=3.0), state("2026-11-28T08:41+09:00", x=4.0)]
        got = brief_snapshots.find("dashboard snapshot of Dec 18 08:40 KST\n- dashboard_state.json, 2026-11-28T08:41+09:00", states=runs)
        self.assertEqual(got["compass"]["x"], 4.0)

    def test_old_values_are_never_called_live(self):
        live = state()
        live["compass"]["stale"] = live["bubble_map"]["bubbles"][0]["stale"] = True
        line = build_briefs._live_now("regime-dial", live) + build_briefs._live_now("priced-in-map", live)
        self.assertIn("waiting for new data. Last complete reading: Stagflation", line)
        self.assertNotIn("KRW", line)
        for b in live["bubble_map"]["bubbles"]:
            b["stale"] = True
        self.assertIn('<span data-be-now="priced-in-map">waiting for new data.</span>', build_briefs._live_now("priced-in-map", live))
        page, _ = build_briefs.render_markdown("{{regime-dial}}\n\n{{priced-in-map}}\n", live)
        self.assertIn("Waiting for new data, this is the last complete reading.", page)
        self.assertIn("No current readings.", page)
        self.assertNotIn("Highest tension", page)
        self.assertEqual([tools_pages._sgn(v, 0) for v in (6.5, -41.5, 0.4)], ["+7", "-42", "0"])
        self.assertTrue(all(reading_aids.whole(v / 2) == tools_pages._whole(v / 2) for v in range(-200, 201)))
        self.assertEqual([reading_aids.whole(v) for v in (54.5, 63.5, -2.5, "40", None)], [55, 64, -3, 40, 0])

    def test_the_picture_is_the_kept_reading_and_one_line_is_live(self):
        kept, live = brief_snapshots.trim(state()), state("2026-12-19T22:53+09:00", "Dec 19 22:40 KST", "1,347.00", "2026-12-19", -31.3)
        page, _ = build_briefs.render_markdown("{{regime-dial}}\n\n{{priced-in-map}}\n", live, kept)
        picture = page.split('class="be-now"')
        self.assertIn("Dec 18 08:40 KST. This picture stays as it was.", picture[0])
        self.assertIn("Liquidity flow -32.8", picture[0])
        self.assertNotIn("-31.3", picture[0])
        self.assertIn("liquidity flow -31.3", picture[1])
        self.assertIn("USD/KRW 1,339.50 (Dec 17)", picture[1])
        self.assertIn("USD/KRW 1,347.00 (Dec 19, weekend quote)", picture[2])
        self.assertNotIn("Live RYZM tool", page)
        alone, _ = build_briefs.render_markdown("{{priced-in-map}}\n", live)
        self.assertIn("Live RYZM tool", alone)
        self.assertNotIn("stays as it was", alone)


class MapNames(unittest.TestCase):
    def test_names_never_touch_each_other_or_the_captions(self):
        area, caps = (40.0, 14.0, 518.0, 266.0), [(42, 14, 112, 30), (42, 246, 120, 266)]
        crowd = [(150.0 + 9 * i, 130.0 + 7 * (i % 3), 12.0 + i, n) for i, n in enumerate(("KOSPI", "US 10Y", "KR Memory", "HY Credit", "BTC Lev"))]
        for spots in (crowd, crowd + [(497.0, 60.0, 14.0, "DXY"), (497.0, 80.0, 15.0, "KRW")], [(55.0, 30.0, 12.0, "IG Credit")], []):
            boxes = []
            for (x, y, r, name), (lx, ly, anchor, _line) in zip(spots, tools_pages.place_labels(spots, area, caps)):
                half = (len(name) * 7.4 + 4) / 2
                box = (x + lx - half, y + ly - 12.5, x + lx + half, y + ly + 4.5)
                self.assertEqual(anchor, "middle")
                self.assertGreaterEqual(box[0], area[0])
                self.assertLessEqual(box[2], area[2] + 0.01)
                for other in boxes + caps:
                    self.assertFalse(min(box[2], other[2]) > max(box[0], other[0]) and min(box[3], other[3]) > max(box[1], other[1]), (name, other))
                boxes.append(box)


class PanelWords(unittest.TestCase):
    def test_the_dashboard_run_writes_the_same_words_as_the_page(self):
        root = Path(build_home.__file__).resolve().parent
        words = [re.findall(r'<div class="k" title="[^"]+">[^<]+', (root / f).read_text(encoding="utf-8")) for f in ("build_dashboard.py", "pipeline/tools_pages.py")]
        self.assertEqual(words[0], words[1])
        self.assertTrue(any("Priced in" in w for w in words[0]))


class WonPrices(unittest.TestCase):
    TICKER = '<span class="ticker-item"><strong>USD/KRW</strong> 1,343.0 <em>Dec 18</em> <small class="tk-basis">weekend</small></span>'

    def build(self, *closes):
        with tempfile.TemporaryDirectory() as d:
            for name, text in closes:
                path = Path(d) / "articles" / name / "index.html"
                path.parent.mkdir(parents=True)
                path.write_text("<h2>THE CLOSE</h2>\n%s\n<h2>NEXT</h2>" % text, encoding="utf-8")
            return build_home.won_prices(self.TICKER, "Dec 20 19:10 KST", state(won="1,347.00", day="2026-12-19"), Path(d))

    def test_the_latest_seoul_close_is_the_yardstick(self):
        won = "<p>KTB 3-year 3.5 percent, up 1 basis point, at 4:00 p.m.</p>\n<p>USD/KRW closed at %s at the 15:30 Seoul close, down 6.7 won.</p>"
        made = self.build(("korea-close-december-17-2026", won % "1,344.8"), ("korea-close-december-18-2026", won % "1,338.1"), ("korea-close-special", "<p>x</p>"))
        for text in ("/articles/korea-close-december-18-2026/", "1,338.1", "Dec 18, 15:30 in Seoul", "+4.9 won", "+8.9 won", "last price available on Friday afternoon in New York", "Dec 19 (weekend quote)"):
            self.assertIn(text, made)
        self.assertNotIn("1,344.8", made)

    def test_missing_or_odd_input_never_stops_a_deploy(self):
        self.assertIn("1,343.0", self.build(("korea-close-december-18-2026", "<p>No price</p>")))
        self.assertEqual(build_home.won_prices("", None, None, Path("nowhere")), "")
        self.assertEqual(reading_aids.map_rows([]), "")


if __name__ == "__main__":
    unittest.main()
