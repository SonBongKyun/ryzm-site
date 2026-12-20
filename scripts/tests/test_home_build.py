"""Deployment invariants and dial geometry, without a network or a browser."""
import html
import json
from pathlib import Path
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
from pipeline.tools_pages import render_compass_svg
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
        for row, source in zip(rows, breaking):
            self.assertEqual(flat(row.find(".//strong")), flat(source.find("details/summary") if source.find("details") is not None else source.find("span[@class='b-head']")))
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
        articles = tree.findall(".//div[@class='feed']/article")
        self.assertGreater(len(articles), 0)
        _, cards = validate_document(topics.retag(self.source))  # only the Korea topic may change
        for card in articles:  # the one addition: a link to the publisher
            for link in card.findall(".//p[@class='n-orig']"):
                self.assertEqual(link.find("a").get("rel"), "noopener")
                next(node for node in card.iter() if link in list(node)).remove(link)
        texts = lambda card: (card.attrib, [t for t in card.itertext() if t.strip()])  # noqa: E731
        self.assertEqual([texts(c) for c in cards], [texts(c) for c in articles])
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
        self.assertEqual((self.root / "updates/index.html").read_text(encoding="utf-8").count(card), 100)

    def test_changed_boundaries_fail_before_overwriting_the_page(self):
        source = self.source.replace('id="feed-status"', 'id="other"')
        self.page.write_text(source, encoding="utf-8")
        with self.assertRaises(ValueError):
            build(self.root)
        self.assertEqual(source, self.page.read_text(encoding="utf-8"))


class Dial(unittest.TestCase):
    def test_previous_week_label_fits_at_both_rims_and_inside(self):
        # Allow 60 SVG units for six tracked monospace glyphs plus a halo.
        points = [(x, y) for x in range(-50, 51, 5) for y in range(-50, 51, 5)]
        for x, y in points + [(-38.2, 20.4), (38.2, 20.4)]:
            with self.subTest(x=x, y=y):
                svg = render_compass_svg({"compass": {"prev_needle": {"x": x, "y": y}}})
                node = ElementTree.fromstring(svg).find(".//text[@class='cmp-ghost-t']")
                self.assertEqual(node.text, "1W AGO")
                left = float(node.get("x")) - {"start": 0, "middle": 30, "end": 60}[node.get("text-anchor")]
                self.assertGreaterEqual(left, 4)
                self.assertLessEqual(left + 60, 296)
                self.assertTrue(16 <= float(node.get("y")) <= 290)

    def test_dark_dial_overrides_paper_even_when_loaded_first(self):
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
            self.assertGreaterEqual((luminance(text) + .05) / (luminance("--rd-bg") + .05), 4.5)
