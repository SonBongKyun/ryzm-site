"""Thumbnails: every item has a rule, news uses committed photos, originals use their own card."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "pipeline"))
import thumbs  # noqa: E402


class ThumbsTest(unittest.TestCase):
    def test_every_item_has_a_photo_rule(self):
        # Extra rules for trimmed items are harmless; a missing rule shows the fallback photo.
        css = (ROOT / "assets" / "css" / "thumbs.css").read_text(encoding="utf-8")
        items, links = thumbs.collect()
        missing = ['[data-src="%s"]' % s for s in items if '[data-src="%s"]{' % s not in css]
        missing += [p for p in links if '[href="%s"],' % p not in css]
        self.assertEqual(missing, [], "run python3 scripts/pipeline/thumbs.py")

    def test_every_photo_is_committed_in_both_sizes(self):
        data = json.loads((ROOT / "data" / "photos.json").read_text(encoding="utf-8"))
        self.assertIn("news", data["topics"])
        for topic, items in data["topics"].items():
            self.assertTrue(items, topic)
            for it in items:
                self.assertIn(it["license"], ("cc0", "pdm"), it["file"])
                for d in ("", "s/"):
                    self.assertTrue((ROOT / "assets" / "img" / "photos" / (d + it["file"] + ".b64")).exists(), d + it["file"])

    def test_css_only_points_at_known_photos(self):
        data = json.loads((ROOT / "data" / "photos.json").read_text(encoding="utf-8"))
        known = {it["file"] for items in data["topics"].values() for it in items}
        used = set(re.findall(r'/assets/img/photos/(?:s/)?([\w-]+\.webp)', (ROOT / "assets" / "css" / "thumbs.css").read_text(encoding="utf-8")))
        self.assertTrue(used)
        self.assertLessEqual(used, known)

    def test_originals_have_unique_cards_and_no_stock_photo(self):
        css = (ROOT / "assets" / "css" / "thumbs.css").read_text(encoding="utf-8")
        for line in css.splitlines():
            if not line.startswith(("/*", "[data-src=")):
                self.assertNotIn("/assets/img/photos/", line, line[:120])
        cards = thumbs.cards(thumbs.collect()[1])
        self.assertGreater(len(cards), 100)
        words = [c["word"] for c in cards.values() if "word" in c]
        self.assertEqual(len(words), len(set(words)))
        for path, card in cards.items():
            with self.subTest(path=path):
                if "image" in card:
                    asset = ROOT / card["image"].lstrip("/")
                    self.assertTrue(asset.exists() or Path(str(asset) + ".b64").exists(), card["image"])
                else:
                    self.assertTrue(card["word"].strip())
                    self.assertIn(card["art"], thumbs.ARTS)
                    self.assertTrue((ROOT / "assets/img/cards" / (card["art"] + ".svg")).exists())

    def test_a_new_page_gets_a_card_without_an_entry(self):
        card = thumbs.card_for("/articles/korea-close-january-5-2027/", "Korea Close | January 5, 2027", "Korea")
        self.assertEqual((card["word"], card["art"]), ("Seoul\nJan 5", "session"))
        card = thumbs.card_for("/articles/new/", "How Does the Treasury Term Premium Reach Emerging Markets in 2027?", "Framework")
        self.assertEqual((card["word"], card["art"]), ("Term Premium", "curve"))
        again = thumbs.card_for("/articles/new-2/", "How Does the Treasury Term Premium Reach Emerging Markets in 2027?", "Framework",
                                used={"Term Premium"})
        self.assertNotEqual(again["word"], "Term Premium")
        self.assertTrue(thumbs.card_for("/articles/x/", "", "")["art"])

    def test_card_text_cannot_break_out_of_the_css_string(self):
        for text in ('"}body{display:none}', "a\\", "line\nbreak", "</style>"):
            out = thumbs.css_text(text)
            self.assertFalse(set('"{}<>\n') & set(out[1:-1]), out)

    def test_an_illustration_replaces_the_card_and_becomes_the_hero(self):
        rule = thumbs.card_rule("a", {"image": "/assets/img/cards/x.webp"})
        self.assertEqual(rule, 'a{--tk:"";--thumb:url("/assets/img/cards/x.webp")}')

    def test_pages_with_palette_also_load_thumbs(self):
        for p in ROOT.glob("**/index.html"):
            if "node_modules" in p.parts:
                continue
            s = p.read_text(encoding="utf-8")
            if "/assets/css/palette.css" in s:
                self.assertEqual(s.count('<link rel="stylesheet" href="/assets/css/thumbs.css">'), 1, str(p.relative_to(ROOT)))

    def test_topic_rules(self):
        self.assertEqual(thumbs.topic_for("Nvidia delays filing its quarterly report"), "chip")
        self.assertEqual(thumbs.topic_for("US F-16 crashes near Strait of Hormuz"), "jet")
        self.assertEqual(thumbs.topic_for("Something unrelated", "Korea"), "seoul")
        self.assertEqual(thumbs.topic_for("Something unrelated"), "news")


if __name__ == "__main__":
    unittest.main()
