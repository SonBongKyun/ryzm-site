"""ryzm.app is the only original: rebuilt pages must not name WordPress as the source."""
import json
import unittest

import build_articles as ba


class SingleOriginalTests(unittest.TestCase):
    def article(self, **extra):
        a = {"slug": "x", "path": "/articles/x/", "title": "X", "date": "2026-11-20T00:00:00+00:00",
             "modified": "2026-11-20T00:00:00+00:00", "type": "Framework", "desc": "d", "tags": [],
             "html": "<p>Text.</p>", "wp_url": "https://ryzm9.wordpress.com/2026/11/20/x/"}
        a.update(extra)
        return a

    def test_page_from_wordpress_has_no_second_original(self):
        pages = {"/articles/x/": ba.render_article(self.article()),
                 "/notes/x/": ba.render_brief(self.article(path="/notes/x/", type="Daily Brief"))}
        for path, page in pages.items():
            self.assertNotIn("isBasedOn", page)
            self.assertNotIn("Originally published on", page)
            self.assertNotIn("ryzm9.wordpress.com", page)
            self.assertIn('<link rel="canonical" href="https://ryzm.app%s">' % path, page)
            self.assertIn('<div class="origin">', page)

    def test_old_wordpress_links_still_resolve_to_this_site(self):
        urls = ba.url_map_from_existing()
        with open(ba.WP_SOURCES, encoding="utf-8") as f:
            moved = json.load(f)
        self.assertEqual({p.split("/")[1] for p in moved.values()}, {"articles", "notes"})
        for wp_path, path in moved.items():
            self.assertEqual(urls[ba.norm_url("https://ryzm9.wordpress.com/" + wp_path)], path)


if __name__ == "__main__":
    unittest.main()
