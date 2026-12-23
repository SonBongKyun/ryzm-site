import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import story_cards as sc  # noqa: E402

ARTICLE = '<html><head><title>x</title></head><body><h2>Menu</h2><div class="prose"><p>Lead.</p>\n<h2>THE CLOSE</h2><h2>NEXT</h2></div></body></html>'
HOME = '<html><head></head><body><div class="n-ours"></div>%s</aside></body></html>' % sc.HOME_ANCHOR


class StoryCards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "index.html").write_text(HOME, encoding="utf-8")

    def add(self, name, day, cards=4, pictures=None, **change):
        page = self.root / "articles" / name
        page.mkdir(parents=True)
        (page / "index.html").write_text(ARTICLE, encoding="utf-8")
        art = self.root / "assets/img/story" / name
        art.mkdir(parents=True)
        for i in range(cards if pictures is None else pictures):
            (art / ("%d.webp" % (i + 1))).write_bytes(b"x")
        item = {"slug": name, "label": "US close, Dec 22", "date": day, "href": "/articles/%s/" % name,
                "cards": [{"alt": 'Card %d "S&P 500"' % (i + 1)} for i in range(cards)]}
        item.update(change)
        data = self.root / "data/story_cards"
        data.mkdir(parents=True, exist_ok=True)
        (data / (name + ".json")).write_text(json.dumps(item), encoding="utf-8")

    def page(self, slug=""):
        return (self.root / ("articles/%s" % slug if slug else "") / "index.html").read_text(encoding="utf-8")

    def run_step(self, today):
        with redirect_stderr(io.StringIO()) as err:
            return sc.apply(self.root, date.fromisoformat(today)), err.getvalue()

    def test_newest_recent_set_is_on_the_home_and_every_set_on_its_page(self):
        self.add("us-close-december-21-2026", "2026-12-21")
        self.add("us-close-december-22-2026", "2026-12-22", cards=3)
        self.assertEqual(self.run_step("2026-12-23")[0], (2, "us-close-december-22-2026"))
        home = self.page()
        self.assertEqual(home.count('<a href="/articles/us-close-december-22-2026/"><img'), 3)
        self.assertNotIn("december-21", home)
        self.assertLess(home.index('class="story'), home.index(sc.HOME_ANCHOR))
        self.assertIn("Card 1 &quot;S&amp;P 500&quot;", home)
        article = self.page("us-close-december-21-2026")
        self.assertTrue(article.index("<p>Lead.") < article.index('class="story') < article.index("<h2>THE CLOSE"))
        self.assertEqual(article.count(sc.SHEET), 1)

    def test_running_twice_changes_nothing(self):
        self.add("us-close-december-22-2026", "2026-12-22")
        self.run_step("2026-12-23")
        before = self.page(), self.page("us-close-december-22-2026")
        self.assertEqual(self.run_step("2026-12-23")[0], (0, None))
        self.assertEqual((self.page(), self.page("us-close-december-22-2026")), before)

    def test_home_drops_an_old_or_future_set(self):
        self.add("us-close-december-24-2026", "2026-12-24")
        for today, shown in (("2026-12-23", None), ("2026-12-29", None), ("2026-12-28", "us-close-december-24-2026")):
            self.assertEqual(self.run_step(today)[0][1], shown, today)

    def test_a_broken_set_is_skipped_and_the_next_one_is_used(self):
        self.add("good", "2026-12-20")
        self.add("no-picture", "2026-12-22", pictures=3)
        self.add("no-text", "2026-12-22", cards=3, label=" ")
        self.add("bad-link", "2026-12-22", href="https://example.com/")
        self.add("bad-date", "2026-12-22", date="Dec 22")
        self.add("bad-cards", "2026-12-22", cards=3, pictures=3, **{"slug": "../x"})
        self.add("no-page", "2026-12-22", href="/articles/gone/")
        (self.root / "data/story_cards/broken.json").write_text("{", encoding="utf-8")
        result, err = self.run_step("2026-12-23")
        self.assertEqual(result, (1, "good"))
        self.assertEqual(err.count("warning: story cards skipped"), 7)

    def test_no_sets_or_changed_markup_leaves_the_pages_alone(self):
        self.assertEqual(self.run_step("2026-12-23")[0], (0, None))
        self.add("us-close-december-22-2026", "2026-12-22")
        (self.root / "index.html").write_text("<html><head></head></html>", encoding="utf-8")
        self.assertEqual(self.run_step("2026-12-23")[0], (1, None))
        self.assertEqual(self.page(), "<html><head></head></html>")

    def test_the_deploy_step_cannot_stop_a_deploy(self):
        steps = (ROOT / "scripts/decode_assets.sh").read_text(encoding="utf-8")
        self.assertTrue(re.search(r"python3 scripts/story_cards\.py \|\| echo", steps))
        self.assertLess(steps.index("scripts/build_home.py"), steps.index("scripts/story_cards.py"))


if __name__ == "__main__":
    unittest.main()
