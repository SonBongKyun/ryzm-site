"""SEO, GEO, canonical, Open Graph, JSON-LD, and subscribe form checks across the static site."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", ".vercel", "scripts", "sources", "node_modules", "assets"}
CANONICAL_RE = re.compile(r'<link\s+rel="canonical"\s+href="([^"]+)"')
OG_RE = {
    prop: re.compile(r'<meta\s+property="og:%s"\s+content="([^"]+)"' % prop)
    for prop in ("title", "description", "url", "image")
}
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
DESC_RE = re.compile(r'<meta\s+name="description"\s+content="([^"]*)"')
JSONLD_RE = re.compile(r'<script\s+type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def iter_html_pages():
    for p in sorted(ROOT.rglob("*.html")):
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        # Search Console ownership files are plain text, not pages.
        if p.parent == ROOT and re.fullmatch(r"google[0-9a-f]+\.html", p.name):
            continue
        yield p


class SeoMetaChecks(unittest.TestCase):
    def test_vercel_redirects_and_preview_noindex(self):
        cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        redirects = cfg.get("redirects") or []
        hosts = {
            h.get("value")
            for r in redirects
            if r.get("destination") == "https://ryzm.app/:path*" and r.get("permanent") is True
            for h in (r.get("has") or [])
            if h.get("type") == "host"
        }
        self.assertIn("ryzm-site.vercel.app", hosts)

        headers = cfg.get("headers") or []
        noindex_ok = False
        for rule in headers:
            has_vercel = any(
                h.get("type") == "host" and "vercel\\.app" in (h.get("value") or "")
                for h in (rule.get("has") or [])
            )
            has_tag = any(
                hdr.get("key") == "X-Robots-Tag" and "noindex" in (hdr.get("value") or "").lower()
                for hdr in (rule.get("headers") or [])
            )
            if has_vercel and has_tag:
                noindex_ok = True
        self.assertTrue(noindex_ok, "vercel.json must send X-Robots-Tag: noindex for *.vercel.app hosts")

    def test_robots_and_llms_txt(self):
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Sitemap: https://ryzm.app/sitemap.xml", robots)

        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertNotIn("ryzm9.wordpress.com", llms)
        self.assertIn("https://ryzm.app/regime/", llms)
        self.assertIn("https://ryzm.app/subscribe/", llms)

    def test_home_software_application_jsonld_and_subscribe(self):
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        blocks = [json.loads(m.group(1)) for m in JSONLD_RE.finditer(home)]
        graph = []
        for b in blocks:
            if "@graph" in b:
                graph.extend(b["@graph"])
            else:
                graph.append(b)
        apps = {node.get("name") for node in graph if node.get("@type") == "SoftwareApplication"}
        self.assertIn("RYZM Regime Dial", apps)
        self.assertIn("RYZM Priced-In Bubble Map", apps)
        self.assertIn('action="https://ryzm6121.substack.com/subscribe"', home)

    def test_every_html_page_has_favicon_and_apple_touch_icon(self):
        mark_icon = 'href="/assets/img/ryzm-mark-32.png"'
        mark_apple = 'rel="apple-touch-icon" href="/assets/img/ryzm-mark.png"'
        legacy_icon = 'href="/favicon-32.png"'
        legacy_apple = 'rel="apple-touch-icon" href="/apple-touch-icon.png"'
        for p in iter_html_pages():
            html = p.read_text(encoding="utf-8")
            has_icon = mark_icon in html or legacy_icon in html
            has_apple = mark_apple in html or legacy_apple in html
            self.assertTrue(has_icon, f"{p.relative_to(ROOT)} missing favicon link")
            self.assertTrue(has_apple, f"{p.relative_to(ROOT)} missing apple-touch-icon")

    def test_vercel_build_copies_r_mark_over_legacy_favicon_paths(self):
        import json
        cmd = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))["buildCommand"]
        self.assertEqual(cmd, "sh scripts/decode_assets.sh")
        script = (ROOT / "scripts/decode_assets.sh").read_text(encoding="utf-8")
        self.assertIn("find assets -name '*.b64'", script)
        self.assertIn("cp assets/img/ryzm-mark-32.png favicon-32.png", script)
        self.assertIn("cp assets/img/ryzm-mark.png apple-touch-icon.png", script)

    def test_generator_favicon_links_use_the_mark(self):
        from build_articles import FAVICON_LINKS, ensure_favicon_links
        self.assertIn('href="/assets/img/ryzm-mark-32.png"', FAVICON_LINKS)
        self.assertIn('rel="apple-touch-icon" href="/assets/img/ryzm-mark.png"', FAVICON_LINKS)
        old = (
            '<link rel="icon" type="image/svg+xml" href="/favicon.svg">\n'
            '<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png">\n'
            '<link rel="apple-touch-icon" href="/apple-touch-icon.png">\n'
            '<link rel="alternate" type="text/markdown" title="llms.txt" href="/llms.txt">'
        )
        out = ensure_favicon_links(old)
        self.assertIn('href="/assets/img/ryzm-mark-32.png"', out)
        self.assertNotIn('href="/favicon.svg"', out)

    def test_every_html_page_canonical_og_and_no_em_dash(self):
        pages = list(iter_html_pages())
        self.assertGreater(len(pages), 50)
        for path in pages:
            rel = str(path.relative_to(ROOT))
            text = path.read_text(encoding="utf-8")
            cm = CANONICAL_RE.search(text)
            self.assertIsNotNone(cm, f"{rel}: missing canonical")
            self.assertTrue(cm.group(1).startswith("https://ryzm.app/"), f"{rel}: bad canonical {cm.group(1)}")
            self.assertNotIn("vercel.app", cm.group(1), f"{rel}: vercel canonical")

            for prop, regex in OG_RE.items():
                m = regex.search(text)
                self.assertIsNotNone(m, f"{rel}: missing og:{prop}")
                if prop in ("url", "image"):
                    self.assertTrue(m.group(1).startswith("https://ryzm.app/"), f"{rel}: bad og:{prop}")

            tm = TITLE_RE.search(text)
            self.assertIsNotNone(tm, f"{rel}: missing <title>")
            self.assertNotIn("\u2014", tm.group(1), f"{rel}: em dash in title")

            dm = DESC_RE.search(text)
            self.assertIsNotNone(dm, f"{rel}: missing meta description")
            self.assertNotIn("\u2014", dm.group(1), f"{rel}: em dash in meta description")

            for lm in JSONLD_RE.finditer(text):
                raw = lm.group(1)
                self.assertNotIn("\u2014", raw, f"{rel}: em dash in JSON-LD")
                json.loads(raw)

            self.assertNotIn('data-provider="pending"', text, f"{rel}: disabled pending subscribe form")

    def test_subscribe_and_regime_have_live_substack_entry(self):
        subscribe = (ROOT / "subscribe/index.html").read_text(encoding="utf-8")
        self.assertIn('href="https://ryzm6121.substack.com/subscribe"', subscribe)
        self.assertIn('data-ryzm-event="newsletter_signup_click"', subscribe)
        self.assertNotIn('name="email"', subscribe)
        for rel in ("index.html", "regime/index.html", "regime-dial/index.html", "priced-in-map/index.html"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn('data-provider="substack"', text, f"{rel}: missing live Substack form")
            self.assertIn('action="https://ryzm6121.substack.com/subscribe"', text, f"{rel}: missing Substack action")

    def test_tool_pages_ssg_svg_prose_faq_og_and_redirects(self):
        cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        redir_map = {r.get("source"): (r.get("destination"), r.get("permanent")) for r in (cfg.get("redirects") or [])}
        self.assertEqual(redir_map.get("/macro-compass"), ("/regime-dial/", True))
        self.assertEqual(redir_map.get("/macro-compass/"), ("/regime-dial/", True))

        sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        for url in ("https://ryzm.app/regime-dial/", "https://ryzm.app/priced-in-map/"):
            self.assertIn(url, sitemap)
            self.assertIn(url, llms)

        checks = [
            ("regime-dial/index.html", 'id="compass-svg"', 'class="cmp-needle"', "assets/og/regime-dial.png"),
            ("priced-in-map/index.html", 'id="bubble-svg"', 'class="bm-b ', "assets/og/priced-in-map.png"),
        ]
        for rel, svg_marker, shape_marker, og_rel in checks:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(svg_marker, text, f"{rel}: missing SVG element")
            self.assertIn(shape_marker, text, f"{rel}: missing pre-rendered SVG shapes")
            self.assertIn("https://ryzm.app/" + og_rel, text, f"{rel}: missing page-specific OG image")
            self.assertTrue((ROOT / (og_rel + ".b64")).is_file(), f"missing {og_rel}.b64")

            m = re.search(r'<article class="tool-prose">(.*?)</article>', text, re.S)
            self.assertIsNotNone(m, f"{rel}: missing tool-prose")
            plain = re.sub(r"<[^>]+>", " ", m.group(1))
            words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'/+-]*", plain)
            self.assertGreaterEqual(len(words), 500, f"{rel}: prose too short ({len(words)} words)")

            graph = []
            for lm in JSONLD_RE.finditer(text):
                doc = json.loads(lm.group(1))
                graph.extend(doc.get("@graph", [doc]))
            types = {node.get("@type") for node in graph}
            self.assertIn("SoftwareApplication", types, f"{rel}: missing SoftwareApplication JSON-LD")
            self.assertIn("FAQPage", types, f"{rel}: missing FAQPage JSON-LD")

    def test_content_pages_have_breadcrumbs_article_image_meta_bounds_and_zero_orphans(self):
        import html as _html
        from collections import defaultdict

        section_roots = {
            "/articles/", "/briefs/", "/notes/",
            "/articles/frameworks/", "/articles/rates/", "/articles/funding/",
            "/articles/fx/", "/articles/korea/", "/articles/credit/", "/articles/equities/",
        }
        titles, descs = {}, {}
        inbound_peer = defaultdict(set)
        leaf_urls = []

        for path in iter_html_pages():
            rel = str(path.relative_to(ROOT))
            if not rel.startswith(("articles/", "briefs/", "notes/")):
                continue
            url_path = "/" + rel[:-len("index.html")] if rel.endswith("index.html") else "/" + rel
            text = path.read_text(encoding="utf-8")

            tm = TITLE_RE.search(text)
            self.assertIsNotNone(tm, f"{rel}: missing <title>")
            title = _html.unescape(tm.group(1)).strip()
            self.assertNotIn(title, titles, f"duplicate title across {titles.get(title)} and {rel}")
            titles[title] = rel

            dm = DESC_RE.search(text)
            self.assertIsNotNone(dm, f"{rel}: missing meta description")
            desc = _html.unescape(dm.group(1)).strip()
            self.assertGreaterEqual(len(desc), 60, f"{rel}: description too short ({len(desc)})")
            self.assertLessEqual(len(desc), 160, f"{rel}: description too long ({len(desc)})")
            self.assertNotIn(desc, descs, f"duplicate description across {descs.get(desc)} and {rel}")
            descs[desc] = rel
            self.assertIn('name="twitter:description"', text, f"{rel}: missing twitter:description")

            nodes = []
            for lm in JSONLD_RE.finditer(text):
                doc = json.loads(lm.group(1))
                nodes.extend(doc.get("@graph", [doc]))
            bcs = [n for n in nodes if n.get("@type") == "BreadcrumbList"]
            self.assertTrue(bcs, f"{rel}: missing BreadcrumbList JSON-LD")
            self.assertGreaterEqual(len(bcs[0].get("itemListElement") or []), 2, f"{rel}: breadcrumb too short")

            if url_path not in section_roots:
                leaf_urls.append(url_path)
                arts = [n for n in nodes if n.get("@type") in ("Article", "NewsArticle", "BlogPosting")]
                self.assertTrue(arts, f"{rel}: missing Article JSON-LD")
                for req in ("headline", "description", "datePublished", "dateModified", "author", "publisher", "image", "mainEntityOfPage"):
                    self.assertTrue(arts[0].get(req), f"{rel}: Article JSON-LD missing {req}")

                main_m = re.search(r"<main[^>]*>(.*?)</main>", text, re.S)
                main_html = main_m.group(1) if main_m else text
                hrefs = set(re.findall(r'href="(/[^"#?]*)"', main_html))
                self.assertTrue(
                    any(h in ("/regime-dial/", "/priced-in-map/", "/regime/") for h in hrefs),
                    f"{rel}: missing link to live RYZM tools",
                )
                for h in hrefs:
                    if h != url_path and h.startswith(("/articles/", "/briefs/", "/notes/")) and h not in section_roots:
                        inbound_peer[h].add(url_path)

        orphans = [u for u in leaf_urls if not inbound_peer[u]]
        self.assertEqual(orphans, [], f"content pages with zero peer inbound links: {orphans[:10]}")


if __name__ == "__main__":
    unittest.main()
