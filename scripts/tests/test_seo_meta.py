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

    def test_subscribe_and_regime_have_live_substack_form(self):
        for rel in ("index.html", "subscribe/index.html", "regime/index.html"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn('data-provider="substack"', text, f"{rel}: missing live Substack form")
            self.assertIn('action="https://ryzm6121.substack.com/subscribe"', text, f"{rel}: missing Substack action")


if __name__ == "__main__":
    unittest.main()
