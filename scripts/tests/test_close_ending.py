"""The end of a Close and the visit counter, on the committed pages and on broken ones."""
from pathlib import Path
import re
import shutil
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

    def test_every_close_gets_the_next_read_and_one_form_before_its_sources(self):
        newest = close_ending.closes(self.root)
        pages = {slug: self.read(slug) for days in newest.values() for slug in days}
        # the October pages have a short source note, so their form is already close to the text
        old = {slug: page for slug, page in pages.items() if "<h2>Sources</h2>" in page}
        self.assertEqual({slug for slug in pages if slug not in old and "-october-" not in slug}, set())
        self.assertGreater(len(old), 20)
        self.assertEqual(close_ending.end_closes(self.root), len(old))
        for slug, before in old.items():
            with self.subTest(slug):
                page = self.read(slug)
                tree = html5lib.parse(page, namespaceHTMLElements=False)
                article = tree.find(".//div[@class='article-wrap']/article")
                self.assertEqual([(n.tag, n.get("class")) for n in article][1:],
                                 [("div", "prose"), ("section", "close-next"), ("aside", "subscribe"), ("div", "prose")])
                self.assertEqual(article[4][0].tag, "h2")
                self.assertEqual(page.count('id="sub-email"'), 1)
                links = [a.get("href") for a in article[2].iter("a")]
                self.assertEqual(len(links), 3)
                self.assertNotIn("/articles/%s/" % slug, links)
                for link in links:
                    self.assertTrue((self.root / link.strip("/") / "index.html").is_file(), link)
                kind = slug.split("-")[0]
                want = newest[kind][0] if slug != newest[kind][0] else newest["korea" if kind == "us" else "us"][0]
                self.assertEqual(links[0], "/articles/%s/" % want)
                # nothing the publisher wrote is lost or changed
                added = page[page.index('<section class="close-next"'):page.index("</section>\n", page.index('<section class="close-next"')) + 11]
                form = close_ending.SIGNUP.findall(before)[0]
                self.assertEqual(sorted(text(before).split()), sorted(text(page.replace(added, "")).split()))
                self.assertIn(form.strip(), page)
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

    def test_the_script_never_reads_the_address(self):
        code = (ROOT / "assets/js/visits.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\.value|FormData|elements", code))


if __name__ == "__main__":
    unittest.main()
