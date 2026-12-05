"""Photo thumbnails: generated CSS is fresh, every photo is committed, all pages load it."""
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
