"""Compact home top: the intro and tools lead, detail sits in closed <details>, nothing is dropped."""
import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import home_hero  # noqa: E402

INDEX = (ROOT / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "assets" / "css" / "palette.css").read_text(encoding="utf-8")
DATA = json.loads((ROOT / "data" / "home_hero.json").read_text(encoding="utf-8"))
BLOCK = re.search(r"<!-- home-hero -->.*?<!-- /home-hero -->", INDEX, re.S).group(0)


class Tree(HTMLParser):
    """Records, for every tag, the stack of open ancestors (as tag.class strings)."""

    def __init__(self):
        super().__init__()
        self.stack, self.found = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.found.append((tag, a, list(self.stack)))
        if tag not in ("br", "img", "input", "link", "meta", "path", "circle"):
            self.stack.append("%s.%s" % (tag, (a.get("class") or "").split(" ")[0]))

    def handle_endtag(self, tag):
        while self.stack and not self.stack[-1].startswith(tag + "."):
            self.stack.pop()
        if self.stack:
            self.stack.pop()


def tree():
    t = Tree()
    t.feed(BLOCK)
    return t.found


class HeroMarkup(unittest.TestCase):
    def test_region_matches_the_generator_output(self):
        self.assertEqual(BLOCK, home_hero.block_html(DATA))

    def test_question_take_and_dates_stay_visible_plain_html(self):
        for tag, attrs, anc in tree():
            cls = (attrs.get("class") or "").split(" ")
            if "hh-take" in cls or "hh-q" in cls or "hh-pulse" in cls:
                self.assertFalse([a for a in anc if a.startswith("details.")], cls)
        self.assertIn(DATA["recap"]["take"]["text"].split(",")[0].replace("'", "&#x27;"), BLOCK)

    def test_signal_and_noise_are_in_one_closed_details(self):
        det = [f for f in tree() if f[0] == "details" and "hh-more" in (f[1].get("class") or "")]
        self.assertEqual(len(det), 1)
        self.assertNotIn("open", det[0][1])
        more = BLOCK[BLOCK.index('<details class="hh-more">'):]
        more = more[:more.index("</details>")]
        for s in DATA["recap"]["signal"]:
            self.assertIn(home_hero.e(s["head"]), more)
        for n in DATA["recap"]["noise"]:
            self.assertIn(home_hero.e(n["tag"]), more)
        self.assertIn("<summary>", more)
        self.assertIn('class="hh-chart"', more)  # the sparkline stays with its item

    def test_each_watch_event_is_a_details_with_the_if_line_inside(self):
        evs = [f for f in tree() if f[0] == "details" and "hh-ev" in (f[1].get("class") or "")]
        self.assertEqual(len(evs), len(DATA["watch"]["items"]))
        for it in DATA["watch"]["items"]:
            self.assertIn(home_hero.e(it["if"]), BLOCK)
            self.assertIn("<h3>%s</h3></summary>" % home_hero.e(it["head"]), BLOCK)
            self.assertIn(home_hero.e(it["when"]), BLOCK)
        self.assertEqual(BLOCK.count("</summary>"), len(evs) + 2)
        self.assertEqual(BLOCK.count("<summary>"), len(evs) + 2)

    def test_summary_content_is_phrasing_or_headings_only(self):
        for tag, attrs, anc in tree():
            if tag in ("div", "p", "section", "ul", "ol", "li", "article", "details") and "summary." in anc:
                self.fail("block-level <%s> inside <summary>" % tag)

    def test_closed_by_default_in_the_generator(self):
        self.assertEqual(home_hero.OPEN_EVENTS, 0)
        self.assertNotRegex(BLOCK, r"<details[^>]* open")

    def test_links_book_and_no_dead_or_forbidden_targets(self):
        self.assertIn('href="/book/priced-in/"', BLOCK)
        self.assertNotIn('href="#"', BLOCK)
        self.assertNotRegex(BLOCK, r"x\.com|twitter\.com|SavePick|saveticker", )
        self.assertNotIn("<script", BLOCK)


class PageOrder(unittest.TestCase):
    def test_home_reading_order(self):
        # BREAKING sits right under the intro: nothing may be placed between them (RD-44).
        sections = ("> header", "> .intro", "#breaking", "> .home-hero", "> .ryzm-dash",
                    ".home-panels-wrap", "> .market-read", "> .ticker-bar",
                    ".layout", "#frameworks", "> .subscribe", "> footer")
        orders = []
        for sel in sections:
            rules = re.findall(r"body:has\(> section\.market-read\) %s \{ order: (-?\d+);" % re.escape(sel), CSS)
            self.assertTrue(rules, sel)
            orders.append(int(rules[-1]))
        self.assertEqual(orders, sorted(set(orders)))

    def test_breaking_is_the_first_block_after_the_intro(self):
        def order(sel):
            rules = re.findall(r"body:has\(> section\.market-read\) %s \{ order: (-?\d+);" % re.escape(sel), CSS)
            self.assertTrue(rules, sel)
            return int(rules[-1])
        breaking = order("#breaking")
        self.assertLess(order("> .intro"), breaking)
        for sel in ("> .home-hero", "> .ryzm-dash", ".home-panels-wrap", "> .market-read", "> .ticker-bar",
                    "> .mkt-rail", ".layout", "#frameworks", "> .subscribe"):
            self.assertGreater(order(sel), breaking, sel)
        # after the reading-order block, only one plain rule may set the order of #breaking
        tail = CSS[CSS.index("/* Home reading order."):]
        plain = re.findall(r"^[^\n{]*#breaking\s*\{[^}]*\border:\s*(-?\d+)", tail, re.M)
        self.assertEqual(plain, ["0"])

    def test_mobile_lead_is_visible(self):
        self.assertIn('class="intro-lead"', INDEX)
        self.assertNotRegex(CSS, r"\.intro-lead\s*\{[^}]*display:\s*none")
        self.assertIn('class="hh-schedule"', BLOCK)
        self.assertIn('<summary>Next up, as conditions</summary>', BLOCK)

    def test_protected_regions_and_markers_are_all_still_there_once(self):
        for m in ("<!-- ticker -->", "<!-- /ticker -->", "<!-- market-read -->", "<!-- /market-read -->",
                  "<!-- ryzm-dash -->", "<!-- /ryzm-dash -->", "<!-- regime-summary -->", "<!-- /regime-summary -->",
                  "<!-- home-hero -->", "<!-- /home-hero -->", 'class="breaking-list"', "data-ryzm-nav"):
            self.assertEqual(INDEX.count(m), 1 if m != "data-ryzm-nav" else INDEX.count(m), m)
            self.assertGreaterEqual(INDEX.count(m), 1, m)
        # source order in the file is unchanged: hero, intro, market-read, dash, then main
        marks = [INDEX.index(x) for x in ("<!-- /ticker -->", "<!-- home-hero -->", '<section class="intro">',
                                          "<!-- market-read -->", "<!-- ryzm-dash -->", '<main id="main">')]
        self.assertEqual(marks, sorted(marks))

    def test_compact_css_is_present_and_keeps_the_spacing(self):
        self.assertIn(".hh-more > summary", CSS)
        self.assertIn(".hh-ev > summary", CSS)
        self.assertIn("summary:focus-visible", CSS)
        self.assertIn(".hh-card { padding: 24px 28px 20px !important; }", CSS)  # RD-36 card padding untouched
        self.assertIn("width: calc(100% - 96px) !important; /* 48px each side", CSS)  # side margins untouched


if __name__ == "__main__":
    unittest.main()
