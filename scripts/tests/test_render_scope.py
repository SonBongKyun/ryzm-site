"""scripts/pipeline/render.py (dashboard render) must only write dashboard outputs.

It used to call the full briefs build, which also rewrote feed.xml, rss.xml,
sitemap.xml, search-index.json, llms-full.txt, /briefs/index.html and (via
patch_chrome) article pages. The feeds came out reordered with lastBuildDate
moved backward. These tests pin the fix.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import build_briefs

ROOT = Path(__file__).resolve().parents[2]

# The seven files the ryzm-4 run 20261202T2235 found modified outside its allowlist,
# plus the other generated files render has no business touching.
MUST_NOT_CHANGE = [
    "articles/korea-close-december-2-2026/index.html",
    "briefs/index.html",
    "feed.xml",
    "rss.xml",
    "llms-full.txt",
    "search-index.json",
    "sitemap.xml",
    "llms.txt",
    "briefs/manifest.json",
    "articles/manifest.json",
]
ALLOWED = {
    "index.html",
    "data/dashboard_state.json",
    "data/compass_history.json",
    "data/regime_ledger.json",
    "data/pipeline/drafts/briefing-latest.md",
    "regime/index.html",
    "regime-dial/index.html",
    "priced-in-map/index.html",
}
BRIEF_PAGE = re.compile(r"^briefs/[^/]+/index\.html$")


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tree(root):
    out = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
        for name in files:
            full = os.path.join(dirpath, name)
            out[os.path.relpath(full, root).replace(os.sep, "/")] = _digest(full)
    return out


class RenderScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="render-scope-")
        cls.repo = os.path.join(cls.tmp, "repo")
        shutil.copytree(ROOT, cls.repo, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules"))
        cls.before = _tree(cls.repo)
        proc = subprocess.run([sys.executable, "scripts/pipeline/render.py"], cwd=cls.repo,
                              capture_output=True, text=True, timeout=120)
        cls.proc = proc
        cls.after = _tree(cls.repo)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_render_ran(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stdout + self.proc.stderr)
        self.assertIn("RENDERED", self.proc.stdout)

    def test_feed_sitemap_search_llms_articles_briefs_index_are_byte_identical(self):
        for rel in MUST_NOT_CHANGE:
            if rel in self.before:
                self.assertIn(rel, self.after, rel)
                self.assertEqual(self.before[rel], self.after[rel], "render.py changed %s" % rel)

    def test_render_only_writes_dashboard_outputs(self):
        changed = {p for p in set(self.before) | set(self.after) if self.before.get(p) != self.after.get(p)}
        stray = sorted(p for p in changed if p not in ALLOWED and not BRIEF_PAGE.match(p))
        self.assertEqual(stray, [], "render.py wrote outside its dashboard outputs: %s" % stray)

    def test_render_does_not_touch_other_articles_or_notes(self):
        for rel, digest in self.before.items():
            if rel.startswith(("articles/", "notes/", "closes/", "frameworks/", "archive/")):
                self.assertEqual(digest, self.after.get(rel), rel)


class BriefsEmbedsOnlyTests(unittest.TestCase):
    def test_embeds_only_skips_feeds_and_shared_files(self):
        calls = []
        names = ("patch_chrome", "update_home_latest", "sync_sitemap", "sync_rss", "sync_llms", "sync_search")
        saved = {n: getattr(build_briefs, n) for n in names}
        try:
            for n in names:
                setattr(build_briefs, n, lambda *a, _n=n, **k: calls.append(_n))
            n = build_briefs.build_all({}, embeds_only=True)
        finally:
            for k, v in saved.items():
                setattr(build_briefs, k, v)
        self.assertGreaterEqual(n, 1)
        self.assertEqual(calls, [])


class FeedIdempotenceTests(unittest.TestCase):
    """The full briefs build may still run by hand; it must be stable and never move lastBuildDate back."""

    RSS = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0">\n<channel>\n<title>RYZM</title>\n'
        "<link>https://ryzm.app/</link>\n<description>d</description>\n<language>en-us</language>\n"
        "<lastBuildDate>Wed, 02 Dec 2026 17:00:00 +0900</lastBuildDate>\n"
        "<item>\n<title>Newest</title>\n<link>https://ryzm.app/articles/newest/</link>\n"
        '<guid isPermaLink="true">https://ryzm.app/articles/newest/</guid>\n'
        "<pubDate>Wed, 02 Dec 2026 17:00:00 +0900</pubDate>\n<description><![CDATA[n]]></description>\n</item>\n"
        "<item>\n<title>Brief</title>\n<link>https://ryzm.app/briefs/b1/</link>\n"
        '<guid isPermaLink="true">https://ryzm.app/briefs/b1/</guid>\n'
        "<pubDate>Tue, 01 Dec 2026 09:00:00 +0900</pubDate>\n<description><![CDATA[b]]></description>\n</item>\n"
        "<item>\n<title>Older</title>\n<link>https://ryzm.app/articles/older/</link>\n"
        '<guid isPermaLink="true">https://ryzm.app/articles/older/</guid>\n'
        "<pubDate>Mon, 30 Nov 2026 17:00:00 +0900</pubDate>\n<description><![CDATA[o]]></description>\n</item>\n"
        "</channel>\n</rss>\n"
    )
    BRIEFS = [{"title": "Brief", "path": "/briefs/b1/", "description": "b", "date": "2026-12-01",
               "modified": "2026-12-01", "tags": [], "category": "Korea Bridge"}]

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="feed-idem-")
        self.old_root = build_briefs.ROOT
        build_briefs.ROOT = self.tmp
        for name in ("rss.xml", "feed.xml"):
            Path(self.tmp, name).write_text(self.RSS, encoding="utf-8")
        self.sitemap = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset>\n'
                        "  <url>\n    <loc>https://ryzm.app/</loc>\n    <lastmod>2026-12-02</lastmod>\n  </url>\n"
                        "  <url>\n    <loc>https://ryzm.app/briefs/</loc>\n    <lastmod>2026-12-01</lastmod>\n"
                        "    <changefreq>daily</changefreq>\n  </url>\n"
                        "  <url>\n    <loc>https://ryzm.app/briefs/b1/</loc>\n    <lastmod>2026-12-01</lastmod>\n  </url>\n"
                        "  <url>\n    <loc>https://ryzm.app/articles/newest/</loc>\n    <lastmod>2026-12-02</lastmod>\n  </url>\n"
                        "</urlset>\n")
        Path(self.tmp, "sitemap.xml").write_text(self.sitemap, encoding="utf-8")

    def tearDown(self):
        build_briefs.ROOT = self.old_root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sync_rss_is_idempotent_ordered_and_never_moves_lastbuilddate_back(self):
        build_briefs.sync_rss(self.BRIEFS)
        for name in ("rss.xml", "feed.xml"):
            self.assertEqual(Path(self.tmp, name).read_text(encoding="utf-8"), self.RSS, name)
        build_briefs.sync_rss(self.BRIEFS)
        self.assertEqual(Path(self.tmp, "feed.xml").read_text(encoding="utf-8"), self.RSS)

    def test_sync_rss_advances_lastbuilddate_when_a_brief_is_newer(self):
        newer = dict(self.BRIEFS[0], title="Fresh", path="/briefs/b2/", date="2026-12-03")
        build_briefs.sync_rss([newer] + self.BRIEFS)
        text = Path(self.tmp, "rss.xml").read_text(encoding="utf-8")
        self.assertIn("<lastBuildDate>Thu, 03 Dec 2026 09:00:00 +0900</lastBuildDate>", text)
        self.assertLess(text.index("/briefs/b2/"), text.index("/articles/newest/"))

    def test_sync_sitemap_is_a_no_op_when_current(self):
        build_briefs.sync_sitemap(self.BRIEFS)
        self.assertEqual(Path(self.tmp, "sitemap.xml").read_text(encoding="utf-8"), self.sitemap)


if __name__ == "__main__":
    unittest.main()
