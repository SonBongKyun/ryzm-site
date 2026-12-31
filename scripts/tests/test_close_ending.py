"""The end of a Close and the visit counter, on the committed pages and on broken ones."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import html5lib

import close_ending
from close_ending import COUNTER, VISITS

ROOT = Path(__file__).resolve().parents[2]


def text(page):
    return " ".join("".join(html5lib.parse(page, namespaceHTMLElements=False).find("body").itertext()).split())


class CloseEnding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("articles", "briefs"):
            shutil.copytree(ROOT / name, self.root / name)

    def read(self, slug):
        return (self.root / "articles" / slug / "index.html").read_text(encoding="utf-8")

    def test_every_close_gets_a_next_line_one_form_halfway_and_next_reads_before_its_sources(self):
        newest = close_ending.closes(self.root)
        pages = {slug: self.read(slug) for days in newest.values() for slug in days}
        # the October pages have a short source note, so their form is already close to the text
        old = {slug: page for slug, page in pages.items() if "<h2>Sources</h2>" in page}
        self.assertEqual({slug for slug in pages if slug not in old and "-october-" not in slug}, set())
        self.assertGreater(len(old), 20)
        self.assertEqual(close_ending.end_closes(self.root), len(old))
        usual = 0
        for slug, before in old.items():
            with self.subTest(slug):
                # a new Close may use other headings: its form then stays after the text
                source = [h.upper() for h in re.findall(r"<h2>([^<]*)</h2>", before)]
                split = source[:3] == ["THE CLOSE", "WHAT CHANGED", "WHERE THE SIGNAL STOPS"] and source.index("SOURCES") > 3
                usual += split
                page = self.read(slug)
                tree = html5lib.parse(page, namespaceHTMLElements=False)
                article = tree.find(".//div[@class='article-wrap']/article")
                self.assertEqual([(n.tag, n.get("class")) for n in article][1:],
                                 [("div", "prose"), ("aside", "subscribe"), ("div", "prose"), ("section", "close-next"), ("div", "prose")] if split
                                 else [("div", "prose"), ("section", "close-next"), ("aside", "subscribe"), ("div", "prose")])
                self.assertEqual(["".join(h.itertext()).upper() for h in article[len(article) - 1].iter("h2")], ["SOURCES"])
                onward = [n for n in article[1] if n.get("class") == "close-link"]
                self.assertEqual(len(onward), source.count("WHAT CHANGED"))
                if split:
                    self.assertEqual(["".join(h.itertext()).upper() for h in article[1].iter("h2")], source[:3])
                    self.assertEqual(article[3][0].tag, "h2")
                    self.assertEqual("".join(article[1][list(article[1]).index(onward[0]) + 1].itertext()).upper(), "WHAT CHANGED")
                self.assertEqual(page.count('id="sub-email"'), 1)
                links = [a.get("href") for a in tree.find(".//section[@class='close-next']").iter("a")]
                self.assertEqual(len(links), 3)
                self.assertNotIn("/articles/%s/" % slug, links)
                for link in links:
                    self.assertTrue((self.root / link.strip("/") / "index.html").is_file(), link)
                kind = slug.split("-")[0]
                want = newest[kind][0] if slug != newest[kind][0] else newest["korea" if kind == "us" else "us"][0]
                self.assertEqual(links[0], "/articles/%s/" % want)
                self.assertEqual([a.get("href") for n in onward for a in n.iter("a")], links[:len(onward)])
                # nothing the publisher wrote is lost or changed
                added = page[page.index('<section class="close-next"'):page.index("</section>\n", page.index('<section class="close-next"')) + 11]
                line = re.findall(r'<aside class="close-link".*?</aside>\n\n', page, re.S)
                form = close_ending.SIGNUP.findall(before)[0]
                self.assertEqual(sorted(text(before).split()), sorted(text(page.replace(added, "").replace("".join(line), "")).split()))
                self.assertIn(form.strip(), page)
        self.assertGreater(usual, 20)
        again = {slug: self.read(slug) for slug in old}
        self.assertEqual(close_ending.end_closes(self.root), 0)
        self.assertEqual(again, {slug: self.read(slug) for slug in old})

    def test_days_are_ordered_by_date_not_by_name(self):
        for name in ("us-close-january-4-2027", "us-close-december-9-2027", "us-close-december-10-2027", "us-close-smarch-1-2028", "us-close-february-30-2028"):
            (self.root / "articles" / name).mkdir()
            (self.root / "articles" / name / "index.html").write_text("", encoding="utf-8")
        self.assertEqual(close_ending.closes(self.root)["us"][:3],
                         ["us-close-december-10-2027", "us-close-december-9-2027", "us-close-january-4-2027"])

    def test_missing_parts_leave_out_a_card_and_never_stop_the_build(self):
        (self.root / "briefs/manifest.json").write_text("[]", encoding="utf-8")
        shutil.rmtree(self.root / "articles" / close_ending.EXPLAINER["us"])
        slug = close_ending.closes(self.root)["us"][0]
        path = self.root / "articles" / slug / "index.html"
        odd = self.root / "articles" / close_ending.closes(self.root)["us"][1] / "index.html"
        odd.write_text(odd.read_text(encoding="utf-8").replace("<h2>Sources</h2>", "<h2>Links</h2>"), encoding="utf-8")
        kept = odd.read_text(encoding="utf-8")
        close_ending.end_closes(self.root)
        self.assertEqual(path.read_text(encoding="utf-8").count('<a class="key"'), 1)
        self.assertEqual(odd.read_text(encoding="utf-8"), kept)

    def test_a_page_with_another_layout_is_left_alone(self):
        form = '<aside class="subscribe" aria-label="Email subscription"><form></form></aside>'
        page = '<div class="prose"><p>Text</p>%s</div>' + form
        self.assertIsNotNone(close_ending.ended(page % "<h2>Sources</h2>", ["card"]))
        for inner in ("<section><h2>Sources</h2></section>", "<div><h2>Sources</h2></div>", "", "<h2>Sources</h2><h2>Sources</h2>",
                      '<aside class="subscribe" aria-label="Email subscription"><h2>Sources</h2></aside>'):
            self.assertIsNone(close_ending.ended(page % inner, ["card"]), inner)
        self.assertIsNone(close_ending.ended("<h2>Sources</h2>" + form, ["card"]))

    def test_a_close_without_the_usual_headings_keeps_the_form_after_the_text(self):
        form = '<aside class="subscribe" aria-label="Email subscription"><form></form></aside>'
        page = '<div class="prose">%s<h2>Sources</h2></div>' + form
        for inner, want in (("<h2>THE CLOSE</h2><p>1</p>", "CFR"), ("<h2>WHERE THE SIGNAL STOPS</h2><p>1</p>", "CFR"),
                            ("<h2>Where the signal stops</h2><p>1</p><h2>NEXT</h2><p>2</p>", "FCR"),
                            ("<h2>WHERE THE SIGNAL STOPS</h2><ul><li><h2>NEXT</h2></li></ul>", "CFR"),
                            ("<h2>WHERE THE SIGNAL STOPS</h2><header><h2>NEXT</h2></header>", "CFR"),
                            ("<h2>WHERE THE SIGNAL STOPS</h2><!-- <h2>NEXT</h2> --><p>2</p>", "CFR"),
                            ("<h2>WHERE THE SIGNAL STOPS</h2><h2>WHERE THE SIGNAL STOPS</h2><h2>NEXT</h2>", "CFR")):
            made = close_ending.ended(page % inner, ["<i>card</i>"], "LINE")
            order = [(made.index("<h2>Sources"), "R"), (made.index("close-next"), "C"), (made.index("<form>"), "F")]
            self.assertEqual("".join(k for _, k in sorted(order)), want, inner)
            self.assertEqual((made.count("<form>"), "LINE" in made), (1, False))
            self.assertIsNone(close_ending.ended(made, ["<i>card</i>"], "LINE"))
        alone = close_ending.ended(page % "<p>1</p>", [])  # no card could be made
        self.assertEqual((alone.count("<form>"), close_ending.ended(alone, [])), (1, None))
        self.assertEqual(close_ending.next_line(""), "")
        self.assertEqual(close_ending.next_line('<a class="key" href="/x/">no title</a>'), "")

    def test_the_numbers_still_become_a_table_with_the_next_line_under_them(self):
        import page_guides
        close_ending.end_closes(self.root)
        done = 0
        for path in self.root.glob("articles/*-close-december-*/index.html"):
            page = page_guides.close_table(path.read_text(encoding="utf-8"))
            if page and "close-link" in page:
                self.assertLess(page.index("close-table"), page.index("close-link"))
                self.assertLess(page.index("</details>"), page.index("close-link"))
                done += 1
        self.assertGreater(done, 5)

    def test_text_that_cannot_be_saved_keeps_the_page(self):
        path = self.root / "briefs/manifest.json"
        path.write_text(re.sub(r'"title": "', r'"title": "\\ud800', path.read_text(encoding="utf-8"), count=1), encoding="utf-8")
        slug = close_ending.closes(self.root)["us"][0]
        before = self.read(slug)
        self.assertEqual(close_ending.end_closes(self.root), 0)
        self.assertEqual(self.read(slug), before)

    def test_visits_runs_before_the_counter_on_every_counted_page(self):
        before = [p for p in self.root.glob("articles/**/index.html") if COUNTER in p.read_text(encoding="utf-8")]
        self.assertEqual(close_ending.count_visits(self.root) >= len(before), True)
        for path in before:
            page = path.read_text(encoding="utf-8")
            self.assertEqual((page.count(VISITS + "\n" + COUNTER), page.count(COUNTER)), (1, 1), path)
        self.assertEqual(close_ending.count_visits(self.root), 0)

    def test_every_counted_page_links_to_the_privacy_notice(self):
        (self.root / "privacy").mkdir(exist_ok=True)
        shutil.copy(ROOT / "privacy/index.html", self.root / "privacy/index.html")
        close_ending.count_visits(self.root)
        counted = [p for p in self.root.rglob("index.html") if "</footer>" in p.read_text(encoding="utf-8")]
        self.assertGreater(len(counted), 5)
        for path in counted:
            page = path.read_text(encoding="utf-8")
            footer = page[page.rindex("<footer"):page.rindex("</footer>")]
            self.assertEqual(footer.count(close_ending.PRIVACY), 1, path)
        for footer in (close_ending.FOOTER_END, "<p>Another footer</p>"):
            made = close_ending.with_counter("<head>%s</head><footer>%s</footer>" % (COUNTER, footer))
            self.assertEqual((made.count(close_ending.PRIVACY), close_ending.with_counter(made)), (1, made))
        self.assertEqual(close_ending.with_counter("<p>no footer</p>"), "<p>no footer</p>")

    @unittest.skipUnless(shutil.which("node"), "Node.js is required")
    def test_google_analytics_loads_only_where_the_notice_says(self):
        run = r"""
        const fs = require("fs"), vm = require("vm"), code = fs.readFileSync(process.argv[1], "utf8");
        function visit(address, stored, gpc, referrer) {
          const added = [], on = {}, store = Object.assign({}, stored);
          const window = { addEventListener: (name, f) => { on[name] = f; } }, url = new URL(address);
          const document = { referrer: referrer || "", createElement: () => ({ setAttribute() {} }), body: { appendChild() {} },
            head: { appendChild: (e) => added.push(e.src) }, addEventListener: (name, f) => { on[name] = f; } };
          const localStorage = { getItem: (k) => k in store ? store[k] : null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } };
          vm.runInNewContext(code, { window, document, localStorage, URL, location: url, history: { replaceState() {} }, navigator: { globalPrivacyControl: gpc } });
          if (on.submit) on.submit({ target: { matches: () => true } });
          function click(name) { if (on.click) on.click({target: {closest: () => ({getAttribute: () => name})}}); }
          click("book_buy_click");
          click("newsletter_signup_click");
          click("secret@example.org");
          if (on.storage) on.storage({ key: "ryzm-count", newValue: "off" });
          store["ryzm-count"] = "off";
          click("book_buy_click");
          return { added, calls: (window.dataLayer || []).map((a) => Array.from(a)), va: window.vaq.map((a) => Array.from(a)[0]),
            stopped: Object.keys(window).filter((k) => k.startsWith("ga-disable-G-") && window[k]).length };
        }
        console.log(JSON.stringify([
          visit("https://ryzm.app/search/?q=my+secret&topic=fx&email=secret@example.org&utm_source=x#secret", {}, false, "https://ryzm.app/search/?q=older+secret&email=secret@example.org"),
          visit("https://ryzm.app/?count=off", {}, false), visit("https://ryzm.app/", { "ryzm-count": "off" }, false),
          visit("https://ryzm.app/", {}, true), visit("http://127.0.0.1:8123/", {}, false), visit("https://ryzm.app/?count=on", { "ryzm-count": "off" }, false)]));
        """
        out = subprocess.run(["node", "-e", run, str(ROOT / "assets/js/visits.js")], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        normal, asked, stored, signal, local, again = json.loads(out.stdout)
        self.assertEqual((len(normal["added"]), normal["stopped"]), (1, 1))
        self.assertTrue(normal["added"][0].startswith("https://www.googletagmanager.com/gtag/js?id=G-"))
        self.assertNotIn("secret", json.dumps(normal["calls"]))
        self.assertIn("utm_source=x", json.dumps(normal["calls"]))
        consent = [c[2] for c in normal["calls"] if c[0] == "consent"]
        self.assertEqual({c[k] for c in consent for k in c if k.startswith("ad_")}, {"denied"})
        europe = [c for c in consent if "region" in c]
        self.assertEqual((len(europe), europe[0]["analytics_storage"], len(set(europe[0]["region"]))), (1, "denied", 32))
        order = [c[0] for c in normal["calls"]]
        self.assertLess(order.index("consent"), order.index("config"))
        self.assertEqual(normal["calls"][-3:], [["event", "email_form_sent"], ["event", "book_buy_click"], ["event", "newsletter_signup_click"]])
        for quiet in (asked, stored, signal, local):
            self.assertEqual((quiet["added"], quiet["calls"]), ([], []))
            self.assertIn("beforeSend", quiet["va"])
        self.assertEqual(len(again["added"]), 1)

    def test_the_script_never_reads_the_address(self):
        code = (ROOT / "assets/js/visits.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\.value|FormData|elements", code))


if __name__ == "__main__":
    unittest.main()
