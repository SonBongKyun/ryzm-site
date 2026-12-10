"""Home hero must stay sourced, conditional and link-honest."""
import html
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import home_hero  # noqa: E402

NUM_RE = re.compile(r"\d[\d,]*\.?\d*")


def _plain(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return html.unescape(s).replace("\u2212", "-")


def _source_text(path):
    """Plain text of a cited site path: an article page or a data file."""
    if path.startswith("/data/"):
        return (ROOT / path.lstrip("/")).read_text(encoding="utf-8")
    page = ROOT / path.strip("/") / "index.html"
    return _plain(page.read_text(encoding="utf-8"))


def _numbers(text):
    out = set()
    for n in NUM_RE.findall(text.replace("\u2212", "-")):
        n = n.rstrip(",.")
        if n:
            out.add(n)
    return out


class HomeHero(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.data = json.loads((ROOT / "data" / "home_hero.json").read_text(encoding="utf-8"))
        m = re.search(r"<!-- home-hero -->(.*?)<!-- /home-hero -->", cls.home, re.S)
        cls.block = m.group(1) if m else ""

    def _items(self):
        d = self.data
        yield "take", d["recap"]["take"]["text"], d["recap"]["take"]["sources"]
        for s in d["recap"]["signal"]:
            yield "signal", s["head"] + " " + s["text"], s["sources"]
        for n in d["recap"]["noise"]:
            yield "noise", n["text"], n["sources"]
        for w in d["watch"]["items"]:
            yield "watch", w["head"] + " " + w["if"], w["sources"]

    def test_block_present_once_and_in_sync_with_data(self):
        self.assertEqual(self.home.count("<!-- home-hero -->"), 1)
        self.assertEqual(self.home.count("<!-- /home-hero -->"), 1)
        self.assertIn(home_hero.block_html(self.data), self.home)

    def test_block_sits_after_ticker_before_intro(self):
        self.assertLess(self.home.index("<!-- /ticker -->"), self.home.index("<!-- home-hero -->"))
        self.assertLess(self.home.index("<!-- /home-hero -->"), self.home.index('<section class="intro">'))

    def test_protected_regions_and_nav_script_intact(self):
        for marker in ("<!-- ticker -->", "<!-- market-read -->", "<!-- ryzm-dash -->", "<!-- regime-summary -->",
                       "<!-- /regime-summary -->", 'id="regime-jsonld"', 'class="breaking-list"', 'class="feed"',
                       "data-ryzm-nav"):
            self.assertEqual(self.home.count(marker), 1, marker)
        self.assertEqual(self.block.count("regime-"), 0)

    def test_every_number_comes_from_its_cited_sources(self):
        for kind, text, sources in self._items():
            self.assertTrue(sources, text)
            pool = set()
            for s in sources:
                pool |= _numbers(_source_text(s))
            for n in _numbers(text):
                self.assertIn(n, pool, "%s: %r not found in %s (%s)" % (kind, n, sources, text))

    def test_sparkline_matches_history_and_final_close(self):
        sp = next(s["spark"] for s in self.data["recap"]["signal"] if s.get("spark"))
        hist = json.loads((ROOT / "data" / "pipeline" / "history_full.json").read_text(encoding="utf-8"))
        kospi = {p["date"]: round(p["value"], 2) for s in hist["series"] if s["key"] == "KOSPI" for p in s["history"]}
        self.assertEqual(len(sp["values"]), len(sp["dates"]))
        for d, v in list(zip(sp["dates"], sp["values"]))[:-1]:
            self.assertEqual(kospi.get(d), v, d)
        # last point is the official close printed on the cited Korea Close
        last = sp["values"][-1]
        self.assertIn("{:,.2f}".format(last), _source_text(self.data["basis"]["korea_close"]))

    def test_watch_lines_are_conditional_scenarios(self):
        items = self.data["watch"]["items"]
        # Watch uses only events from the Close's Next section: 1 to 3 lines.
        self.assertIn(len(items), (1, 2, 3))
        for w in items:
            self.assertTrue(w["if"].startswith("If "), w["if"])
            self.assertIn("\u2192", w["if"])
        low = _plain(self.block).lower()
        for word in ("will rise", "will fall", "will hike", "price target", "buy ", "sell ", "forecast:", "predict"):
            self.assertNotIn(word, low)
        self.assertNotIn("\u2014", self.block)

    def test_links_are_real_and_missing_destinations_are_not_links(self):
        book = "/book/priced-in/"
        hrefs = re.findall(r'href="([^"]*)"', self.block)
        self.assertTrue(hrefs)
        self.assertGreaterEqual(hrefs.count(book), 2)  # nav strip and bottom bar
        for h in hrefs:
            self.assertNotIn(h, ("#", ""), "dead href")
            self.assertTrue(h.startswith("/"), "unexpected off-site link in the hero: %s" % h)
            target = ROOT / h.strip("/") / "index.html" if h != "/" else ROOT / "index.html"
            self.assertTrue(target.exists(), h)
        for m in re.finditer(r'<a\s[^>]*href="%s"[^>]*>' % re.escape(book), self.block):
            tag = m.group(0)
            self.assertNotIn('target="_blank"', tag)
            self.assertNotIn('rel="noopener"', tag)
        self.assertEqual(re.findall(r'<span class="hh-soon', self.block), [])
        self.assertNotIn("Coming soon", self.block)
        self.assertNotIn("hh-brand", self.block)
        self.assertNotIn("hh-mark", self.block)

    def test_forbidden_labels_and_links(self):
        low = self.block.lower()
        for bad in ("x.com", "twitter.com", "savepick", "saveticker", "\uc138\uc774\ube0c\ud53d"):
            self.assertNotIn(bad, low)
        self.assertIsNone(re.search(r"[\uac00-\ud7af]", self.block), "site copy is American English")

    def test_forbidden_does_not_match_host_substring(self):
        # official Nasdaq source URLs contain the letters "x.com" inside nasdaqomx.com
        self.assertIsNone(home_hero.FORBIDDEN.search(
            "https://indexes.nasdaqomx.com/Index/Overview/SOX"))
        self.assertIsNotNone(home_hero.FORBIDDEN.search("https://x.com/foo"))
        self.assertIsNotNone(home_hero.FORBIDDEN.search("https://twitter.com/foo"))

    def test_regime_is_not_duplicated_into_the_hero(self):
        # the regime label and numbers stay as plain HTML in market-read / regime-summary only
        self.assertNotIn("Stagflation", self.block)

    def test_render_is_idempotent(self):
        once = home_hero.MARK_RE.sub(lambda _m: home_hero.block_html(self.data), self.home, count=1)
        twice = home_hero.MARK_RE.sub(lambda _m: home_hero.block_html(self.data), once, count=1)
        self.assertEqual(once, twice)
        self.assertEqual(once, self.home)


if __name__ == "__main__":
    unittest.main()


class HomeHeroFromClose(unittest.TestCase):
    """--from-close prefills mechanical fields; --check catches a stale hero."""

    def test_hero_is_not_stale_vs_published_closes(self):
        data = json.loads((ROOT / "data" / "home_hero.json").read_text(encoding="utf-8"))
        errors = home_hero.freshness_errors(data)
        self.assertEqual(errors, [], errors)

    def test_check_fails_when_hero_older_than_newest_close(self):
        data = json.loads((ROOT / "data" / "home_hero.json").read_text(encoding="utf-8"))
        latest = home_hero.latest_of("korea-close")
        self.assertIsNotNone(latest)
        older = next(c for c in home_hero.listed_closes()
                     if c["kind"] == "korea-close" and c["href"] != latest["href"])
        data["basis"]["korea_close"] = older["href"]
        data["recap"]["take"]["sources"] = [older["href"]]
        errors = home_hero.freshness_errors(data)
        self.assertTrue(any("korea_close" in e for e in errors), errors)
        self.assertTrue(any("take does not cite" in e for e in errors), errors)

    def test_from_close_dry_run_matches_current_korea_hero(self):
        import shutil
        import tempfile
        # After a US Close refresh, re-running Korea from-close may change pulse
        # and as_of; the KOSPI spark and candidates must still match. Re-running
        # the Close that last wrote the mechanical fields must be a no-op.
        korea = home_hero.latest_of("korea-close")
        self.assertIsNotNone(korea)
        official = home_hero.official_close_level(
            home_hero.load_close(korea["slug"])["markdown"], "KOSPI")
        official_fmt = "{:,.2f}".format(official)
        us = home_hero.latest_of("us-close")
        orig_json = (ROOT / "data" / "home_hero.json").read_bytes()
        orig_home = (ROOT / "index.html").read_bytes()
        live = json.loads(orig_json)
        tmp = Path(tempfile.mkdtemp(prefix="hero-from-close-"))
        try:
            data_path = tmp / "home_hero.json"
            cand_path = tmp / "home_hero_candidates.json"
            index_path = tmp / "index.html"
            shutil.copy(ROOT / "data" / "home_hero.json", data_path)
            shutil.copy(ROOT / "index.html", index_path)
            k = home_hero.from_close(korea["slug"], data_path=str(data_path),
                                     candidates_path=str(cand_path))
            # Korea from-close may rewrite pulse/as_of; it must not touch the live tree
            # or the editorial lines already in the temp copy's take/watch.
            self.assertEqual(k["data"]["recap"]["take"], live["recap"]["take"])
            self.assertEqual(k["data"]["watch"], live["watch"])
            self.assertEqual((ROOT / "data" / "home_hero.json").read_bytes(), orig_json)
            self.assertEqual((ROOT / "index.html").read_bytes(), orig_home)
            spark = k["spark"]
            self.assertEqual(spark["official_close"], official)
            self.assertEqual(spark["values"][-1], official)
            self.assertEqual(spark["dates"][-1], korea["session"].isoformat())
            live_spark = next(s["spark"] for s in live["recap"]["signal"] if s.get("spark"))
            self.assertEqual(spark["values"], live_spark["values"])
            self.assertEqual(spark["dates"], live_spark["dates"])
            self.assertEqual(spark["source_note"], live_spark["source_note"])
            self.assertGreaterEqual(len(k["candidates"]["numbers"]), 4)
            self.assertTrue(any(n["label"] == "KOSPI" and n["value"] == official_fmt
                                for n in k["candidates"]["numbers"]))
            self.assertTrue(k["candidates"]["next"])
            self.assertIsNone(home_hero.FORBIDDEN.search(json.dumps(k["candidates"])))
            # The Close that last wrote pulse/as_of is a no-op on mechanical fields.
            # basis.korea_close and basis.us_close can both be current at once, so
            # do not key off href presence alone.
            as_of = live["basis"].get("as_of") or ""
            if "Korea Close publication" in as_of:
                applied = korea
            elif "US Close publication" in as_of:
                applied = us
            else:
                applied = korea
            data_path.write_bytes(orig_json)
            r = home_hero.from_close(applied["slug"], data_path=str(data_path),
                                     candidates_path=str(cand_path))
            self.assertFalse(r["json_changed"])
            self.assertEqual(r["data"]["pulse"], live["pulse"])
            self.assertEqual(r["data"]["basis"], live["basis"])
            self.assertEqual(data_path.read_bytes(), orig_json)
            self.assertEqual((ROOT / "index.html").read_bytes(), orig_home)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_next_events_come_from_close_body_not_facts_txt(self):
        import shutil
        import tempfile
        # A QA folder whose facts.txt lists an event the author cut from the body.
        body = (
            "# Korea Close | December 10, 2026\n\n"
            "## The close\n\nKOSPI 5,351.09, up 90.21 points, or 1.71 percent.\n\n"
            "## Next\n\n"
            "December 10, evening KST: U.S. November CPI, per Yonhap and Daishin Securities.\n\n"
            "December 11: settlement of the Bank of Korea's 1.5 trillion won outright KTB purchase, per Maeil Ilbo.\n\n"
            "## Sources\n\n- Yonhap.\n"
        )
        facts = (
            "Korea Close | December 10, 2026 (Thursday) - facts check list\n"
            "KOSPI close 5,351.09, +90.21 pts, +1.71% (Yonhap/KRX)\n"
            "Next: US Nov CPI Dec 10 evening KST (Yonhap, Daishin/MK); "
            "Jensen Huang closed House Intelligence hearing Dec 10 2 p.m. ET = Dec 11 4 a.m. KST (house.gov); "
            "BOK 1.5 trillion won KTB purchase settlement Dec 11 (Maeil Ilbo)\n"
            "Proper nouns: Yonhap, Jensen Huang, House Intelligence Committee\n"
        )
        tmp = Path(tempfile.mkdtemp(prefix="hero-next-body-"))
        try:
            folder = tmp / "korea-close-20261210"
            folder.mkdir()
            (folder / "post.md").write_text(body, encoding="utf-8")
            (folder / "facts.txt").write_text(facts, encoding="utf-8")
            (folder / "meta.txt").write_text(
                "title: Korea Close | December 10, 2026\nslug: korea-close-december-10-2026\n"
                "date: 2026-12-10\ntime: 17:00\n", encoding="utf-8")
            data_path = tmp / "home_hero.json"
            cand_path = tmp / "home_hero_candidates.json"
            shutil.copy(ROOT / "data" / "home_hero.json", data_path)
            k = home_hero.from_close(str(folder), data_path=str(data_path),
                                     candidates_path=str(cand_path))
            texts = [n["text"] for n in k["candidates"]["next"]]
            self.assertEqual(texts, [
                "December 10, evening KST: U.S. November CPI, per Yonhap and Daishin Securities.",
                "December 11: settlement of the Bank of Korea's 1.5 trillion won outright KTB purchase, per Maeil Ilbo.",
            ])
            blob = json.dumps(k["candidates"]["next"])
            self.assertNotIn("Huang", blob)
            self.assertNotIn("Proper nouns", blob)
            # Same result when the published Close is loaded by slug (no facts.txt).
            by_slug = home_hero.from_close("korea-close-december-10-2026", data_path=str(data_path),
                                           candidates_path=str(tmp / "cand2.json"))
            self.assertEqual([n["text"] for n in by_slug["candidates"]["next"]], texts)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_watch_footer_is_derived_from_watch_line_sources(self):
        import copy
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        m = re.search(r"<!-- home-hero -->(.*?)<!-- /home-hero -->", home, re.S)
        block_live = m.group(1) if m else ""
        d = json.loads((ROOT / "data" / "home_hero.json").read_text(encoding="utf-8"))
        wt = d["watch"]
        # Stale stored note must not leak into the rendered footer.
        wt["note"] = "Dates: Korea Close, Dec 10, and Korea Close, Dec 9. Scenarios, not forecasts."
        for it in wt["items"]:
            it["sources"] = ["/articles/korea-close-december-10-2026/"]
        self.assertEqual(home_hero.watch_footer(wt),
                         "Dates: Korea Close, Dec 10. Scenarios, not forecasts.")
        block = home_hero.block_html(d)
        self.assertIn("Dates: Korea Close, Dec 10. Scenarios, not forecasts.", block)
        self.assertNotIn("Korea Close, Dec 9. Scenarios", block)
        # Two cited Closes: listed in order of first citation.
        wt["items"][1]["sources"] = ["/articles/us-close-december-9-2026/"]
        self.assertEqual(home_hero.watch_footer(wt),
                         "Dates: Korea Close, Dec 10, and US Close, Dec 9. Scenarios, not forecasts.")
        # The live page footer matches the Closes its Watch lines cite.
        live = json.loads((ROOT / "data" / "home_hero.json").read_text(encoding="utf-8"))
        live_footer = home_hero.watch_footer(live["watch"])
        self.assertIn('<p class="hh-src">%s</p>' % live_footer, block_live)

    def test_sparkline_uses_official_close_not_delayed_history(self):
        """Last point is always the official Close. Delayed same-day history is
        ignored; a history row that already matches the official close is fine."""
        close = home_hero.load_close("korea-close-december-3-2026")
        official = home_hero.official_close_level(close["markdown"], "KOSPI")
        self.assertEqual(official, 5518.27)
        live = home_hero.history_series("KOSPI")
        session = "2026-12-03"
        delayed = 5493.76  # 15:41 KST ticker value before the official close landed

        def with_session(points, value):
            out = [dict(p) for p in points if p.get("date") != session]
            out.append({"date": session, "value": value})
            return out

        cases = {
            "live": live,
            "delayed": with_session(live, delayed),
            "settled": with_session(live, official),
        }
        for label, hist in cases.items():
            spark = home_hero.build_spark(close, history=hist)
            self.assertEqual(spark["values"][-1], official, label)
            self.assertEqual(spark["dates"][-1], session, label)
            hist_map = {p["date"]: round(p["value"], 2) for p in hist}
            if hist_map.get(session) != official:
                self.assertNotEqual(spark["values"][-1], hist_map.get(session), label)
            for d, v in list(zip(spark["dates"], spark["values"]))[:-1]:
                self.assertEqual(hist_map.get(d), v, "%s %s" % (label, d))
                self.assertLess(d, session)
