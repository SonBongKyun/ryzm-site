"""AI search (GEO) properties: what answer engines need to find, read and attribute RYZM."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = "https://ryzm.app"


def _home_org():
    home = (ROOT / "index.html").read_text(encoding="utf-8")
    for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', home, re.S):
        data = json.loads(block)
        for item in data.get("@graph", [data]):
            if item.get("@type") == "Organization":
                return item
    return None


class GeoProperties(unittest.TestCase):
    def test_llms_full_covers_every_reference_page(self):
        full = (ROOT / "llms-full.txt").read_text(encoding="utf-8")
        for url in ("/about/", "/regime-dial/", "/priced-in-map/"):
            self.assertIn("URL: %s%s" % (SITE, url), full)
        briefs = json.loads((ROOT / "briefs" / "manifest.json").read_text(encoding="utf-8")).get("items") or []
        for b in briefs:
            self.assertIn("URL: %s%s" % (SITE, b["path"]), full, "brief missing from llms-full.txt")
        arts = json.loads((ROOT / "articles" / "manifest.json").read_text(encoding="utf-8")).get("items") or []
        for a in arts:
            if "Frameworks" in (a.get("categories") or []):
                self.assertIn("URL: %s%s" % (SITE, a["path"]), full, "framework missing from llms-full.txt")

    def test_llms_full_is_clean_text(self):
        full = (ROOT / "llms-full.txt").read_text(encoding="utf-8")
        self.assertNotIn("—", full)
        self.assertNotRegex(full, r"<(script|style|svg|div|span)\b")
        self.assertNotIn("{{", full, "unrendered brief shortcode")
        self.assertLess(len(full.encode("utf-8")), 2_000_000)
        for doc in full.split("\n---\n")[1:]:
            self.assertRegex(doc, r"URL: https://ryzm\.app/\S+", "every document names its URL")

    def test_llms_index_points_to_full_text(self):
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("%s/llms-full.txt" % SITE, llms)

    def test_indexnow_key_file_is_valid(self):
        keys = [p for p in ROOT.glob("*.txt") if re.fullmatch(r"[0-9a-f]{32}\.txt", p.name)]
        self.assertEqual(len(keys), 1, "exactly one IndexNow key file in the site root")
        self.assertEqual(keys[0].read_text(encoding="utf-8").strip(), keys[0].stem)

    def test_home_organization_identifies_the_publisher(self):
        org = _home_org()
        self.assertIsNotNone(org)
        self.assertTrue(org.get("logo"), "Organization needs a logo")
        same = org.get("sameAs") or []
        self.assertTrue(any("bsky.app" in u for u in same), "Organization sameAs should list the Bluesky profile")

    def test_ai_crawlers_are_not_blocked(self):
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        self.assertNotRegex(robots, r"(?im)^disallow:\s*/\s*$", "robots.txt must not block the whole site")
        self.assertIn("Sitemap: %s/sitemap.xml" % SITE, robots)


if __name__ == "__main__":
    unittest.main()
