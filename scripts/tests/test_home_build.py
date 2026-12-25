"""Deployment invariants and dial geometry, without a network or a browser."""
import html
import json
import math
from pathlib import Path
import random
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import html5lib

import build_articles
import close_ending
import topics
import color_cards
import news_home
from build_home import build
from pipeline import scoring, tools_pages
from pipeline.tools_pages import render_bubble_svg, render_compass_svg
from validate_home import validate_document

ROOT = Path(__file__).resolve().parents[2]


class HomeBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "assets/css").mkdir(parents=True)
        self.page = self.root / "index.html"
        self.source = (ROOT / "index.html").read_text(encoding="utf-8")
        self.page.write_text(self.source, encoding="utf-8")
        (self.root / "data").mkdir()
        self.state = (ROOT / "data/dashboard_state.json").read_text(encoding="utf-8")
        (self.root / "data/dashboard_state.json").write_text(self.state, encoding="utf-8")

    def home(self):
        build(self.root)
        return self.page.read_text(encoding="utf-8")

    def test_home_updates_and_tools_are_counted(self):
        self.home()
        for name in ("index.html", "updates/index.html", "tools/index.html"):
            page = (self.root / name).read_text(encoding="utf-8")
            self.assertEqual(page.count(close_ending.VISITS + "\n" + close_ending.COUNTER), 1, name)
            self.assertEqual(page.count(close_ending.COUNTER), 1, name)

    def test_build_keeps_the_news_and_transfers_every_card_once(self):
        breaking, cards = validate_document(self.source)
        home = self.home()
        rows, _ = validate_document(home)
        rows = rows.findall("li[@data-cat]")
        self.assertEqual(len(rows), len(breaking))
        flat = lambda node: " ".join(" ".join(node.itertext()).split())  # noqa: E731
        words = lambda node: " ".join("".join(node.itertext()).split())  # noqa: E731  # a marked figure adds no space
        for row, source in zip(rows, breaking):
            self.assertEqual(words(row.find(".//strong")), words(source.find("details/summary") if source.find("details") is not None else source.find("span[@class='b-head']")))
            for text in source.findall("details/p"):
                self.assertIn(flat(text), flat(row))
            stamp = source.findtext("span[@class='b-time']")
            self.assertEqual(row.findtext(".//time"), stamp.split(", ")[1].replace(" KST", ""))
            self.assertEqual(row.get("data-cat"), row.findtext(".//span[@class='n-tag']"))
        self.assertIn("All %d updates" % len(cards), home)
        archive = (self.root / "updates/index.html").read_text(encoding="utf-8")
        tree = html5lib.parse(archive, namespaceHTMLElements=False)
        self.assertIn('href="/assets/css/home.css"', archive)
        self.assertIn('href="/assets/css/palette.css"', archive)
        latest = tree.findall(".//div[@class='feed']/article")
        self.assertGreater(len(latest), 0)
        months = sorted(self.root.glob("updates/*/index.html"), reverse=True)
        articles = [card for path in months for card in html5lib.parse(path.read_text(encoding="utf-8"), namespaceHTMLElements=False).findall(".//div[@class='feed']/article")]
        named = [card.attrib.pop("id") for card in articles]  # the address of each card is the second addition
        self.assertEqual(len(set(named)), len(cards))
        self.assertEqual([card.get("id") for card in latest], named[:len(latest)])  # the latest days are the top of the same list
        days = [h.get("id") for path in months for h in html5lib.parse(path.read_text(encoding="utf-8"), namespaceHTMLElements=False).findall(".//h2[@class='feed-day']")]
        self.assertEqual(days, sorted(set(days), reverse=True))
        _, cards = validate_document(topics.retag(self.source))  # only the Korea topic may change
        for card in articles:  # the one addition: a link to the publisher
            for link in card.findall(".//p[@class='n-orig']"):
                self.assertEqual(link.find("a").get("rel"), "noopener")
                next(node for node in card.iter() if link in list(node)).remove(link)
        texts = lambda card: (sorted(card.attrib.items()), [t for t in card.itertext() if t.strip()])  # noqa: E731
        self.assertEqual(sorted(texts(c) for c in cards), sorted(texts(c) for c in articles))  # a card out of order moves to its day
        for path in months:
            page = path.read_text(encoding="utf-8")
            self.assertNotIn('href="https://www.saveticker', page)
            self.assertIn('<link rel="canonical" href="https://ryzm.app/updates/%s/">' % path.parent.name, page)
            self.assertIn('"position": 3', page)
        self.assertNotIn('href="https://www.saveticker', archive)
        self.assertNotIn("<style>", home.split("</head>")[0])
        self.assertNotIn("saveticker", home)
        self.assertEqual((self.root / "assets/css/home.css").read_text(encoding="utf-8"),
                         self.source.split("<style>", 1)[1].split("</style>", 1)[0])
        ld = re.compile(r'<script type="application/ld\+json" id="ryzm-jsonld">(.*?)</script>', re.S)
        graph = json.loads(ld.search(self.source).group(1))["@graph"]
        live = json.loads(ld.search(home).group(1))["@graph"]
        self.assertEqual([n["@id"] for n in live], [n["@id"] for n in graph if n["@type"] != "ItemList"])
        self.assertNotIn("dateModified", ld.search(home).group(1))
        build(self.root)
        self.assertEqual(home, self.page.read_text(encoding="utf-8"))
        self.assertEqual(archive, (self.root / "updates/index.html").read_text(encoding="utf-8"))

    def test_updates_that_cannot_be_split_stay_on_one_page(self):
        self.page.write_text(self.source.replace('<div class="feed">', '<div class="feed"><p>Loose text</p>', 1), encoding="utf-8")
        build(self.root)
        archive = (self.root / "updates/index.html").read_text(encoding="utf-8")
        self.assertEqual(archive.count('<article class="card"'), self.source.count('<article class="card"'))
        self.assertNotIn("feed-months", archive)
        self.assertEqual(list(self.root.glob("updates/*/index.html")), [])

    def test_a_second_build_does_not_accept_a_missing_month(self):
        build(self.root)
        next(self.root.glob("updates/*/index.html")).unlink()
        with self.assertRaises(ValueError):
            build(self.root)

    def test_headlines_are_grouped_by_day_in_published_order(self):
        tree = html5lib.parse(self.home(), namespaceHTMLElements=False)
        days = [h.get("data-day") for h in tree.iterfind(".//li/h2")]
        published = [m.split(",")[0] for m in re.findall(r'class="b-time">([^<]+)', self.source)]
        self.assertEqual(days, list(dict.fromkeys(published)))

    def test_one_h1_one_key_section_and_the_four_menu_items(self):
        tree = html5lib.parse(self.home(), namespaceHTMLElements=False)
        self.assertEqual(len(tree.findall(".//h1")), 1)
        self.assertEqual(len(tree.findall(".//a[@class='key']")), 3)
        ids = {n.get("id") for n in tree.iter() if n.get("id")}
        for card in tree.findall(".//a[@class='key']"):
            self.assertIn(card.get("href")[1:], ids)
        self.assertEqual([a.get("href") for a in tree.findall(".//header//nav/a")],
                         ["/", "/briefs/", "/articles/frameworks/", "/tools/"])
        self.assertEqual(tree.find(".//a[@class='side-dial']/strong").text, json.loads(self.state)["regime"]["label"])

    def test_an_unreadable_row_stops_the_build_before_the_page_changes(self):
        broken = self.source.replace('<span class="b-time">', '<span class="b-clock">', 1)
        self.page.write_text(broken, encoding="utf-8")
        with self.assertRaises(ValueError):
            build(self.root)
        self.assertEqual(self.page.read_text(encoding="utf-8"), broken)

    def test_an_unclosed_row_stops_the_build(self):
        head, tail = self.source.split('<ul class="breaking-list">', 1)
        self.page.write_text(head + '<ul class="breaking-list">' + tail.replace("</li>", "", 1), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not closed"):
            build(self.root)

    def test_an_old_or_missing_dial_is_never_called_current(self):
        source = self.source
        for change, label, read in ((lambda s: s["compass"].update(stale=True), "Regime Dial, last reading", "Last market read"),
                                    (lambda s: s.update(compass=None), None, None)):
            state = json.loads(self.state)
            change(state)
            self.page.write_text(source, encoding="utf-8")
            (self.root / "data/dashboard_state.json").write_text(json.dumps(state), encoding="utf-8")
            home = self.home()
            tools = (self.root / "tools/index.html").read_text(encoding="utf-8")
            self.assertNotIn("Regime Dial now", home)
            self.assertNotIn("<h2>Market read</h2>", tools)
            for text, page in ((label, home), (read, tools)):
                if text:
                    self.assertIn(text, page)
                else:
                    self.assertNotIn('class="side-dial"', home)

    def test_a_row_keeps_its_address_when_news_arrives(self):
        rows = news_home.rows_of(self.source)
        first = '<li data-src="https://example.com/new"><span class="b-time">Dec 20, 23:59 KST</span><span class="tag blue">FX</span><span class="b-head">New</span></li>'
        after = news_home.rows_of(self.source.replace('<ul class="breaking-list">', '<ul class="breaking-list">' + first))
        self.assertEqual([r["key"] for r in after[1:]], [r["key"] for r in rows])
        self.assertEqual(len({r["key"] for r in after}), len(after))

    def test_moved_sections_land_on_briefs_frameworks_and_tools(self):
        for path in ("briefs/index.html", "articles/frameworks/index.html"):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text((ROOT / path).read_text(encoding="utf-8"), encoding="utf-8")
        (self.root / "data/home_hero.json").write_text((ROOT / "data/home_hero.json").read_text(encoding="utf-8"), encoding="utf-8")
        for source in json.loads((ROOT / "data/home_hero.json").read_text(encoding="utf-8"))["recap"]["sources"]:
            shutil.copytree(ROOT / source["href"].strip("/"), self.root / source["href"].strip("/"))
        hero = json.loads((ROOT / "data/home_hero.json").read_text(encoding="utf-8"))
        build(self.root)
        read = lambda p: html.unescape((self.root / p).read_text(encoding="utf-8"))  # noqa: E731
        briefs = read("briefs/index.html")
        for text in [hero["recap"]["take"]["text"]] + [x["if"] for x in hero["watch"]["items"]] + \
                [x["text"] for x in hero["recap"]["signal"] + hero["recap"]["noise"]]:
            self.assertEqual(briefs.count(text), 1, text[:40])
        closes = color_cards.close_cards(self.root, hero["recap"]["sources"])
        self.assertEqual(briefs.count('class="key"'), len(closes) + 1)  # and the newest brief
        self.assertLess(briefs.index('class="keys'), briefs.index("Market recap"))
        self.assertIn("Credit leads equities", read("articles/frameworks/index.html"))
        self.assertIn("Korea transmission", read("tools/index.html"))

    def test_an_unreadable_list_page_never_blocks_the_news_deploy(self):
        (self.root / "briefs").mkdir()
        (self.root / "briefs/index.html").write_bytes(b"\xff\xfe broken")
        self.assertIn('class="news-list"', self.home())

    def test_a_broken_recap_file_never_blocks_the_news_deploy(self):
        (self.root / "data/home_hero.json").write_text('{"recap": []}', encoding="utf-8")
        self.assertIn('class="news-list"', self.home())

    def test_updates_metadata_and_sitemap_survive_rebuild(self):
        build(self.root)
        url = "https://ryzm.app/updates/"
        page = (self.root / "updates/index.html").read_text(encoding="utf-8")
        head = html5lib.parse(page, namespaceHTMLElements=False).find("head")
        self.assertEqual(head.find("link[@rel='canonical']").get("href"), url)
        meta = {tag.get("property") or tag.get("name"): tag.get("content") for tag in head.findall("meta")}
        self.assertEqual(meta["robots"], "index, follow, max-snippet:-1")
        self.assertEqual(meta["og:url"], url)
        self.assertEqual(meta["og:site_name"], "RYZM")
        self.assertEqual(meta["og:type"], "website")
        self.assertEqual(meta["twitter:card"], "summary_large_image")
        for key in ("og:", "twitter:"):
            self.assertEqual(meta[key + "title"], head.findtext("title"))
            self.assertEqual(meta[key + "description"], meta["description"])
            self.assertEqual(meta[key + "image"], "https://ryzm.app/og-image.png")
        ld = [json.loads(t.text) for t in head.findall("script[@type='application/ld+json']")]
        data = {t["@type"]: t for t in ld}
        self.assertEqual(data["CollectionPage"]["url"], url)
        crumbs = data["BreadcrumbList"]
        self.assertEqual(data["CollectionPage"]["breadcrumb"]["@id"], crumbs["@id"])
        self.assertEqual([x["item"] for x in crumbs["itemListElement"]], ["https://ryzm.app/", url])
        with patch.object(build_articles, "ROOT", str(self.root)), patch.object(build_articles, "load_korea_briefs", return_value=[]):
            build_articles.write_sitemap([])
        for root in (ROOT, self.root):
            sitemap = ElementTree.parse(root / "sitemap.xml")
            self.assertEqual([e.text for e in sitemap.findall(".//{*}loc")].count(url), 1)

    def test_updates_shell_works_without_home_tab_handlers(self):
        build(self.root)
        page = (self.root / "updates/index.html").read_text(encoding="utf-8")
        body = html5lib.parse(page, namespaceHTMLElements=False).find("body")
        self.assertEqual(body.find("header//a[@class='logo']").get("href"), "/")
        nav = body.find("header//nav")
        self.assertEqual(nav.find("a[@class='active']").get("href"), "/")
        self.assertEqual([a.get("href") for a in nav.findall("a")],
                         ["/", "/briefs/", "/articles/frameworks/", "/tools/"])
        tabs = body.find(".//div[@class='sec-tabs']")
        self.assertEqual([a.get("href") for a in tabs.findall("a")], ["/", "/updates/"])
        self.assertNotIn("data-feed-link", page)
        self.assertIsNotNone(body.find("header//a[@href='/subscribe/']"))
        self.assertIsNotNone(body.find("footer"))
        forms = body.findall(".//form")
        self.assertEqual(len(forms), 1)
        self.assertEqual(forms[0].get("action"), "https://ryzm6121.substack.com/subscribe")
        ids = [node.get("id") for node in body.iter() if node.get("id")]
        self.assertEqual(len(ids), len(set(ids)))

    def test_tools_page_carries_the_calendar_and_the_current_reading(self):
        # A fixed event, so the test does not depend on this week's releases.
        item = ('<div class="calendar-card"><div class="calendar-item" data-ts="2030-01-01T22:30:00+09:00">'
                '<div class="cal-time">Jan 1</div><div>Test release</div><div></div></div></div>')
        source = re.sub(r'(<aside id="calendar".*?)</aside>', lambda m: m.group(1)
                        .replace('class="calendar-card"', 'class="old-card"') + item + "</aside>", self.source, flags=re.S)
        self.page.write_text(source, encoding="utf-8")
        build(self.root)
        page = (self.root / "tools/index.html").read_text(encoding="utf-8")
        tree = html5lib.parse(page, namespaceHTMLElements=False)
        def events(doc):
            return [" ".join("".join(n.itertext()).split()) for n in doc.iterfind(".//*[@class='calendar-item']")]
        self.assertEqual(events(tree), ["Jan 1Test release"])
        state = json.loads(self.state)
        self.assertIn("<strong>%s</strong>" % state["regime"]["label"], page)
        self.assertEqual(tree.find("head/link[@rel='canonical']").get("href"), "https://ryzm.app/tools/")
        for href in ("/regime-dial/", "/priced-in-map/", "/regime/", "/tools/#calendar"):
            self.assertIn('href="%s"' % href, page)
        ids = [node.get("id") for node in tree.iter() if node.get("id")]
        self.assertEqual(len(ids), len(set(ids)))

    def tools_with(self, change):
        state = json.loads(self.state)
        change(state)
        (self.root / "data/dashboard_state.json").write_text(json.dumps(state), encoding="utf-8")
        build(self.root)
        return (self.root / "tools/index.html").read_text(encoding="utf-8")

    def test_missing_bubbles_never_block_the_news_deploy(self):
        page = self.tools_with(lambda s: s["bubble_map"].update(bubbles=[]))
        self.assertIn("Scores are unavailable right now.", page)

    def test_cached_scores_are_not_called_current(self):
        page = self.tools_with(lambda s: [b.update(stale=True) for b in s["bubble_map"]["bubbles"]])
        self.assertIn("Scores are unavailable right now.", page)
        self.assertNotIn("Highest tension now", page)

    def test_a_missing_dial_never_blocks_the_news_deploy(self):
        page = self.tools_with(lambda s: s.update(compass=None))
        self.assertIn("The reading is unavailable right now.", page)

    def test_a_kept_dial_reading_is_not_shown_as_current(self):
        self.assertIn("Last valid reading, data to 20", self.tools_with(lambda s: s["compass"].update(stale=True)))

    def test_an_empty_calendar_never_blocks_the_news_deploy(self):
        source = re.sub(r'<div class="calendar-item".*?(?=</div>\s*<p class="cal-note">)', "", self.source, flags=re.S)
        self.assertNotIn('class="calendar-item"', source)
        self.page.write_text(source, encoding="utf-8")
        build(self.root)
        self.assertIn("No releases are scheduled", (self.root / "tools/index.html").read_text(encoding="utf-8"))

    def test_feed_growth_does_not_increase_landing_page_size(self):
        build(self.root)
        count = lambda text: re.sub(r"All \d+ updates", "All N updates", text)  # noqa: E731
        original = count(self.page.read_text(encoding="utf-8"))
        card = '<article class="card" data-cat="FX"><h3>Example</h3></article>'
        self.page.write_text(self.source.replace('<div class="feed">', '<div class="feed">' + card * 100),
                             encoding="utf-8")
        build(self.root)
        self.assertEqual(count(self.page.read_text(encoding="utf-8")), original)
        self.assertEqual((self.root / "updates/index.html").read_text(encoding="utf-8").count("<h3>Example</h3></article>"), 100)

    def test_changed_boundaries_fail_before_overwriting_the_page(self):
        source = self.source.replace('id="feed-status"', 'id="other"')
        self.page.write_text(source, encoding="utf-8")
        with self.assertRaises(ValueError):
            build(self.root)
        self.assertEqual(source, self.page.read_text(encoding="utf-8"))


class Dial(unittest.TestCase):
    @staticmethod
    def xy(x, y):
        k = 2.6 * min(1.0, 50.0 / (math.hypot(x, y) or 1))
        return 150 + x * k, 150 - y * k

    def test_no_word_meets_the_needle_the_dots_or_another_word(self):
        # Every place a needle can point to, each with last week's dot near, far and on the other side.
        overlap = lambda a, b: a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]  # noqa: E731
        rim = [(50 * math.cos(math.radians(a)), 50 * math.sin(math.radians(a))) for a in range(0, 360, 12)]
        points = [(x, y) for x in range(-36, 37, 12) for y in range(-36, 37, 12)] + rim + [(-38.2, 20.4), (38.2, 20.4)]
        for x, y in points:
            for gx, gy in ((x * .9 + 3, y * .9 - 2), (x - 14, y + 9), (-x, -y), (y, x), (x, y)):
                tip, ago = self.xy(x, y), self.xy(gx, gy)
                words, at = tools_pages.dial_layout(tip, ago)
                boxes = [tools_pages._word_box(p[0], p[1], w[1]) for p, w in zip(words, tools_pages.DIAL_WORDS)]
                boxes.append(tools_pages._word_box(at[0], at[1], tools_pages.AGO_WIDTH))
                where = (x, y, gx, gy)
                for i, box in enumerate(boxes):
                    self.assertFalse(tools_pages._near(box, tip, 10), (where, i))
                    self.assertFalse(tools_pages._near(box, ago, 4), (where, i))
                    self.assertTrue(-24 <= box[0] and box[2] <= 324 and 0 <= box[1] and box[3] <= 300, (where, i, box))
                    self.assertFalse(any(overlap(box, o) for o in boxes[:i]), (where, i))

    def test_zone_names_stand_outside_the_rim_and_inside_the_picture(self):
        state = {"quadrants": [{"id": q["id"], "label": q["label"]} for q in scoring.QUADRANTS], "compass": {"x": -38.2, "y": 20.4, "prev_needle": {"x": -30, "y": 5}}}
        svg = ElementTree.fromstring(render_compass_svg(state))
        self.assertEqual(svg.get("viewBox"), "-24 0 348 300")
        self.assertEqual(svg.find(".//text[@class='cmp-ghost-t']").text, "1W ago")
        names = [t for t in svg.iter("text") if t.get("class", "").startswith("cmp-ql")]
        self.assertEqual(len(names), 4)
        for t in names:
            y = float(t.get("y"))
            for line in t:
                y += float(line.get("dy"))
                x, wide = float(line.get("x")), 8.2 * len(line.text)  # 15 px sans, the phone size
                x0, x1 = (x, x + wide) if t.get("text-anchor") == "start" else (x - wide, x)
                self.assertTrue(-24 <= x0 and x1 <= 324 and 11 <= y <= 296, line.text)
                self.assertFalse(tools_pages._near((x0, y - 12, x1, y + 3), (150, 150), 146), line.text)

    def test_script_and_page_use_the_same_places(self):
        """The slider redraws the dial in the browser: the numbers there are the ones used here."""
        script = (ROOT / "assets/js/dashboard.js").read_text(encoding="utf-8")
        numbers = lambda text: [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]  # noqa: E731
        block = script[script.index("DIAL_WORDS"):]
        block = block[:block.index(";")]
        self.assertEqual(numbers(block), [float(n) for _name, w, spots in tools_pages.DIAL_WORDS for n in (w, *(v for s in spots for v in s))] + [tools_pages.AGO_WIDTH])


class MapCircles(unittest.TestCase):
    AREA = (40.0, 14.0, 508.0, 266.0)

    def test_circles_never_cover_each_other_and_free_ones_stay(self):
        rng = random.Random(7)
        for case in range(150):
            spots = [(rng.uniform(62, 486), rng.uniform(36, 244), rng.uniform(9, 19), "x") for _ in range(9)]
            if case % 4 == 0:  # the hard case: four readings that are almost the same
                spots[:4] = [(300 + rng.uniform(-4, 4), 140 + rng.uniform(-4, 4), 15, "x") for _ in range(4)]
            at = tools_pages.spread(spots, self.AREA)
            for i, (x, y) in enumerate(at):
                self.assertTrue(40 <= x - spots[i][2] and x + spots[i][2] <= 508 and 14 <= y - spots[i][2] and y + spots[i][2] <= 266, case)
                for j in range(i):
                    self.assertGreaterEqual(math.dist(at[i], at[j]), spots[i][2] + spots[j][2], case)

    def test_free_circles_keep_their_exact_spot(self):
        spots = [(100, 60, 15, "a"), (300, 140, 15, "b"), (306, 144, 15, "c"), (460, 220, 15, "d")]
        at = tools_pages.spread(spots, self.AREA)
        self.assertEqual([at[0], at[3]], [(100, 60), (460, 220)])
        self.assertEqual(tools_pages._exact_mark(spots[0][:2], (*at[0], 15)), "")
        self.assertIn('<circle cx="300.0" cy="140.0"', tools_pages._exact_mark(spots[1][:2], (*at[1], 15)))


class MapEdges(unittest.TestCase):
    @staticmethod
    def bubble(id_, x, y=0, **more):
        return {"id": id_, "label": id_, "priced_in": x, "flow": y, "tension": 40, **more}

    def test_dot_shows_the_reading_and_not_the_place_the_circle_was_moved_to(self):
        svg = render_bubble_svg({"bubble_map": {"bubbles": [self.bubble("full", 100, 30), self.bubble("empty", 0, -30), self.bubble("free", 50)]}})
        marks = svg.split('<g class="bm-marks">')[1].split("</g>")[0]
        self.assertEqual([(float(x), float(y)) for x, y in re.findall(r'<circle cx="([\d.]+)" cy="([\d.]+)"', marks)], [(508.0, 77.0), (40.0, 203.0)])

    def test_page_without_a_fresh_reading_claims_nothing(self):
        for map_, dial in (({"bubbles": []}, {"x": 1, "y": 2, "stale": True}), ({}, {})):
            with tempfile.TemporaryDirectory() as tmp, patch.object(tools_pages, "ROOT", tmp), patch.object(tools_pages, "_prepare_shell", return_value=("", "")):
                tools_pages.build_priced_in_map({"bubble_map": map_, "compass": dial})
                page = (Path(tmp) / "priced-in-map/index.html").read_text(encoding="utf-8")
            self.assertRegex(page, r'id="asset-panel"[^>]* hidden>')
            self.assertNotIn("signals: .", page)
            self.assertEqual("Last reading" in page, bool(dial.get("stale")))


class DialColour(unittest.TestCase):
    def test_dial_text_is_readable_on_its_paper_even_when_loaded_first(self):
        css = (ROOT / "assets/css/palette.css").read_text(encoding="utf-8")
        dial = (ROOT / "regime-dial/index.html").read_text(encoding="utf-8")
        self.assertIn('class="ryzm-dash tool-dial', dial)
        rule = css.split('.ryzm-dash.tool-dial[data-theme="paper"] {', 1)[1].split("}", 1)[0]
        def luminance(var):
            color = re.search(var + r": #([0-9a-f]{6});", rule)[1]
            rgb = [int(color[i:i+2], 16) / 255 for i in (0, 2, 4)]
            linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
            return sum(c * w for c, w in zip(linear, (.2126, .7152, .0722)))
        for text in ("--rd-ink", "--rd-text", "--rd-text-2", "--rd-text-muted"):
            low, high = sorted((luminance(text), luminance("--rd-bg")))
            self.assertGreaterEqual((high + .05) / (low + .05), 4.5)
