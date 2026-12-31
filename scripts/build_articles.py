#!/usr/bin/env python3
"""Build in-site article pages for ryzm.app from WordPress and local Close folders.

Usage (from the repo root):
  python3 scripts/build_articles.py
      WordPress collection is paused unless RYZM_FETCH_WORDPRESS=1.
      Existing /articles and /notes pages stay as the archive.
  python3 scripts/build_articles.py --retemplate
      Re-render existing pages with the current template; no WordPress fetch.
  python3 scripts/build_articles.py --local-close /path/to/korea-close-YYYYMMDD --retemplate
      Ingest one Close folder (repeat --local-close as needed), persist it under
      sources/closes/, and rebuild. Prefer --retemplate so a Close publish does
      not depend on a live WordPress fetch.
      After ingest, refresh the home hero (scripts/CLOSE_PUBLISH.md):
        python3 scripts/pipeline/home_hero.py --from-close <the same folder>
  python3 scripts/build_articles.py --local-closes-dir /path/to/closes --retemplate
      Ingest every korea-close-YYYYMMDD and us-close-YYYYMMDD folder in a directory.

Python 3 standard library only. Idempotent: safe to run every day.

Local Close posts are written to sources/closes/<slug>.json and
assets/articles/<slug>.png.b64. Later WordPress-driven runs merge those files
back in and will not delete or overwrite them.

This script never edits ul.breaking-list or div.feed in index.html. Those
sections are committed by Gemini via Apps Script. Before pushing index.html,
re-fetch main and rebase so those live sections are the latest version.

What it does
  1. Fetches every post from the WordPress.com public API (ryzm9.wordpress.com).
  2. Keeps long-form market articles (research summaries, framework notes,
     Korea/US close, key issues, rates/FX/funding analysis). Skips Daily Briefs,
     Market Wire news notes, off-topic series, and very short posts.
  3. Writes /articles/<slug>/index.html for each article, /articles/index.html,
     and /articles/<category>/ for each category that has articles
     (frameworks, rates, funding, fx, korea, credit).
     Daily Briefs get their own pages at /notes/<slug>/ plus /notes/index.html
     (kept out of the Articles list). The WordPress About page is rendered at /about/.
  4. Rewrites links to those WordPress posts in index.html and llms.txt
     (including the JSON-LD block) so they point to the in-site pages.
  5. Regenerates sitemap.xml and the "## Articles" section of llms.txt.
  6. Assigns each article a research category (see CATEGORY RULES below), writes
     data-cat / data-search attributes for the /articles/ search and filter, adds
     2-3 "Related articles" to every article page, and stores the categories in
     articles/manifest.json ("items").
  7. Keeps the home page Breaking cards and Feed cards newest-first (by KST time).
"""
import base64
import html
import json
import os
import re
import shutil
import struct
import sys
import textwrap
import urllib.request
from datetime import datetime, timedelta, timezone
import email.utils
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_chrome  # noqa: E402  (the menu and section tabs)

SITE = "https://ryzm.app"
WP_SITE = "ryzm9.wordpress.com"
WP_SOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wp_sources.json")
API = "https://public-api.wordpress.com/rest/v1.1/sites/%s/posts/" % WP_SITE
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "articles")
MANIFEST = os.path.join(OUT, "manifest.json")
NOTES_OUT = os.path.join(ROOT, "notes")
NOTES_MANIFEST = os.path.join(NOTES_OUT, "manifest.json")
ABOUT_OUT = os.path.join(ROOT, "about")
ABOUT_SLUG = "about-2"
BRIEF_CAT = "Daily Brief"
SOURCES = os.path.join(ROOT, "sources", "closes")
ASSET_ARTICLES = os.path.join(ROOT, "assets", "articles")
KST = timezone(timedelta(hours=9))

INCLUDE_CATS = {"Key Issues", "Framework Note", "Korea Close", "US Close",
                "Rates & Bonds", "FX", "Funding & Liquidity", "Korea Bridge", "Credit"}
EXCLUDE_CATS = {"Daily Brief", "Market Wire", "Young Trends Daily", "Science & Tech Daily",
                "Short Reflections", "Tech Idea", "Everyday Explainers"}
MIN_TEXT_CHARS = 900

FAVICON_LINKS = """<link rel="icon" type="image/png" sizes="32x32" href="/assets/img/ryzm-mark-32.png">
<link rel="icon" type="image/png" href="/assets/img/ryzm-mark.png">
<link rel="apple-touch-icon" href="/assets/img/ryzm-mark.png">
<link rel="alternate" type="application/rss+xml" title="RYZM RSS" href="/rss.xml">"""
OG_TAGS = """<meta property="og:image" content="%s/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:image" content="%s/og-image.png">
""" % (SITE, SITE)
WP_SUBSCRIBE = "https://ryzm9.wordpress.com/subscribe/"



# ---------------------------------------------------------------- fetch
def fetch_posts():
    posts, page = [], 1
    fields = "ID,title,date,modified,URL,slug,content,excerpt,categories,tags,status"
    while True:
        url = "%s?number=100&page=%d&fields=%s" % (API, page, fields)
        req = urllib.request.Request(url, headers={"User-Agent": "ryzm-site-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
        batch = data.get("posts", [])
        posts.extend(batch)
        if not batch or len(posts) >= data.get("found", 0):
            break
        page += 1
    return [p for p in posts if p.get("status", "publish") == "publish"]


FRAMEWORK_NOTE_CAT_ID = 199488472  # WordPress category "Framework Note"


def cats_of(p):
    """Return WordPress category names, unescaped. Also treat category ID 199488472 as Framework Note."""
    raw = p.get("categories") or {}
    names = set()
    items = raw.items() if isinstance(raw, dict) else [(None, x) for x in (raw or [])]
    for key, meta in items:
        if isinstance(meta, dict):
            name = html.unescape(meta.get("name") or (key or "") or "")
            cid = meta.get("ID") or meta.get("id")
        else:
            name = html.unescape(key if isinstance(key, str) else (meta or ""))
            cid = None
        if name:
            names.add(name)
        try:
            if cid is not None and int(cid) == FRAMEWORK_NOTE_CAT_ID:
                names.add("Framework Note")
        except (TypeError, ValueError):
            pass
    return names


def plain(s):
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
    return re.sub(r"\s+([.,;:!?)])", r"\1", t)


def is_article(p):
    cats = cats_of(p)
    if cats & EXCLUDE_CATS or not cats & INCLUDE_CATS:
        return False
    return len(plain(p.get("content"))) >= MIN_TEXT_CHARS


def is_brief(p):
    return BRIEF_CAT in cats_of(p) and len(plain(p.get("content"))) >= 200


def fetch_page(slug):
    url = "%sslug:%s?type=page&fields=ID,title,date,modified,URL,slug,content" % (API, slug)
    req = urllib.request.Request(url, headers={"User-Agent": "ryzm-site-build/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def type_label(p):
    t, cats = plain(p["title"]), cats_of(p)
    if re.search(r"Goldman|Hartnett|Flow Show", t):
        return "Research Summary"
    if "Framework Note" in cats:
        return "Framework"
    if "Korea Close" in cats:
        return "Korea Close"
    if "US Close" in cats:
        return "US Close"
    if "Key Issues" in cats:
        return "Key Issue"
    return "Analysis"


# ---------------------------------------------------------------- categories
# CATEGORY RULES (deterministic; same input -> same output)
# Pills on /articles/: All, Rates, Funding, FX, Korea, Credit, Frameworks.
# A pill is dropped when no article is in it.
#
# An article can sit in several categories (data-cat="Rates Frameworks"); the
# filter matches any of them. The first one ("primary") is the label shown on
# the list and drives "Related articles".
#
# 1. Membership. An article is in a category when ANY of these match:
#    Frameworks  WordPress category "Framework Note" (ID 199488472)
#    Korea       WordPress category "Korea Close"; or "Korea Bridge" unless the post
#                is a "US Close"; or a title keyword: Korea, KOSPI, KOSDAQ, BOK, won, KRW, KTB
#    Funding     WordPress category "Funding & Liquidity"; or title keyword: SOFR, IORB,
#                repo, reserves, funding, liquidity, bill(s), collateral
#    FX          WordPress category "FX"; or title keyword: FX, dollar, currency, hedging
#    Credit      WordPress category "Credit"; or title keyword: credit, spread(s), default,
#                high yield, private credit, IPO, debt, leverage/leveraged, payout
#    Rates       WordPress category "Rates & Bonds" or "US Close"; or title keyword:
#                Treasury, yield(s), curve, term premium, bond(s), long end, rate(s),
#                Fed, FOMC, mortgage
# 2. Primary category (the label):
#    a. "Frameworks" for Framework Notes;
#    b. else the first category whose TITLE keyword matched, checked in the order
#       Korea, Funding, Credit, FX, Rates;
#    c. else, by post type: Korea Close -> Korea, US Close -> Rates;
#    d. else the first WordPress-category match in the order Funding, FX, Credit, Rates, Korea;
#    e. else "Rates".
CATEGORY_ORDER = ["Rates", "Funding", "FX", "Korea", "Credit", "Equities", "Frameworks"]
CATEGORY_DESCRIPTIONS = {
    "Frameworks": "RYZM Frameworks: reading frameworks on how US rates, dollar funding, and FX move into Korean markets. Not forecasts.",
    "Rates": "RYZM articles on US rates, Treasuries, and the yield curve, and how they reach Korean markets.",
    "Funding": "RYZM articles on dollar funding, SOFR, reserves, and liquidity plumbing.",
    "FX": "RYZM articles on the US dollar, the Korean won, FX swap basis, and currency hedging costs.",
    "Korea": "RYZM articles on Korean markets, the won, and how US rates and funding reach Korea.",
    "Credit": "RYZM articles on credit, spreads, and related market structure.",
    "Equities": "RYZM articles on equity strategy and sell-side outlooks, summarized with attribution.",
}


def cat_slug(name):
    """Stable URL slug for a library category (Frameworks -> frameworks)."""
    return (name or "").strip().lower()


CATEGORY_SLUGS = {cat_slug(c): c for c in CATEGORY_ORDER}


def cat_href(name):
    """In-site library URL: All -> /articles/, Frameworks -> /articles/frameworks/."""
    if not name or name == "All":
        return "/articles/"
    return "/articles/%s/" % cat_slug(name)

TITLE_KEYWORDS = [
    ("Korea", r"\b(korea|korean|kospi|kosdaq|bok|won|krw|ktb)\b|\bbok[\u2019']s\b"),
    ("Funding", r"\b(sofr|iorb|repo|reserves|funding|liquidity|bills?|collateral)\b"),
    ("Credit", r"\b(credit|spreads?|default|high[- ]yield|ipo|debt|leverag\w*|payout)\b"),
    ("FX", r"\b(fx|dollar|currency|hedging)\b"),
    ("Rates", r"\b(treasury|yields?|curve|term premium|bonds?|long end|rates?|fed|fomc|mortgage)\b"),
]
WP_CATEGORY_MAP = [("Funding", {"Funding & Liquidity"}), ("FX", {"FX"}), ("Credit", {"Credit"}), ("Equities", {"Equities"}),
                   ("Rates", {"Rates & Bonds", "US Close"}), ("Korea", {"Korea Close"}),
                   ("Frameworks", {"Framework Note"})]


def categorize(title, wp_cats):
    """Return (primary, [categories in CATEGORY_ORDER]) for an article. See CATEGORY RULES."""
    t = title.lower().replace("\u2019", "'")
    wp = set(wp_cats or ())
    title_hits = [c for c, rx in TITLE_KEYWORDS if re.search(rx, t)]
    wp_hits = [c for c, names in WP_CATEGORY_MAP if wp & names]
    if "Korea Bridge" in wp and "US Close" not in wp:
        wp_hits.append("Korea")
    cats = set(title_hits) | set(wp_hits)
    if "Framework Note" in wp:
        cats.add("Frameworks")
        primary = "Frameworks"
    elif title_hits:
        primary = title_hits[0]
    elif "Korea Close" in wp:
        primary = "Korea"
    elif "US Close" in wp:
        primary = "Rates"
    elif wp_hits:
        primary = wp_hits[0]
    else:
        primary = "Rates"
    cats.add(primary)
    ordered = [primary] + [c for c in CATEGORY_ORDER if c in cats and c != primary]
    return primary, ordered


def apply_categories(a):
    a["category"], a["categories"] = categorize(a["title"], a.get("wp_cats") or [])
    return a


def related_for(a, arts, n=3):
    """Chronological neighbors in the same primary category plus recent peers; zero orphan leaves."""
    all_sorted = sorted(arts, key=lambda b: (b["date"], b["slug"]), reverse=True)
    same_cat = [b for b in all_sorted if b["category"] == a["category"]]
    picks = []

    def add(b):
        if b["slug"] != a["slug"] and all(x["slug"] != b["slug"] for x in picks):
            picks.append(b)

    pool = same_cat if len(same_cat) >= 2 else all_sorted
    idx = next((i for i, b in enumerate(pool) if b["slug"] == a["slug"]), None)
    if idx is not None and len(pool) >= 2:
        add(pool[(idx + 1) % len(pool)])
        add(pool[(idx - 1) % len(pool)])
    # A leaf alone in its category takes its neighbors from the full list, so link
    # back from those neighbors; otherwise a newer post can leave it with no inbound link.
    cat_count = {}
    for b in arts:
        cat_count[b["category"]] = cat_count.get(b["category"], 0) + 1
    i_all = next((i for i, b in enumerate(all_sorted) if b["slug"] == a["slug"]), None)
    if i_all is not None and len(all_sorted) >= 2:
        for j in (i_all + 1, i_all - 1):
            b = all_sorted[j % len(all_sorted)]
            if cat_count.get(b["category"]) == 1 and len(picks) < n:
                add(b)
    for b in same_cat:
        if len(picks) >= n:
            break
        add(b)
    for b in all_sorted:
        if len(picks) >= n:
            break
        if set(b.get("categories") or ()) & set(a.get("categories") or ()):
            add(b)
    for b in all_sorted:
        if len(picks) >= n:
            break
        add(b)
    return picks[:n]


def norm_url(u):
    u = u.split("#")[0].split("?")[0]
    u = re.sub(r"^http://", "https://", u)
    return u.rstrip("/") + "/"


# ---------------------------------------------------------------- sanitize
ALLOWED = {"p", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "strong", "em", "b", "i",
           "a", "blockquote", "table", "thead", "tbody", "tfoot", "tr", "th", "td",
           "figure", "figcaption", "img", "br", "hr", "code", "pre", "sup", "sub", "caption"}
VOID = {"img", "br", "hr"}
DROP_WITH_CONTENT = {"script", "style", "iframe", "noscript", "form", "object", "embed",
                     "svg", "button", "input", "select", "textarea", "video", "audio"}
DROP_CLASS = re.compile(r"sharedaddy|sd-|jp-relatedposts|wpcnt|wp-block-buttons|like|share|"
                        r"subscribe|jetpack", re.I)
ATTRS = {"a": {"href", "title"}, "img": {"src", "alt", "width", "height"},
         "th": {"colspan", "rowspan", "scope"}, "td": {"colspan", "rowspan"}}


class Sanitizer(HTMLParser):
    def __init__(self, link_map):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.stack, self.link_map = [], 0, [], link_map

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip:
            if tag not in VOID:
                self.skip += 1
            return
        if tag in DROP_WITH_CONTENT or DROP_CLASS.search(a.get("class") or "") or \
                (a.get("id") or "").startswith(("jp-", "sharing", "like-post")):
            if tag not in VOID:
                self.skip = 1
            return
        if tag == "h1":
            tag = "h2"
        if tag not in ALLOWED:
            self.stack.append(None)  # unwrap (div, span, section ...)
            return
        keep = []
        for k in sorted(ATTRS.get(tag, ())):
            v = a.get(k)
            if not v:
                continue
            if k in ("href", "src"):
                v = v.strip()
                if v.startswith("//"):
                    v = "https:" + v
                if k == "href" and norm_url(v) in self.link_map:
                    v = self.link_map[norm_url(v)]
                elif not re.match(r"^(https?:|mailto:|/)", v):
                    continue
            keep.append('%s="%s"' % (k, html.escape(v, quote=True)))
        if tag == "a":
            href = a.get("href") or ""
            if not any(x.startswith("href=") for x in keep):
                self.stack.append(None)
                return
            if not any(x.startswith('href="/') for x in keep):
                keep += ['target="_blank"', 'rel="noopener"']
        if tag == "img":
            if not any(x.startswith("src=") for x in keep):
                return
            keep.append('loading="lazy"')
        self.out.append("<%s%s>" % (tag, "".join(" " + x for x in keep)))
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and not self.skip and self.stack:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.skip:
            self.skip -= 1
            return
        if not self.stack:
            return
        t = self.stack.pop()
        if t:
            self.out.append("</%s>" % t)

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))


def sanitize(content, link_map):
    s = Sanitizer(link_map)
    s.feed(content or "")
    s.close()
    body = "".join(s.out)
    body = re.sub(r"<p>\s*</p>", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body.strip()


def clip_desc(text, limit=155):
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(",;:.") + "…"


def description(p):
    paras = [plain(x) for x in re.findall(r"<p[^>]*>(.*?)</p>", p.get("content") or "", re.S)]
    for t in paras:
        if len(t) > 60 and not re.match(r"(Source note|Sources checked|Sources:)", t, re.I):
            break
    else:
        t = plain(p.get("excerpt"))
    t = t.replace("[…]", "").replace("[&hellip;]", "").strip()
    return clip_desc(t, 155)


def breadcrumb_ld(items):
    return jsonld({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": url}
            for i, (name, url) in enumerate(items)
        ],
    })


def fmt_date(iso):
    d = datetime.fromisoformat(iso)
    return (d.strftime("%b ") + str(d.day) + d.strftime(", %Y"))


def esc(s):
    return html.escape(s, quote=True)


def jsonld(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1).replace("</", "<\\/")


# ---------------------------------------------------------------- templates
CSS = """
  :root {
    color-scheme: light dark;
    --bg: #f6f2ec;
    --surface: #fffdfa;
    --surface-2: #f2ece4;
    --border: #e6ddd2;
    --border-strong: #d4c7b8;
    --text: #1a1512;
    --text-2: #463c35;
    --text-muted: #7b6f65;
    --accent: #c47b4a;
    --accent-ink: #9c5729;
    --accent-soft: rgba(196, 123, 74, 0.12);
    --ink-band: #1a1512;
    --ink-band-text: #d9cfc4;
    --green: #2f7a5c;
    --red: #b5402f;
    --amber: #a87708;
    --blue: #3c6c8c;
    --purple: #6f5283;
    --serif: "Newsreader", "Iowan Old Style", Georgia, "Times New Roman", serif;
    --sans: "IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --shadow: 0 1px 2px rgba(26, 21, 18, 0.04), 0 8px 24px -12px rgba(26, 21, 18, 0.10);
    --radius: 12px;
    --wrap: 1240px;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #12100e;
      --surface: #1a1714;
      --surface-2: #221e1a;
      --border: #2f2924;
      --border-strong: #433a33;
      --text: #f3ede6;
      --text-2: #d3c9bf;
      --text-muted: #9a8e84;
      --accent: #d38d5c;
      --accent-ink: #e5a677;
      --accent-soft: rgba(211, 141, 92, 0.14);
      --ink-band: #0b0a09;
      --green: #5fb08e;
      --red: #e0705e;
      --amber: #d9a93a;
      --blue: #7aa8c7;
      --purple: #a98bbd;
      --shadow: 0 1px 2px rgba(0, 0, 0, 0.3), 0 8px 24px -12px rgba(0, 0, 0, 0.5);
    }
  }

  * { margin: 0; padding: 0; box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
  body {
    font-family: var(--sans);
    background: var(--bg);
    color: var(--text);
    line-height: 1.55;
    min-height: 100vh;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
    font-feature-settings: "cv11", "ss01";
    letter-spacing: -0.006em;
  }
  a { color: inherit; text-decoration: none; }
  button { font-family: inherit; cursor: pointer; border: none; background: none; color: inherit; }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 4px; }
  ::selection { background: var(--accent-soft); }

  /* ---------- header ---------- */
  body > header {
    position: sticky;
    top: 0;
    z-index: 100;
    background: color-mix(in srgb, var(--bg) 88%, transparent);
    -webkit-backdrop-filter: saturate(160%) blur(14px);
    backdrop-filter: saturate(160%) blur(14px);
    border-bottom: 1px solid var(--border);
  }
  .header-top {
    max-width: var(--wrap);
    margin: 0 auto;
    height: 64px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 24px;
    padding: 0 28px;
  }
  .logo, a.logo {
    display: inline-flex;
    align-items: center;
    white-space: nowrap;
    font-weight: 700;
    font-size: 19px;
    letter-spacing: -0.04em;
    color: var(--text);
  }
  .logo::before {
    content: "";
    width: 26px;
    height: 26px;
    border-radius: 7px;
    background: #1a1512 url("/favicon.svg") center / cover no-repeat;
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.06);
    flex: none;
    margin-right: 10px;
  }
  .logo span { color: var(--accent); font-weight: 700; }
  nav {
    display: flex;
    align-items: center;
    gap: 2px;
    padding: 4px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--surface);
    font-size: 13.5px;
    font-weight: 500;
    color: var(--text-muted);
  }
  nav a {
    padding: 6px 14px;
    border-radius: 999px;
    transition: color 0.15s, background-color 0.15s;
    white-space: nowrap;
  }
  nav a:hover { color: var(--text); background: var(--surface-2); }
  nav a.active { color: var(--surface); background: var(--text); font-weight: 600; }
  .header-cta {
    background: var(--text);
    color: var(--surface);
    padding: 9px 16px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    transition: background-color 0.15s, transform 0.15s;
  }
  .header-cta::before {
    content: "";
    display: inline-block;
    vertical-align: 1px;
    margin-right: 8px;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 30%, transparent);
  }
  .header-cta:hover { background: var(--accent-ink); }

  /* ---------- footer ---------- */
  footer {
    background: var(--ink-band);
    color: var(--ink-band-text);
    padding: 40px 28px;
    margin-top: 72px;
  }
  .footer-inner {
    max-width: var(--wrap);
    margin: 0 auto;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px 32px;
    flex-wrap: wrap;
    font-size: 13px;
  }
  .footer-inner > div:first-child { font-family: var(--serif); font-size: 18px; color: #fffdf9; letter-spacing: -0.01em; }
  .footer-links { display: flex; gap: 24px; }
  .footer-links a { color: var(--ink-band-text); border-bottom: 1px solid transparent; transition: color 0.15s, border-color 0.15s; }
  .footer-links a:hover { color: #fffdf9; border-color: var(--accent); }

  /* ---------- section titles ---------- */
  .section-title {
    font-size: 11.5px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.14em;
    color: var(--text-muted);
    margin-bottom: 20px;
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .section-title::before {
    content: "";
    width: 8px;
    height: 8px;
    border-radius: 2px;
    background: var(--accent);
    flex: none;
  }
  .section-title::after { content: ""; flex: 1; height: 1px; background: var(--border); }

  .tag {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--accent-soft);
    color: var(--accent-ink);
    padding: 3px 9px 3px 8px;
    border-radius: 999px;
    font-weight: 600;
    font-size: 11px;
    letter-spacing: 0.02em;
    line-height: 1.3;
  }
  .tag::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
  .tag.high { background: color-mix(in srgb, var(--red) 12%, transparent); color: var(--red); }
  .tag.mid { background: color-mix(in srgb, var(--amber) 14%, transparent); color: var(--amber); }
  .tag.green { background: color-mix(in srgb, var(--green) 12%, transparent); color: var(--green); }
  .tag.blue { background: color-mix(in srgb, var(--blue) 12%, transparent); color: var(--blue); }

  @media (max-width: 900px) {
    .header-top { flex-wrap: wrap; height: auto; padding: 10px 16px 0; gap: 10px 16px; }
    nav {
      order: 3;
      width: calc(100% + 32px);
      margin: 0 -16px;
      border: none;
      border-top: 1px solid var(--border);
      border-radius: 0;
      background: transparent;
      padding: 8px 12px;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      scrollbar-width: none;
    }
    nav::-webkit-scrollbar { display: none; }
    nav a { padding: 6px 12px; }
    .header-cta { padding: 7px 13px; font-size: 12.5px; }
    footer { padding: 32px 20px; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation-duration: 0.001ms !important; animation-iteration-count: 1 !important; transition-duration: 0.001ms !important; }
  }

  main { max-width: var(--wrap); margin: 0 auto; padding: 48px 28px 32px; }
  .back {
    display: inline-flex; align-items: center; gap: 8px;
    font-size: 13px; font-weight: 500; color: var(--text-muted);
    transition: color 0.15s;
  }
  .back:hover { color: var(--accent-ink); }

  /* ---------- article page ---------- */
  .article-wrap { max-width: 720px; margin: 0 auto; }
  .article-head { padding: 28px 0 32px; margin-bottom: 40px; border-bottom: 1px solid var(--border); }
  .meta { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; font-size: 13px; color: var(--text-muted); font-variant-numeric: tabular-nums; }
  .meta .dot { width: 3px; height: 3px; border-radius: 50%; background: var(--border-strong); }
  .article-head .meta { margin-bottom: 18px; }
  h1.title {
    font-family: var(--serif);
    font-size: clamp(32px, 5vw, 50px);
    line-height: 1.08;
    letter-spacing: -0.025em;
    font-weight: 500;
    color: var(--text);
    text-wrap: balance;
    font-optical-sizing: auto;
  }
  .prose {
    font-family: var(--serif);
    font-size: 20px;
    line-height: 1.7;
    color: var(--text-2);
    max-width: 68ch;
    font-optical-sizing: auto;
    hanging-punctuation: first;
  }
  .prose > * + * { margin-top: 1.1em; }
  .prose strong, .prose b { font-weight: 600; color: var(--text); }
  .prose h2 {
    font-family: var(--serif); font-size: 30px; line-height: 1.2; letter-spacing: -0.02em;
    font-weight: 500; color: var(--text); margin-top: 2.1em; scroll-margin-top: 96px;
  }
  .prose h3 {
    font-family: var(--sans); font-size: 18px; line-height: 1.4; font-weight: 600;
    letter-spacing: -0.01em; color: var(--text); margin-top: 1.9em;
  }
  .prose h4, .prose h5, .prose h6 {
    font-family: var(--sans); font-size: 13px; font-weight: 700; letter-spacing: 0.12em;
    text-transform: uppercase; color: var(--text-muted); margin-top: 1.8em;
  }
  .prose h2 + *, .prose h3 + *, .prose h4 + * { margin-top: 0.6em; }
  .prose a {
    color: var(--accent-ink); text-decoration: underline; text-underline-offset: 3px;
    text-decoration-thickness: 1px; text-decoration-color: color-mix(in srgb, var(--accent) 45%, transparent);
    overflow-wrap: anywhere; transition: text-decoration-color 0.15s;
  }
  .prose a:hover { text-decoration-color: var(--accent); }
  .prose ul, .prose ol { padding-left: 1.3em; }
  .prose li { padding-left: 0.2em; }
  .prose li + li { margin-top: 0.45em; }
  .prose li::marker { color: var(--accent); }
  .prose blockquote {
    position: relative; margin-left: 0; padding: 4px 0 4px 26px;
    border-left: 2px solid var(--accent); font-style: italic; color: var(--text);
    font-size: 1.08em; line-height: 1.55;
  }
  .prose hr { border: none; height: 1px; background: var(--border); margin: 2.4em 0; }
  .prose table {
    width: 100%; border-collapse: collapse; font-family: var(--sans); font-size: 14.5px; line-height: 1.5;
    display: block; overflow-x: auto; font-variant-numeric: tabular-nums;
    border: 1px solid var(--border); border-radius: 10px; background: var(--surface);
  }
  .prose th, .prose td { padding: 10px 14px; text-align: left; border-bottom: 1px solid var(--border); vertical-align: top; }
  .prose tr:last-child td { border-bottom: none; }
  .prose th { background: var(--surface-2); font-weight: 600; color: var(--text); font-size: 12.5px; letter-spacing: 0.02em; white-space: nowrap; }
  .prose td { color: var(--text-2); }
  .prose tbody tr:nth-child(even) td { background: color-mix(in srgb, var(--surface-2) 45%, transparent); }
  .prose img { max-width: 100%; height: auto; border-radius: 10px; }
  .prose figure { margin: 1.6em 0; }
  .prose figcaption, .prose caption { font-family: var(--sans); font-size: 13px; color: var(--text-muted); margin-top: 8px; }
  .prose code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: var(--surface-2); padding: 1px 6px; border-radius: 4px; font-size: 0.82em; }
  .prose pre { background: var(--surface-2); padding: 14px 16px; border-radius: 8px; overflow-x: auto; font-size: 14px; }
  .prose sup { font-size: 0.7em; }

  .origin {
    margin: 64px auto 0; max-width: 720px; padding: 20px 0 0; border-top: 1px solid var(--border);
    font-size: 13px; color: var(--text-muted); display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  }
  .origin a { color: var(--text-2); }
  .origin span a { text-decoration: underline; text-underline-offset: 3px; text-decoration-color: var(--border-strong); }
  .origin a:hover { color: var(--accent-ink); }

  /* ---------- articles index ---------- */
  .page-head { max-width: 920px; margin: 0 auto 40px; padding: 24px 0 32px; border-bottom: 1px solid var(--border); }
  .page-head .section-title { margin-bottom: 18px; }
  .page-head .section-title::before { background: var(--blue); }
  .page-head .section-title::after { display: none; }
  h1.page-title { font-family: var(--serif); font-size: clamp(40px, 6vw, 64px); font-weight: 500; letter-spacing: -0.03em; line-height: 1; }
  .page-lead { color: var(--text-2); font-size: 17px; margin-top: 16px; max-width: 40em; }
  .page-count { margin-top: 12px; font-size: 13px; color: var(--text-muted); font-variant-numeric: tabular-nums; }
  .list { max-width: 920px; margin: 0 auto; }
  .month {
    font-size: 11.5px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; color: var(--text-muted);
    padding: 36px 0 12px; display: flex; align-items: center; gap: 12px;
  }
  .month:first-child { padding-top: 0; }
  .month::after { content: ""; flex: 1; height: 1px; background: var(--border); }
  .item {
    display: grid; grid-template-columns: 150px minmax(0, 1fr); grid-template-areas: "meta title" "meta desc";
    column-gap: 32px; row-gap: 6px; padding: 22px 4px; border-bottom: 1px solid var(--border);
    transition: background-color 0.15s;
  }
  .item:hover h2 { color: var(--accent-ink); }
  .item .meta { grid-area: meta; flex-direction: column; align-items: flex-start; gap: 8px; padding-top: 4px; font-size: 12.5px; }
  .item h2 { grid-area: title; font-family: var(--serif); font-size: 22px; font-weight: 500; line-height: 1.28; letter-spacing: -0.012em; transition: color 0.15s; color: var(--text); }
  .item p { grid-area: desc; font-size: 14.5px; color: var(--text-muted); line-height: 1.6; max-width: 68ch; }

  @media (max-width: 700px) {
    main { padding: 28px 18px 24px; }
    .article-head { padding: 20px 0 24px; margin-bottom: 28px; }
    .prose { font-size: 18.5px; line-height: 1.68; }
    .prose h2 { font-size: 25px; }
    .prose table { font-size: 13.5px; }
    .item { grid-template-columns: 1fr; grid-template-areas: "meta" "title" "desc"; padding: 18px 2px; }
    .item .meta { flex-direction: row; align-items: center; padding-top: 0; }
    .item h2 { font-size: 20px; }
  }

  /* ---------- library search + filter ---------- */
  .lib-tools { max-width: 920px; margin: -12px auto 28px; display: flex; flex-direction: column; gap: 14px; }
  .lib-tools[hidden] { display: none; }
  .lib-search { position: relative; }
  .lib-search input {
    width: 100%; min-height: 46px; padding: 11px 16px 11px 42px; font: inherit; font-size: 16px;
    color: var(--text); background: var(--surface); border: 1px solid var(--border-strong);
    border-radius: 999px; outline: none; -webkit-appearance: none; appearance: none;
    transition: border-color 0.15s, box-shadow 0.15s;
  }
  .lib-search input::placeholder { color: var(--text-muted); }
  .lib-search input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .lib-search svg { position: absolute; left: 16px; top: 50%; width: 16px; height: 16px; margin-top: -8px; color: var(--text-muted); pointer-events: none; }
  .lib-pills { display: flex; flex-wrap: wrap; gap: 6px; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 15px;
    border: 1px solid var(--border); border-radius: 999px; background: var(--surface);
    font-size: 13px; font-weight: 600; color: var(--text-2); transition: background-color 0.15s, color 0.15s, border-color 0.15s;
  }
  .pill:hover { border-color: var(--border-strong); color: var(--text); }
  .pill[aria-pressed="true"],
  .pill[aria-current="page"] { background: var(--text); color: var(--surface); border-color: var(--text); }
  a.pill { text-decoration: none; color: inherit; }
  a.pill:hover { color: var(--text); }
  .pill .n { font-weight: 500; font-size: 11.5px; opacity: 0.65; font-variant-numeric: tabular-nums; }
  .lib-empty { max-width: 920px; margin: 8px auto 0; padding: 28px 4px; color: var(--text-muted); font-size: 15px; border-bottom: 1px solid var(--border); }
  .item[hidden], .month[hidden], .lib-empty[hidden] { display: none !important; }
  .cat-label {
    font-size: 10.5px; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; color: var(--text-muted);
  }
  .meta a.cat-label:hover { color: var(--accent-ink); }

  /* ---------- related articles ---------- */
  .related { max-width: 720px; margin: 64px auto 0; }
  .related .section-title { margin-bottom: 8px; }
  .rel-item { display: block; padding: 18px 2px; border-bottom: 1px solid var(--border); }
  .rel-item .meta { font-size: 12px; margin-bottom: 6px; }
  .rel-item h3 { font-family: var(--serif); font-size: 20px; font-weight: 500; line-height: 1.3; letter-spacing: -0.01em; color: var(--text); transition: color 0.15s; }
  .rel-item:hover h3 { color: var(--accent-ink); }
  .related + .origin { margin-top: 40px; }

  /* ---------- subscribe ---------- */
  .subscribe { max-width: 720px; margin: 56px auto 0; }
  .subscribe-inner {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: var(--shadow); padding: 28px 32px; display: flex; flex-wrap: wrap;
    align-items: center; justify-content: space-between; gap: 18px 28px;
  }
  .subscribe h2 {
    font-family: var(--serif); font-size: 26px; font-weight: 500;
    letter-spacing: -0.02em; line-height: 1.2; margin-bottom: 8px; color: var(--text);
  }
  .subscribe p { color: var(--text-2); font-size: 15.5px; max-width: 36em; line-height: 1.5; }
  .btn-subscribe {
    display: inline-flex; align-items: center; justify-content: center; min-height: 44px;
    padding: 0 22px; border-radius: 999px; background: var(--accent); color: #fffdf9;
    font-weight: 600; font-size: 15px; white-space: nowrap;
    box-shadow: 0 6px 20px -8px rgba(156, 87, 41, 0.6);
    transition: background-color 0.2s, transform 0.2s;
  }
  .btn-subscribe:hover { background: var(--accent-ink); transform: translateY(-1px); }
  .subscribe-page .btn-subscribe { margin-top: 28px; }

  /* ---------- touch targets (phones/tablets) ---------- */
  @media (max-width: 900px) {
    nav a { display: inline-flex; align-items: center; min-height: 40px; }
    nav {
      -webkit-mask-image: linear-gradient(90deg, #000 85%, transparent);
      mask-image: linear-gradient(90deg, #000 85%, transparent);
    }
    .header-cta { display: inline-flex; align-items: center; min-height: 40px; }
    .logo, a.logo { min-height: 40px; }
    .footer-links a, .back, .origin a, .btn-subscribe { display: inline-flex; align-items: center; min-height: 40px; }
    .subscribe-inner { padding: 24px 20px; }
    .subscribe h2 { font-size: 23px; }
    .btn-subscribe { min-height: 44px; }
    .origin { align-items: center; }
    .meta a.cat-label { display: inline-block; padding: 12px 0; margin: -12px 0; }
  }
"""

# Social and related links shown in every footer. Only verified accounts.
# The old X account (@Goeun_6121) is suspended; @ryzm6121 is the current one.
SOCIAL_LINKS = [
    ("X", site_chrome.X_URL),
    ("Bluesky", "https://bsky.app/profile/ryzm.app"),
    ("Substack", "https://ryzm6121.substack.com/"),
    ("YouTube", "https://www.youtube.com/@ryzm_6121"),
    ("Instagram", "https://www.instagram.com/ryzm_6121/"),
]

FOOTER = """<footer>
  <div class="footer-inner footer-v2">
    <div class="footer-brand">
      <div class="footer-logo">RYZM</div>
      <p>Frameworks, not forecasts. Korea as the early signal.</p>
    </div>
    <div class="footer-col" role="navigation" aria-label="Read">
      <div class="footer-h">Read</div>
      <a href="/start/">Start here</a>
      <a href="/briefs/">Briefs</a>
      <a href="/notes/">Daily Briefs</a>
      <a href="/closes/">Market Closes</a>
      <a href="/articles/frameworks/">Frameworks</a>
      <a href="/articles/">All articles</a>
      <a href="/regime-dial/">Regime Dial</a>
      <a href="/priced-in-map/">Priced-In Map</a>
      <a href="/regime/">Regime ledger</a>
      <a href="/archive/">Archive</a>
    </div>
    <div class="footer-col" role="navigation" aria-label="Site">
      <div class="footer-h">Site</div>
      <a href="/about/">About</a>
      <a href="/subscribe/">RYZM by email</a>
      <a href="/search/">Search</a>
      <a href="/rss.xml">RSS</a>
      <a href="/data/frameworks.json">Frameworks API</a>
    </div>
    <div class="footer-col" role="navigation" aria-label="Follow">
      <div class="footer-h">Follow</div>
%s
    </div>
  </div>
  <div class="footer-fine">Market data is delayed and may be revised. RYZM reads market structure; nothing here is a forecast or investment advice.</div>
</footer>""" % "\n".join('      <a href="%s" rel="noopener" target="_blank">%s</a>' % (u, n) for n, u in SOCIAL_LINKS)

# Email provider endpoint for the in-site form. Empty = provider not chosen yet:
# the form renders disabled and says so. Currently routed to Substack (GET
# pre-fills the reader's email on the Substack subscribe screen).
SUBSCRIBE_ACTION = "https://ryzm6121.substack.com/subscribe"
SUBSCRIBE_PROVIDER = "substack"
SUBSCRIBE_METHOD = "get"


def subscribe_form(uid, big=False, *, placeholder="you@example.com",
                   button=site_chrome.SUBSCRIBE, note="Sent by email via Substack. Free, unsubscribe anytime."):
    live = bool(SUBSCRIBE_ACTION)
    attrs = (' action="%s" method="%s" target="_blank"' % (esc(SUBSCRIBE_ACTION), esc(SUBSCRIBE_METHOD))) if live else ""
    dis = "" if live else " disabled"
    status = (note if live else
              "Sign-up opens soon. We are setting up the email service, so no address is collected yet.")
    return """<form class="sub-form%s" data-provider="%s"%s>
      <label class="sr-only" for="%s">Email address</label>
      <input type="email" id="%s" name="email" placeholder="%s" autocomplete="email" required%s>
      <button type="submit"%s>%s</button>
    </form>
    <p class="sub-status">%s</p>""" % (" sub-form-lg" if big else "", SUBSCRIBE_PROVIDER if live else "pending",
                                        attrs, uid, uid, esc(placeholder), dis, dis, esc(button), esc(status))


SUBSCRIBE = """<aside class="subscribe" aria-label="Email subscription">
  <div class="subscribe-inner">
    <div>
      <div class="sub-kicker">RYZM on Substack</div>
      <h2>Get RYZM by email</h2>
      <p>A short Monday note on the week in US and Korean markets, plus true stories from history and science. Free.</p>
    </div>
    <div class="sub-box">
    %s
    </div>
  </div>
</aside>""" % subscribe_form("sub-email")


def korea_based(text):
    """Keep About wording Korea-based until the WordPress source is updated."""
    return (text or "").replace("Seoul-based", "Korea-based").replace("Seoul based", "Korea-based")


def rewrite_subscribe_hrefs(text):
    """Point in-site copy at /subscribe/ and /articles/ instead of legacy WordPress URLs."""
    text = (text or "").replace(WP_SUBSCRIBE, "/subscribe/")
    text = text.replace('<a href="/subscribe/" target="_blank" rel="noopener">', '<a href="/subscribe/">')
    text = text.replace('https://ryzm9.wordpress.com/research/', '/articles/')
    text = text.replace('<a href="/articles/" target="_blank" rel="noopener">', '<a href="/articles/">')
    return text


def rewrite_cat_query_hrefs(text):
    """Point leftover /articles/?cat=Name links at the static /articles/<slug>/ pages."""
    def repl(m):
        slug = cat_slug(html.unescape(m.group(1)))
        if not slug or slug == "all":
            return 'href="/articles/"'
        return 'href="%s"' % cat_href(slug)
    return re.sub(r'href="/articles/\?cat=([^"&#]+)"', repl, text or "")



def ensure_favicon_links(html):
    """Point rel=icon and apple-touch-icon at the R mark on every page."""
    if not html:
        return html
    new = (
        '<link rel="icon" type="image/png" sizes="32x32" href="/assets/img/ryzm-mark-32.png">\n'
        '<link rel="icon" type="image/png" href="/assets/img/ryzm-mark.png">\n'
        '<link rel="apple-touch-icon" href="/assets/img/ryzm-mark.png">'
    )
    updated, n = re.subn(
        r'<link rel="icon" type="image/svg\+xml" href="/favicon\.svg">\s*'
        r'<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32\.png">\s*'
        r'<link rel="apple-touch-icon" href="/apple-touch-icon\.png">',
        new,
        html,
        count=1,
    )
    if n:
        return updated
    if 'href="/assets/img/ryzm-mark-32.png"' in html:
        return html
    if 'href="/favicon.svg"' in html:
        return html.replace(
            '<link rel="icon" type="image/svg+xml" href="/favicon.svg">',
            new,
            1)
    return html.replace(
        '<link rel="alternate" type="text/markdown"',
        new + '\n<link rel="alternate" type="text/markdown"',
        1)


def update_home_chrome(path=None):
    """Keep the hand-written home page in sync: PNG share card, icons, and category URLs."""
    path = path or os.path.join(ROOT, "index.html")
    with open(path, encoding="utf-8") as f:
        s = f.read()
    s2 = s
    s2 = re.sub(
        r'(property="og:image" content="https://ryzm\.app)/og-image\.svg"',
        r'\1/og-image.png"', s2)
    s2 = re.sub(
        r'(name="twitter:image" content="https://ryzm\.app)/og-image\.svg"',
        r'\1/og-image.png"', s2)
    s2 = ensure_favicon_links(s2)
    s2 = rewrite_cat_query_hrefs(s2)
    s2 = s2.replace("/articles/?cat=frameworks", "/articles/frameworks/")
    s2 = s2.replace("RYZM · Frameworks for Markets", "RYZM: US Rates, Dollar Funding and Korea Markets")
    if 'name="twitter:title"' not in s2:
        s2 = s2.replace(
            '<meta name="twitter:image" content="https://ryzm.app/og-image.png">',
            '<meta name="twitter:image" content="https://ryzm.app/og-image.png">\n'
            '<meta name="twitter:title" content="RYZM: US Rates, Dollar Funding and Korea Markets">',
            1)
    old_h1 = ('  <h1>RYZM maps how US rates, dollar funding and FX move into Korean markets.'
              '<br><em>Frameworks, not forecasts.</em></h1>')
    new_h1 = ('  <h1>Frameworks for markets<br><em>Not forecasts</em></h1>\n'
              '  <p class="intro-lead">RYZM maps how US rates, dollar funding and FX move into Korean markets. Frameworks, not forecasts.</p>')
    s2 = s2.replace(old_h1, new_h1)
    if s2 != s:
        with open(path, encoding="utf-8") as f_now:
            if f_now.read() == s:
                return write_index_html(path, s2)
    return False


def page(title, desc, canonical, og_type, extra_meta, ld, body,
         og_image=None, breadcrumb=None):
    meta_desc = clip_desc(desc, 155)
    tabs = site_chrome.tabs_for(canonical) if og_type == "website" else ""
    if tabs:
        body = re.sub(r'<div class="page-head">\n    <div class="section-title">[^<]*</div>',
                      lambda _m: '<div class="page-head">\n    ' + tabs, body, count=1)
    if og_image:
        og_tags = (
            '<meta property="og:image" content="%s">\n'
            '<meta property="og:image:width" content="1200">\n'
            '<meta property="og:image:height" content="630">\n'
            '<meta name="twitter:image" content="%s">\n' % (og_image, og_image)
        )
    else:
        og_tags = OG_TAGS
    bc_block = (
        '\n<script type="application/ld+json">\n%s\n</script>' % breadcrumb
        if breadcrumb
        else ""
    )
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{canonical}">
<meta name="robots" content="index, follow, max-snippet:-1">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="RYZM">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{canonical}">
{og_tags}{extra_meta}<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{desc}">
{favicons}
<meta name="theme-color" content="#f6f2ec" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#12100e" media="(prefers-color-scheme: dark)">
<link rel="alternate" type="text/markdown" title="llms.txt" href="/llms.txt">
<script type="application/ld+json">
{ld}
</script>{bc_block}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@400;500;700&family=Instrument+Serif:ital@0;1&display=swap" rel="stylesheet">
<style>{css}
  /* ---------- design pass 2 (2026-11-24) ---------- */
  .b-time, .cal-time, .card-meta .time, .ticker-inner {{ font-family: var(--mono); letter-spacing: 0; }}
  .prose {{ letter-spacing: 0; }}
  @media (max-width: 900px) {{
    nav {{
      -webkit-mask-image: linear-gradient(90deg, #000 80%, transparent);
      mask-image: linear-gradient(90deg, #000 80%, transparent);
    }}
  }}
</style>
<link rel="stylesheet" href="/assets/css/palette.css">
<link rel="stylesheet" href="/assets/css/thumbs.css">
<script defer src="/assets/js/rail.js"></script>
<script>window.va = window.va || function () {{ (window.vaq = window.vaq || []).push(arguments); }};</script>
<script defer src="/_vercel/insights/script.js"></script>
</head>
<body>

{header}

{body}

{footer}
</body>
</html>
""".format(title=esc(title), desc=esc(meta_desc), canonical=canonical, og_type=og_type,
           extra_meta=extra_meta, favicons=FAVICON_LINKS, og_tags=og_tags, ld=ld, bc_block=bc_block, css=CSS,
           header=site_chrome.header(site_chrome.section_for(canonical)),
           body=body, footer=FOOTER)


ORG = {"@type": "Organization", "@id": SITE + "/#org", "name": "RYZM", "url": SITE + "/",
       "logo": {"@type": "ImageObject", "url": SITE + "/apple-touch-icon.png"},
       "sameAs": ["https://bsky.app/profile/ryzm.app", "https://ryzm6121.substack.com/", "https://www.youtube.com/@ryzm_6121", "https://www.instagram.com/ryzm_6121/"]}


def fix_wp_link_text(body):
    """In-site links whose visible text is still the old WordPress URL show the ryzm.app URL instead."""
    return re.sub(r'(<a href="(/[^"]*)">)https?://%s/[^<]*(</a>)' % re.escape(WP_SITE),
                  lambda m: m.group(1) + SITE + m.group(2) + m.group(3), body)


def render_related(rel):
    if not rel:
        return ""
    rows = []
    for b in rel:
        rows.append("""    <a class="rel-item" href="{path}">
      <div class="meta"><span class="cat-label">{cat}</span><span class="dot"></span><time datetime="{iso}">{date}</time></div>
      <h3>{title}</h3>
    </a>""".format(path=b["path"], cat=esc(b["category"]), iso=b["date"], date=fmt_date(b["date"]),
                   title=esc(b["title"])))
    return """
  <aside class="related" aria-label="Related articles">
    <div class="section-title">Related articles</div>
%s
  </aside>""" % "\n".join(rows)


def render_tools_strip():
    return """
  <aside class="related" aria-label="Live RYZM tools">
    <div class="section-title">Read it on the live tools</div>
    <a class="rel-item" href="/regime-dial/">
      <div class="meta"><span class="cat-label">Live tool</span></div>
      <h3>RYZM Regime Dial: US rate pressure vs dollar liquidity</h3>
    </a>
    <a class="rel-item" href="/priced-in-map/">
      <div class="meta"><span class="cat-label">Live tool</span></div>
      <h3>RYZM Priced-In Bubble Map: cross-market crowding and tension</h3>
    </a>
    <a class="rel-item" href="/regime/">
      <div class="meta"><span class="cat-label">Public archive</span></div>
      <h3>Regime Ledger: every published dial reading</h3>
    </a>
  </aside>"""


def render_article(a, back_href="/articles/", back_short="All articles", back_long="Back to Articles",
                   notes=False, related=None):
    url = SITE + a["path"]
    if not notes and close_kind(a):
        back_href, back_short, back_long = "/closes/", "All closes", "Back to Market Closes"
    elif not notes and "Frameworks" in (a.get("categories") or []):
        back_href, back_short, back_long = "/articles/frameworks/", "All frameworks", "Back to Frameworks"
    ld_obj = {
        "@context": "https://schema.org",
        "@type": "Article",
        "@id": url + "#article",
        "headline": a["title"][:110],
        "description": clip_desc(a["desc"], 155),
        "url": url,
        "mainEntityOfPage": url,
        "datePublished": a["date"],
        "dateModified": a["modified"],
        "inLanguage": "en-US",
        "articleSection": a["type"],
        "keywords": a["tags"],
        "author": ORG,
        "publisher": ORG,
    }
    if "Frameworks" in (a.get("categories") or []):
        ld_obj["genre"] = "Framework Note"
        ld_obj["about"] = [{"@type": "Thing", "name": c} for c in a.get("categories") or [] if c != "Frameworks"]
    ld_obj["isAccessibleForFree"] = True
    og_image = None
    if a.get("image"):
        img = a["image"]
        og_image = img if img.startswith("http") else (SITE + img)
    ld_obj["image"] = og_image or (SITE + "/og-image.png")
    ld = jsonld(ld_obj)
    if notes:
        bc_items = [("Home", SITE + "/"), ("Daily Briefs", SITE + "/notes/"), (a["title"], url)]
    else:
        bc_items = [("Home", SITE + "/"), ("Articles", SITE + "/articles/")]
        if a.get("category"):
            bc_items.append((a["category"], SITE + cat_href(a["category"])))
        bc_items.append((a["title"], url))
    bc = breadcrumb_ld(bc_items)
    extra = ('<meta property="article:published_time" content="%s">\n'
             '<meta property="article:modified_time" content="%s">\n' % (a["date"], a["modified"]))
    words = len(plain(a["html"]).split())
    body = """<main>
  <div class="article-wrap">
  <a class="back" href="{back_href}">&larr; {back_short}</a>
  <article>
    <div class="article-head">
      <div class="meta"><span class="tag">{type}</span>{cat}<time datetime="{date}">{date_h}</time><span class="dot"></span><span>{mins} min read</span></div>
      <h1 class="title">{title}</h1>
    </div>
    <div class="prose">
{content}
    </div>
  </article>
{discussion}
  </div>{related}{tools}
  {subscribe}
  <div class="origin">
    <a href="{back_href}">&larr; {back_long}</a>
  </div>
</main>""".format(date=a["date"], date_h=fmt_date(a["date"]), type=esc(a["type"]),
                  mins=max(1, round(words / 230)), back_href=back_href, back_short=back_short,
                  back_long=back_long,
                  title=esc(a["title"]), content=fix_wp_link_text(a["html"]),
                  cat=('<a class="cat-label" href="%s">%s</a>' % (cat_href(a["category"]), esc(a["category"]))
                       if a.get("category") and a["category"].rstrip("s") != a["type"] else ""),
                  related=render_related(related), tools=render_tools_strip(), subscribe=SUBSCRIBE,
                  discussion=discussion_block(a.get("slug") or "", a.get("type") or ""))
    return page("%s · RYZM" % a["title"], a["desc"], url, "article", extra, ld, body,
                og_image=og_image, breadcrumb=bc)


def render_brief(a, related=None):
    return render_article(a, back_href="/notes/", back_short="All daily briefs",
                          back_long="Back to the Daily Briefs archive", notes=True, related=related)


def brief_related(briefs, a, n=3):
    ordered = sorted(briefs, key=lambda b: (b["date"], b["slug"]), reverse=True)
    picks = []

    def add(b):
        if b["slug"] != a["slug"] and all(x["slug"] != b["slug"] for x in picks):
            picks.append(b)

    idx = next((i for i, b in enumerate(ordered) if b["slug"] == a["slug"]), None)
    if idx is not None and len(ordered) >= 2:
        add(ordered[(idx + 1) % len(ordered)])
        add(ordered[(idx - 1) % len(ordered)])
    for b in ordered:
        if len(picks) >= n:
            break
        add(b)
    return [{"path": b["path"], "category": b.get("type") or "Daily Brief",
             "date": b["date"], "title": b["title"]} for b in picks[:n]]


def short_brief_title(title):
    """List-card title without the series prefix and trailing date already shown in the meta row."""
    t = re.sub(r"^RYZM (Daily|Weekend) Brief\s*\|\s*", "", title or "")
    t = re.sub(r"\s*\|\s*(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}$", "", t)
    return t or title


def render_notes_index(briefs):
    url = SITE + "/notes/"
    desc = "Archive of RYZM Daily Briefs, Nov 1 to Nov 27, 2026: dated, sourced morning notes on rates, funding, FX, and Korea."
    rows, month = [], None
    for a in briefs:
        m = datetime.fromisoformat(a["date"]).strftime("%B %Y")
        if m != month:
            rows.append('    <div class="month">%s</div>' % m)
            month = m
        rows.append("""    <a class="item" href="{path}">
      <div class="meta"><time datetime="{iso}">{date}</time><span class="tag">{type}</span></div>
      <h2>{title}</h2>
      <p>{desc}</p>
    </a>""".format(path=a["path"], iso=a["date"], date=fmt_date(a["date"]), type=esc(a["type"]),
                   title=esc(short_brief_title(a["title"])), desc=esc(a["desc"])))
    ld = jsonld({
        "@context": "https://schema.org", "@type": "CollectionPage", "@id": url, "url": url,
        "name": "RYZM Daily Briefs archive", "description": desc, "inLanguage": "en-US",
        "isPartOf": {"@id": SITE + "/#website"}, "publisher": ORG,
        "dateModified": max(a["modified"] for a in briefs) if briefs else None,
        "mainEntity": {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "url": SITE + a["path"], "name": a["title"]}
            for i, a in enumerate(briefs)]},
    })
    body = """<main>
  <div class="page-head">
    <div class="section-title">Notes</div>
    <h1 class="page-title">Daily Briefs archive</h1>
    <p class="page-lead">Morning notes from Nov 1 to Nov 27, 2026. Newer work is in <a href="/briefs/">Korea Bridge</a> and <a href="/closes/">Market Closes</a>.</p>
    <div class="page-count">%d briefs</div>
  </div>
  <div class="list">
%s
  </div>
</main>""" % (len(briefs), "\n".join(rows))
    bc = breadcrumb_ld([("Home", SITE + "/"), ("Daily Briefs archive", url)])
    return page("Daily Briefs archive · RYZM", desc, url, "website", "", ld, body, breadcrumb=bc)


def render_about(pg, url_map):
    url = SITE + "/about/"
    title = korea_based(plain(pg["title"]))
    content = pg["content"] if pg.get("ready") else sanitize(pg["content"], url_map)
    content = re.sub(r"^\s*<h2>\s*%s\s*</h2>\s*" % re.escape(esc(title)), "", content)
    content = rewrite_subscribe_hrefs(korea_based(content))
    desc = "Frameworks, not forecasts. Korea as the early signal. RYZM explains how US rates, dollar funding and FX move through global markets."
    ld = jsonld({
        "@context": "https://schema.org", "@type": "AboutPage", "@id": url, "url": url,
        "name": title, "description": desc, "inLanguage": "en-US",
        "datePublished": pg["date"], "dateModified": pg["modified"],
        "isPartOf": {"@id": SITE + "/#website"}, "about": ORG, "publisher": ORG,
    })
    # Keep the original editorial text in its own article for offline rebuilds
    # and build_llms_full. The reader guide must never become its own source.
    form = subscribe_form("sub-email", button=site_chrome.SUBSCRIBE,
                          note="A Monday note on US and Korean markets, plus true stories from history and science. We email each one via Substack as we publish it. Unsubscribe anytime.")
    body = """<main>
<link rel="stylesheet" href="/assets/css/dispatch.css">
<div class="dispatch about-guide">
  <div class="dispatch-head">
    <div>
      <p class="dispatch-kicker">ABOUT RYZM</p>
      <h1 class="title">Frameworks, not forecasts. <em>Korea as the early signal.</em></h1>
      <p class="dispatch-lead">RYZM is an independent, Korea-based research publication. We track what US rates, dollar funding and FX markets already price in, how those flows reach Korea and which data could change the picture.</p>
    </div>
    <section class="dispatch-box">
      <h2>Get RYZM by email</h2>
      {form}
    </section>
  </div>
  <section class="about-ryzm" id="meet-ryzm">
    <h2>Meet RYZM</h2>
    <p>RYZM is an illustrated character, not a real person. She is the voice of this publication: a Korean unni (언니, an older sister) who explains how rates, dollar funding and FX move through markets, with Korea as the early signal. She makes no forecasts and has no trading résumé to sell you. Judge her by the sources and the record on this site.</p>
    <p><strong>Who is speaking.</strong> "I" is RYZM, in the RYZM view under a headline. "We" is the publication: sources, methods and corrections. "She" is how the site describes the character.</p>
    <img class="ryzm-art" src="/assets/img/brand/ryzm-evening.webp" width="1200" height="675" loading="lazy" decoding="async" alt="RYZM, an illustrated character, looks out at the Han River and Namsan in Seoul at dusk">
  </section>
  <h2>Three ways to use RYZM</h2>
  <ol class="dispatch-cards">
    <li><h3>Check the posture</h3><p>See where cross-asset risk and dollar liquidity sit today.</p><a href="/regime-dial/">Open Regime Dial</a></li>
    <li><h3>Spot crowded assumptions</h3><p>Check which market expectations are already reflected in prices.</p><a href="/priced-in-map/">Open Priced-In Map</a></li>
    <li><h3>Read the transmission</h3><p>Follow the links between US funding, the won and Korean companies.</p><a href="/briefs/">Read Briefs</a></li>
  </ol>
  <h2>Editorial standards</h2>
  <p>We separate market data from our interpretation, cite sources and flag uncertainty. We do not issue price targets or investment advice.</p>
  <details class="dispatch-background">
    <summary>More about our research</summary>
  <article>
    <div class="prose">
{content}
    </div>
  </article>
  </details>
</div>
</main>""".format(content=content, form=form)
    return page("%s · RYZM" % title, desc, url, "website", "", ld, body)


# Client-side search + category filter for /articles/. Vanilla JS, no libraries.
# Without JS the tools stay hidden and every article is listed.
LIBRARY_JS = r"""(function(){
  var tools=document.getElementById('lib-tools'),q=document.getElementById('lib-q');
  if(!tools||!q||!document.querySelectorAll)return;
  var list=document.getElementById('lib-list'),empty=document.getElementById('lib-empty'),count=document.getElementById('lib-count');
  var kids=[].slice.call(list.children);
  var total=list.querySelectorAll('.item').length;
  var params={};(location.search||'').replace(/^\?/,'').split('&').forEach(function(kv){if(!kv)return;var i=kv.indexOf('=');var k=i<0?kv:kv.slice(0,i);try{params[k]=decodeURIComponent((i<0?'':kv.slice(i+1)).replace(/\+/g,' '));}catch(e){}});
  if(params.cat){
    var want=String(params.cat).toLowerCase();
    var dest=(want==='all'||!want)?'/articles/':'/articles/'+want+'/';
    var here=location.pathname.replace(/\/?$/,'/');
    if(here!==dest){location.replace(dest+(params.q?('?q='+encodeURIComponent(params.q)):''));return;}
  }
  function norm(v){return (v||'').toLowerCase().replace(/\u2019/g,"'").replace(/\s+/g,' ').trim();}
  function apply(push){
    var words=norm(q.value).split(' ').filter(Boolean),shown=0,month=null,monthShown=0;
    function closeMonth(){if(month)month.hidden=monthShown===0;}
    kids.forEach(function(el){
      if(el.classList.contains('month')){closeMonth();month=el;monthShown=0;return;}
      var hay=el.getAttribute('data-search')||'';
      var ok=words.every(function(w){return hay.indexOf(w)!==-1;});
      el.hidden=!ok;if(ok){shown++;monthShown++;}
    });
    closeMonth();
    empty.hidden=shown!==0;
    count.textContent=(shown===total?total+' articles':shown+' of '+total+' articles');
    if(push&&window.history&&history.replaceState){
      var ps=[];if(q.value.trim())ps.push('q='+encodeURIComponent(q.value.trim()));
      history.replaceState(null,'',location.pathname+(ps.length?'?'+ps.join('&'):''));
    }
  }
  if(params.q)q.value=params.q;
  q.addEventListener('input',function(){apply(true);});
  tools.hidden=false;
  apply(false);
})();"""


def render_pills(all_arts, current="All"):
    """Category pills as real links. Counts come from the full library."""
    counts = {c: sum(1 for a in all_arts if c in a["categories"]) for c in CATEGORY_ORDER}

    def pill(label, href, n, active):
        pressed = "true" if active else "false"
        current_attr = ' aria-current="page"' if active else ""
        return ('<a class="pill" href="%s" data-cat="%s"%s>%s <span class="n">%d</span></a>'
                % (href, esc(label), current_attr, esc(label), n))

    pills = [pill("All", "/articles/", len(all_arts), current == "All")]
    pills += [pill(c, cat_href(c), counts[c], current == c)
              for c in CATEGORY_ORDER if counts[c]]
    return pills


def render_index(arts, category=None, all_arts=None):
    """Library index, or a static /articles/<category>/ page listing only that category."""
    all_arts = all_arts if all_arts is not None else arts
    listed = [a for a in arts if (not category or category in a.get("categories", []))]
    if category:
        url = SITE + cat_href(category)
        name = "%s · RYZM" % category
        desc = CATEGORY_DESCRIPTIONS.get(
            category, "RYZM articles in %s." % category)
        title_h = category
        lead = {
            "Frameworks": "Reading frameworks, not forecasts. Full text on RYZM.",
            "Rates": "US rates, Treasuries, and the curve. Full text on RYZM.",
            "Funding": "Dollar funding, SOFR, reserves, and liquidity plumbing. Full text on RYZM.",
            "FX": "The dollar, the won, and FX hedging. Full text on RYZM.",
            "Korea": "Korean markets and the path from US rates and funding. Full text on RYZM.",
            "Credit": "Credit, spreads, and related market structure. Full text on RYZM.",
            "Equities": "Equity strategy and sell-side outlooks, summarized with attribution. Full text on RYZM.",
        }.get(category, "Research summaries, framework notes, and market closes. Full text on RYZM.")
        ld_name = "RYZM %s" % category
    else:
        url = SITE + "/articles/"
        name = "Articles · RYZM"
        desc = ("RYZM articles: research summaries, framework notes, and Korea and US market closes "
                "on rates, funding, FX, and Korea.")
        title_h = "Articles"
        lead = "Research summaries, framework notes, and market closes. Full text on RYZM."
        ld_name = "RYZM Articles"
    rows, month = [], None
    for a in listed:
        m = datetime.fromisoformat(a["date"]).strftime("%B %Y")
        if m != month:
            rows.append('    <div class="month">%s</div>' % m)
            month = m
        search = " ".join([a["title"], a["desc"], a["type"]] + a["categories"]).lower()
        search = re.sub(r"\s+", " ", search.replace("\u2019", "'"))
        rows.append("""    <a class="item" href="{path}" data-cat="{cats}" data-search="{search}">
      <div class="meta"><time datetime="{iso}">{date}</time>{cat}<span class="tag">{type}</span></div>
      <h2>{title}</h2>
      <p>{desc}</p>
    </a>""".format(path=a["path"], iso=a["date"], date=fmt_date(a["date"]), type=esc(a["type"]),
                   cats=esc(" ".join(a["categories"])), search=esc(search),
                   cat="" if a["category"].rstrip("s") == a["type"] else '<span class="cat-label">%s</span>' % esc(a["category"]),
                   title=esc(a["title"]), desc=esc(a["desc"])))
    items = "\n".join(rows)
    pills = render_pills(all_arts, current=category or "All")
    ld = jsonld({
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": url,
        "url": url,
        "name": ld_name,
        "description": desc,
        "inLanguage": "en-US",
        "isPartOf": {"@id": SITE + "/#website"},
        "publisher": ORG,
        "dateModified": max(a["modified"] for a in listed) if listed else None,
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(listed),
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "url": SITE + a["path"], "name": a["title"]}
                for i, a in enumerate(listed)],
        },
    })
    body = """<main>
  <div class="page-head">
    <div class="section-title">Library</div>
    <h1 class="page-title">%s</h1>
    <p class="page-lead">%s</p>
    <div class="page-count" id="lib-count" aria-live="polite">%d articles</div>
  </div>
  <div class="lib-tools" id="lib-tools" hidden>
    <div class="lib-search" role="search">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></svg>
      <input type="search" id="lib-q" placeholder="Search titles and summaries" aria-label="Search articles" autocomplete="off" spellcheck="false">
    </div>
    <div class="lib-pills" role="group" aria-label="Filter by category">
      %s
    </div>
  </div>
  <div class="list" id="lib-list">
%s
  </div>
  <p class="lib-empty" id="lib-empty" hidden>No articles match. Try another word or category.</p>
</main>
<script>
%s
</script>""" % (esc(title_h), esc(lead), len(listed), "\n      ".join(pills), items, LIBRARY_JS)
    bc_items = [("Home", SITE + "/"), ("Articles", SITE + "/articles/")]
    if category:
        bc_items.append((category, url))
    return page(name, desc, url, "website", "", ld, body, breadcrumb=breadcrumb_ld(bc_items))


# ---------------------------------------------------------------- site files
def patch_links(text, url_map, is_html):
    """Point links to WordPress posts that have in-site pages at /articles/<slug>/."""
    def wp_to_site(m):
        u = m.group(0)
        p = url_map.get(norm_url(u))
        return SITE + p if p else u
    if is_html:
        def fix_a(m):
            tag = m.group(0)
            hm = re.search(r'href="([^"]+)"', tag)
            if not hm:
                return tag
            p = url_map.get(norm_url(hm.group(1)))
            if not p:
                return tag
            tag = tag.replace(hm.group(0), 'href="%s"' % p)
            tag = re.sub(r'\s+target="_blank"', "", tag)
            tag = re.sub(r'\s+rel="noopener"', "", tag)
            return tag
        text = re.sub(r"<a\s[^>]*>", fix_a, text)
    # remaining absolute URLs (JSON-LD, markdown)
    return re.sub(r"https?://%s/[^\s\"')<>\]]+" % re.escape(WP_SITE), wp_to_site, text)


KST_TIME = re.compile(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{1,2}):(\d{2}) KST")


def _kst_key(block, now):
    """Sort key from the first 'Mon D, HH:MM KST' in a card. Year is inferred (cards are recent)."""
    m = KST_TIME.search(block)
    if not m:
        return datetime.min
    mon = datetime.strptime(m.group(1), "%b").month
    year = now.year - 1 if mon > now.month + 1 else now.year
    return datetime(year, mon, int(m.group(2)), int(m.group(3)), int(m.group(4)))


# Gemini / Apps Script owns these two live regions of the home page.
# This generator must never rewrite them.
BREAKING_LIST_RE = re.compile(r'<ul class="breaking-list">.*?</ul>', re.S)
FEED_DIV_RE = re.compile(r'<div class="feed">.*?\n      </div>', re.S)


def snapshot_live_index_sections(html_text):
    """Return the exact ul.breaking-list and div.feed strings, or None if absent."""
    br = BREAKING_LIST_RE.search(html_text or "")
    fe = FEED_DIV_RE.search(html_text or "")
    return (br.group(0) if br else None, fe.group(0) if fe else None)


def restore_live_index_sections(html_text, snap):
    """Put saved Breaking and Feed blocks back, leaving every other byte as in html_text."""
    breaking, feed = snap
    if breaking is not None:
        html_text, n = BREAKING_LIST_RE.subn(lambda _m: breaking, html_text, count=1)
        if n != 1:
            raise SystemExit("index.html is missing ul.breaking-list; refusing to write")
    if feed is not None:
        html_text, n = FEED_DIV_RE.subn(lambda _m: feed, html_text, count=1)
        if n != 1:
            raise SystemExit("index.html is missing div.feed; refusing to write")
    return html_text


def write_index_html(path, new_html):
    """Write index.html but keep ul.breaking-list and div.feed byte-for-byte from disk."""
    with open(path, encoding="utf-8") as f:
        current = f.read()
    new_html = restore_live_index_sections(new_html, snapshot_live_index_sections(current))
    if new_html != current:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_html)
        return True
    return False


def sort_home_cards(path=None):
    """No-op. Breaking (ul.breaking-list) and Feed (div.feed) are committed by
    Gemini via Apps Script. This generator must not edit those sections."""
    return False


def update_index_html(url_map):
    path = os.path.join(ROOT, "index.html")
    with open(path, encoding="utf-8") as f:
        s = f.read()
    s2 = patch_links(s, url_map, True)
    s2 = s2.replace('<a href="https://ryzm9.wordpress.com/about-2/" target="_blank" rel="noopener">About</a>',
                    '<a href="/about/">About</a>')
    s2 = rewrite_cat_query_hrefs(s2)
    if s2 != s:
        write_index_html(path, s2)
    update_home_chrome(path)


def update_llms(arts, url_map):
    path = os.path.join(ROOT, "llms.txt")
    with open(path, encoding="utf-8") as f:
        s = f.read()
    s = patch_links(s, url_map, False)
    s = re.sub(r"^- .*ryzm9\.wordpress\.com.*\n?", "", s, flags=re.M)
    s = re.sub(r"^- Subscribe \(.*\n?", "", s, flags=re.M)  # its wording follows what the email carries
    for line, after in (("- Regime Dial (live macro regime tool): %s/regime-dial/" % SITE, "- Home: "),
                        ("- Priced-In Bubble Map (cross-market tension tool): %s/priced-in-map/" % SITE, "- Regime Dial (live macro regime tool): "),
                        ("- PRICED IN (ebook): %s/book/priced-in/" % SITE, "- Priced-In Bubble Map (cross-market tension tool): "),
                        ("- About: %s/about/" % SITE, "- Articles (full text on this site): "),
                        ("- Daily briefs (full text on this site): %s/notes/" % SITE, "- About: "),
                        ("- Korea Bridge briefs (full text on this site): %s/briefs/" % SITE, "- Daily briefs (full text on this site): "),
                        ("- Regime Ledger (public readings and JSON): %s/regime/" % SITE, "- Daily briefs (full text on this site): "),
                        ("- Subscribe (free emails via Substack: a Monday market note and true stories): %s/subscribe/" % SITE, "- Regime Ledger (public readings and JSON): ")):
        if line not in s:
            s = re.sub(r"^(%s.*)$" % re.escape(after), lambda m: m.group(1) + "\n" + line, s, count=1, flags=re.M)
    lines = ["## Articles", "",
             "Full text on ryzm.app. Index: %s/articles/" % SITE, ""]
    for a in arts:
        lines.append("- [%s](%s%s) (%s, %s): %s" % (a["title"], SITE, a["path"],
                                                    fmt_date(a["date"]), a["type"], a["desc"]))
    block = "\n".join(lines) + "\n\n"
    if re.search(r"^## Articles\b", s, re.M):
        s = re.sub(r"^## Articles\b.*?(?=^## |\Z)", lambda m: block, s, count=1, flags=re.M | re.S)
    else:
        s = s.rstrip("\n") + "\n\n" + block
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(s.rstrip("\n") + "\n")


def write_section(out_dir, manifest, items, render_one, render_list, with_related=False):
    """Write <out_dir>/<slug>/index.html for each item plus <out_dir>/index.html; prune removed slugs."""
    os.makedirs(out_dir, exist_ok=True)
    old = []
    if os.path.exists(manifest):
        with open(manifest, encoding="utf-8") as f:
            old = json.load(f).get("slugs", [])
    new = [a["slug"] for a in items]
    for slug in set(old) - set(new):
        d = os.path.join(out_dir, slug)
        if os.path.isdir(d):
            shutil.rmtree(d)
    for a in items:
        d = os.path.join(out_dir, a["slug"])
        os.makedirs(d, exist_ok=True)
        html_out = render_one(a, related=brief_related(items, a)) if with_related else render_one(a)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(html_out)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_list(items))
    with open(manifest, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"source": API, "slugs": new}, f, indent=1)
        f.write("\n")


def load_korea_briefs():
    """Read /briefs/manifest.json written by scripts/build_briefs.py. Empty if PR-3 has no briefs yet."""
    path = os.path.join(ROOT, "briefs", "manifest.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for it in data.get("items") or []:
        out.append({
            "slug": it.get("slug"),
            "path": it.get("path") or ("/briefs/%s/" % it.get("slug")),
            "title": it.get("title") or "",
            "date": it.get("date") or "",
            "modified": it.get("modified") or it.get("date") or "",
            "desc": it.get("desc") or "",
            "type": "Brief",
            "tags": it.get("tags") or [],
            "categories": ["Korea Bridge"],
        })
    return out


def write_sitemap(arts, briefs=(), about_lastmod=None):
    today = datetime.now().astimezone().strftime("%Y-%m-%d")
    newest = max([a["modified"][:10] for a in arts] + [today])
    urls = [(SITE + "/", today, "daily"), (SITE + "/updates/", today, "daily"),
            (SITE + "/tools/", today, "daily"),
            (SITE + "/tools/korean-stock-weight/", today, None),
            (SITE + "/articles/", newest, "daily")]
    for c in CATEGORY_ORDER:
        if any(c in a.get("categories", []) for a in arts):
            cat_mod = max(a["modified"][:10] for a in arts if c in a.get("categories", []))
            urls.append((SITE + cat_href(c), cat_mod, "weekly"))
    urls += [(SITE + "/closes/", newest, "daily"), (SITE + "/archive/", newest, "daily"),
             (SITE + "/search/", today, None), (SITE + "/membership/", today, None),
             (SITE + "/community-guidelines/", today, None), (SITE + "/privacy/", today, None), (SITE + "/start/", today, None),
             (SITE + "/regime-dial/", today, "daily"), (SITE + "/priced-in-map/", today, "daily"),
             (SITE + "/book/priced-in/", today, None),
             (SITE + "/regime/", today, "daily")]
    urls += [(SITE + "/llms.txt", today, None), (SITE + "/subscribe/", today, None)]
    if about_lastmod:
        urls.append((SITE + "/about/", about_lastmod, None))
    if briefs:
        urls.append((SITE + "/notes/", max(b["modified"][:10] for b in briefs), "daily"))
    korea = load_korea_briefs()
    if korea:
        urls.append((SITE + "/briefs/", max(b["modified"][:10] for b in korea), "daily"))
    urls += [(SITE + a["path"], a["modified"][:10], None) for a in arts]
    urls += [(SITE + b["path"], b["modified"][:10], None) for b in briefs]
    urls += [(SITE + b["path"], b["modified"][:10], None) for b in korea]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lm, cf in urls:
        out.append("  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>%s\n  </url>" % (
            loc, lm, "\n    <changefreq>%s</changefreq>" % cf if cf else ""))
    out.append("</urlset>")
    with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def load_existing(slug, base=OUT):
    """Read the data back out of an already-built article page (for --retemplate)."""
    with open(os.path.join(base, slug, "index.html"), encoding="utf-8") as f:
        s = f.read()
    ld = json.loads(re.search(r'<script type="application/ld\+json">\n(.*?)\n</script>', s, re.S).group(1))
    title = html.unescape(re.search(r'<h1 class="title">(.*?)</h1>', s, re.S).group(1))
    start = s.index('<div class="prose">\n') + len('<div class="prose">\n')
    end = s.index('\n    </div>\n  </article>', start)
    image = None
    img_m = re.search(r'<meta property="og:image" content="([^"]+)"', s)
    if img_m:
        img_url = img_m.group(1)
        if img_url.rstrip("/") != SITE + "/og-image.png":
            image = img_url[len(SITE):] if img_url.startswith(SITE) else img_url
    out = {
        "slug": slug, "path": "/articles/%s/" % slug, "title": title,
        "date": ld["datePublished"], "modified": ld["dateModified"],
        "wp_url": "",
        "type": ld["articleSection"], "desc": ld["description"], "tags": ld.get("keywords") or [],
        "html": s[start:end],
    }
    if image:
        out["image"] = image
    return out


def write_category_pages(arts):
    """Write /articles/<cat>/index.html for each category with articles; prune empty ones."""
    article_slugs = {a["slug"] for a in arts}
    collisions = sorted(article_slugs & set(CATEGORY_SLUGS))
    if collisions:
        raise SystemExit("Category slug collides with an article slug: %s" % ", ".join(collisions))
    for slug, name in CATEGORY_SLUGS.items():
        items = [a for a in arts if name in a.get("categories", [])]
        d = os.path.join(OUT, slug)
        if not items:
            if os.path.isdir(d):
                shutil.rmtree(d)
            continue
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(render_index(items, category=name, all_arts=arts))


def write_manifest(arts):
    """articles/manifest.json: "slugs" (kept for older tools) plus per-article "items" with categories."""
    items = []
    for a in arts:
        item = {"slug": a["slug"], "path": a["path"], "title": a["title"], "date": a["date"],
                "type": a["type"], "category": a["category"], "categories": a["categories"],
                "wp_categories": a.get("wp_cats") or []}
        if a.get("source") == "local":
            item["source"] = "local"
        items.append(item)
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"source": API, "slugs": [a["slug"] for a in arts], "items": items},
                  f, indent=1, ensure_ascii=False)
        f.write("\n")



def featured_articles(arts, n=3):
    """Newest articles, preferring Frameworks or Korea so the home panel stays on-brand."""
    arts = sorted(arts, key=lambda a: a["date"], reverse=True)
    pref, rest = [], []
    for a in arts:
        cats = set(a.get("categories") or [])
        (pref if cats & {"Frameworks", "Korea"} else rest).append(a)
    return (pref + rest)[:n]


def write_rss(arts, briefs):
    """Write /rss.xml and an identical /feed.xml with the 30 newest articles and briefs."""
    items = list(arts) + list(briefs) + load_korea_briefs()
    items.sort(key=lambda a: a["date"], reverse=True)
    items = items[:30]

    def pub(iso):
        d = datetime.fromisoformat(iso)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return email.utils.format_datetime(d)

    def cdata(text):
        return "<![CDATA[%s]]>" % (text or "").replace("]]>", "]]]]><![CDATA[>")

    last = max((a["date"] for a in items), default=datetime.now().isoformat())
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0">',
        "<channel>",
        "<title>RYZM</title>",
        "<link>%s/</link>" % SITE,
        "<description>%s</description>" % esc(
            "Frameworks, not forecasts. Korea as the early signal. RYZM explains how US rates, dollar funding and FX move through global markets."),
        "<language>en-us</language>",
        "<lastBuildDate>%s</lastBuildDate>" % pub(last),
    ]
    for a in items:
        link = SITE + a["path"]
        out += [
            "<item>",
            "<title>%s</title>" % esc(a["title"]),
            "<link>%s</link>" % link,
            "<guid isPermaLink=\"true\">%s</guid>" % link,
            "<pubDate>%s</pubDate>" % pub(a["date"]),
            "<description>%s</description>" % cdata(a.get("desc") or ""),
            "</item>",
        ]
    out += ["</channel>", "</rss>", ""]
    xml = "\n".join(out)
    for name in ("rss.xml", "feed.xml"):
        with open(os.path.join(ROOT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(xml)


def write_subscribe():
    """Subscribe page links to the provider without passing an address in the URL."""
    url = SITE + "/subscribe/"
    title = "Subscribe · RYZM"
    desc = "A Monday note on the week in US and Korean markets, plus true stories from history and science, told from Korea. Free by email via Substack."
    ld = jsonld({
        "@context": "https://schema.org", "@type": "WebPage", "@id": url, "url": url,
        "name": "Subscribe to RYZM", "description": desc, "inLanguage": "en-US",
        "isPartOf": {"@id": SITE + "/#website"}, "publisher": ORG,
    })
    body = """<main>
<link rel="stylesheet" href="/assets/css/dispatch.css">
<div class="dispatch subscribe-page">
  <div class="dispatch-head">
    <div>
      <p class="dispatch-kicker">FREE EMAIL DISPATCH</p>
      <h1 class="page-title">The week in markets, plus true stories from history and science.</h1>
      <p class="dispatch-lead">Markets on Mondays. True stories on other days, traced to the original records and told from Korea.</p>
    </div>
    <div class="dispatch-box sub-page-box">
      <a class="dispatch-subscribe-cta" href="https://ryzm6121.substack.com/subscribe" target="_blank" rel="noopener" data-ryzm-event="newsletter_signup_click">Subscribe free on Substack</a>
      <p class="sub-status">Enter your email on Substack. We email each one as we publish it, a few a week at most. Free, unsubscribe anytime.</p>
    </div>
  </div>
  <img class="ryzm-art ryzm-art-wide" src="/assets/img/brand/ryzm-writing.webp" width="1400" height="646" loading="lazy" decoding="async" alt="RYZM, an illustrated character, writes in a notebook at a cafe table in the evening">
  <h2>What you get by email</h2>
  <p>On Mondays, a short note on the week in US and Korean markets, with charts and the calendar ahead. On other days, one true story at a time, with its sources at the end. <a href="https://ryzm6121.substack.com/p/us-chip-stocks-fell-kospi-rose-december-2026" target="_blank" rel="noopener">Read a Monday market note</a> or <a href="https://ryzm6121.substack.com/p/the-king-who-fell-off-his-horse-and" target="_blank" rel="noopener">read a true story</a> before subscribing.</p>
  <h2>What you read on ryzm.app</h2>
  <p>These stay on the site and are not sent by email. New ones also go to the <a href="/rss.xml">RSS feed</a>.</p>
  <ul class="dispatch-cards">
    <li><h3>Market Closes (US &amp; Korea)</h3><p>End-of-session reads connecting Treasuries, dollar funding and FX moves to Korean stocks and credit.</p><a href="/articles/korea-close-december-11-2026/">Read a Korea Close</a></li>
    <li><h3>Korea Bridge Briefs</h3><p>How dollar liquidity, hedging costs and the global chip cycle affect Korea.</p><a href="/briefs/dollar-liquidity-and-the-won-2026-11-28/">Read a Korea Bridge Brief</a></li>
    <li><h3>Reusable Frameworks</h3><p>Reference guides to bank reserves, repo markets, sovereign credit and currency hedging.</p><a href="/articles/how-dollar-liquidity-drives-asian-markets/">Read a framework</a></li>
  </ul>
  <div class="dispatch-notes">
    <section>
      <h2>What we never send</h2>
      <p>No price targets, trade calls or buy/sell alerts. Never more than a few emails a week.</p>
    </section>
    <section>
      <h2>Free access</h2>
      <dl>
        <dt>Free</dt><dd>Market note and stories by email, <a href="/regime-dial/">Regime Dial</a> and <a href="/priced-in-map/">Priced-In Map</a>.</dd>
      </dl>
    </section>
  </div>
  <h2>Learn to read market reactions</h2>
  <p>Want to build a stronger foundation? <a href="/book/priced-in/" data-ryzm-event="newsletter_to_book_click">Explore PRICED IN and its free preview</a>. The book is optional, and the newsletter is free.</p>
  <div class="dispatch-links"><a href="/briefs/">Korea Bridge briefs</a><a href="/closes/">Market Closes</a><a href="/notes/">Daily Briefs</a><a href="/rss.xml">RSS feed</a></div>
</div>
</main>"""
    out_dir = os.path.join(ROOT, "subscribe")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(page(title, desc, url, "website", "", ld, body))


def update_home_panels(arts, briefs, path=None):
    """Refresh Latest Brief and Featured Research on the home page. Safe to run every build."""
    path = path or os.path.join(ROOT, "index.html")
    with open(path, encoding="utf-8") as f:
        s = f.read()
    if not briefs and not arts:
        return False
    if load_korea_briefs():
        # scripts/build_briefs.py owns this panel once Korea Bridge briefs exist.
        pass
    elif briefs:
        b = sorted(briefs, key=lambda x: x["date"], reverse=True)[0]
        brief_html = """    <!-- home-latest-brief -->
    <article class="home-panel" aria-labelledby="latest-brief-title">
      <div class="section-title" id="latest-brief-title">Latest Brief</div>
      <a class="panel-feature" href="{path}">
        <div class="meta"><time datetime="{iso}">{date}</time></div>
        <h2>{title}</h2>
        <p>{desc}</p>
      </a>
      <a class="panel-more" href="/notes/">All daily briefs</a>
      <a class="panel-more" href="/briefs/">Korea Bridge briefs</a>
    </article>
    <!-- /home-latest-brief -->""".format(
            path=b["path"], iso=b["date"], date=fmt_date(b["date"]),
            title=esc(b["title"]), desc=esc(b.get("desc") or ""))
        s2, n = re.subn(r"    <!-- home-latest-brief -->.*?    <!-- /home-latest-brief -->",
                        brief_html, s, count=1, flags=re.S)
        if n:
            s = s2
    fw_all = sorted([a for a in arts if "Frameworks" in (a.get("categories") or [])],
                    key=lambda a: a["date"], reverse=True)
    fw_top_path = fw_all[0]["path"] if fw_all else None
    if arts:
        rows = []
        # The newest framework already headlines the Explore Frameworks panel; do not repeat it here.
        for a in featured_articles([x for x in arts if x["path"] != fw_top_path], 3):
            rows.append("""      <a class="feat-item" href="{path}">
        <div class="meta"><time datetime="{iso}">{date}</time><span class="cat-label">{cat}</span></div>
        <h3>{title}</h3>
        <p>{desc}</p>
      </a>""".format(path=a["path"], iso=a["date"], date=fmt_date(a["date"]),
                     cat=esc(a.get("category") or a.get("type") or ""),
                     title=esc(a["title"]), desc=esc(a.get("desc") or "")))
        feat_html = """    <!-- home-featured-research -->
    <section class="home-panel" aria-labelledby="featured-research-title">
      <div class="section-title" id="featured-research-title">Featured Research</div>
%s
      <a class="panel-more" href="/articles/">All articles</a>
    </section>
    <!-- /home-featured-research -->""" % "\n".join(rows)
        s2, n = re.subn(r"    <!-- home-featured-research -->.*?    <!-- /home-featured-research -->",
                        feat_html, s, count=1, flags=re.S)
        if n:
            s = s2
    fw = [a for a in arts if "Frameworks" in (a.get("categories") or [])]
    fw.sort(key=lambda a: a["date"], reverse=True)
    if fw:
        a = fw[0]
        fw_html = """    <!-- home-featured-framework -->
      <a class="panel-feature" href="{path}">
        <div class="meta"><time datetime="{iso}">{date}</time><span class="cat-label">Frameworks</span></div>
        <h2>{title}</h2>
        <p>{desc}</p>
      </a>
    <!-- /home-featured-framework -->""".format(
            path=a["path"], iso=a["date"], date=fmt_date(a["date"]),
            title=esc(a["title"]), desc=esc(a.get("desc") or ""))
        s2, n = re.subn(r"    <!-- home-featured-framework -->.*?    <!-- /home-featured-framework -->",
                        fw_html, s, count=1, flags=re.S)
        if n:
            s = s2
    if s != open(path, encoding="utf-8").read():
        return write_index_html(path, s)
    return False


# ---------------------------------------------------------------- local closes
# Daily Korea/US Close posts are written on the box by X Ryzm, not WordPress.
# Ingest a folder with --local-close / --local-closes-dir; persist under
# sources/closes/ so later WordPress-driven runs keep the pages.

# ---------------------------------------------------------------- v2 archives, search, data
# Added 2026-11-27 (v2 redesign): /closes/, /archive/, /search/, /search-index.json,
# /data/frameworks.json. All generated from the same article and brief records.

V2_CSS = """
  /* ---------- v2 shared (2026-11-27) ---------- */
  .prose p, .prose li, .prose a, .prose td { overflow-wrap: anywhere; }
  .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
  nav a.active { color: var(--surface); background: var(--text); font-weight: 600; }
  .footer-v2 { display: grid; grid-template-columns: minmax(0, 1.6fr) repeat(3, minmax(0, 1fr)); gap: 28px 40px; align-items: start; }
  .footer-brand .footer-logo { font-family: var(--serif); font-size: 22px; color: #fffdf9; letter-spacing: -0.01em; margin-bottom: 8px; }
  .footer-brand p { font-size: 13.5px; line-height: 1.6; max-width: 32em; color: var(--ink-band-text); }
  .footer-v2 > div:first-child { font-family: var(--sans); font-size: 13px; color: inherit; }
  .footer-col { display: flex; flex-direction: column; gap: 4px; font-size: 13.5px; }
  .footer-col a { color: var(--ink-band-text); padding: 4px 0; min-height: 32px; display: inline-flex; align-items: center; }
  .footer-col a:hover { color: #fffdf9; }
  .footer-h { font-family: var(--mono); font-size: 11px; letter-spacing: 0.12em; text-transform: uppercase; color: #fffdf9; opacity: 0.7; margin-bottom: 6px; }
  .footer-fine { max-width: var(--wrap); margin: 28px auto 0; padding-top: 18px; border-top: 1px solid rgba(255,255,255,0.08); font-size: 12px; color: var(--ink-band-text); opacity: 0.75; }
  .sub-kicker { font-family: var(--mono); font-size: 11px; letter-spacing: 0.12em; text-transform: uppercase; color: var(--accent-ink); margin-bottom: 8px; }
  .sub-box, .sub-page-box { flex: 1 1 340px; max-width: 460px; }
  .sub-form { display: flex; gap: 8px; flex-wrap: wrap; }
  .sub-form input { flex: 1 1 200px; min-height: 46px; padding: 0 16px; border-radius: 999px; border: 1px solid var(--border-strong); background: var(--bg); color: var(--text); font: inherit; font-size: 15px; }
  .sub-form input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .sub-form button { min-height: 46px; padding: 0 20px; border-radius: 999px; background: var(--accent); color: #fffdf9; font-weight: 600; font-size: 14.5px; }
  .sub-form button:hover { background: var(--accent-ink); }
  .sub-form [disabled] { opacity: 0.55; cursor: not-allowed; }
  .sub-status { font-size: 12.5px; color: var(--text-muted); margin-top: 10px; }
  .sub-page-box { margin: 28px 0 8px; max-width: 560px; }
  .sub-points { list-style: none; margin: 28px 0; display: grid; gap: 12px; max-width: 640px; }
  .sub-points li { padding: 14px 16px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); font-size: 15px; color: var(--text-2); }
  .sub-points strong { color: var(--text); }
  .page-lead.small { font-size: 14.5px; }
  .page-lead a { color: var(--accent-ink); text-decoration: underline; text-underline-offset: 3px; }
  .arch-grid { max-width: 1040px; margin: 0 auto; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
  .arch-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow); padding: 22px 24px 18px; display: flex; flex-direction: column; min-width: 0; }
  .arch-card h2 { font-family: var(--serif); font-size: 26px; font-weight: 500; letter-spacing: -0.02em; }
  .arch-card h2 a:hover { color: var(--accent-ink); }
  .arch-card .arch-count { font-family: var(--mono); font-size: 12px; color: var(--text-muted); margin: 4px 0 10px; }
  .arch-card > p { font-size: 14.5px; color: var(--text-2); margin-bottom: 12px; }
  .arch-card ul { list-style: none; border-top: 1px solid var(--border); margin-bottom: 8px; }
  .arch-card li a { display: block; padding: 10px 0; border-bottom: 1px solid var(--border); font-family: var(--serif); font-size: 16.5px; line-height: 1.3; }
  .arch-card li a:hover { color: var(--accent-ink); }
  .arch-card li time { display: block; font-family: var(--mono); font-size: 11.5px; color: var(--text-muted); margin-bottom: 2px; }
  .arch-card .panel-more { margin-top: auto; }
  .arch-search { max-width: 1040px; margin: -12px auto 24px; }
  .arch-search form { display: flex; gap: 8px; }
  .arch-search input, .search-box input { flex: 1; min-height: 48px; padding: 0 18px; border-radius: 999px; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); font: inherit; font-size: 16px; }
  .arch-search button { min-height: 48px; padding: 0 20px; border-radius: 999px; background: var(--text); color: var(--surface); font-weight: 600; }
  .search-box { max-width: 920px; margin: -12px auto 14px; display: flex; flex-direction: column; gap: 12px; }
  .search-count { font-family: var(--mono); font-size: 12px; color: var(--text-muted); max-width: 920px; margin: 0 auto 8px; }
  .item mark { background: var(--accent-soft); color: inherit; border-radius: 3px; padding: 0 2px; }
  /* discussion placeholder, guidelines, membership */
  .discussion { max-width: 720px; margin: 40px auto 0; padding: 20px 22px; border: 1px solid var(--border-strong); border-radius: 12px; background: var(--surface); }
  .disc-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  .disc-title { font-family: var(--serif); font-size: 22px; font-weight: 500; margin: 0; }
  .disc-badge { font-family: var(--mono); font-size: 10.5px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--accent-ink); border: 1px dashed var(--accent); border-radius: 999px; padding: 3px 9px; }
  .disc-lead, .disc-rule { font-size: 14.5px; line-height: 1.55; color: var(--text-2); margin: 10px 0 0; }
  .disc-cats { margin: 10px 0 0; padding-left: 18px; font-size: 14px; line-height: 1.55; color: var(--text-2); }
  .disc-cats li { margin: 4px 0; }
  .disc-list:empty { display: none; }
  .disc-rule a { color: var(--accent-ink); text-decoration: underline; text-underline-offset: 3px; }
  .tiers { max-width: 880px; margin: 8px auto 0; padding: 0 28px; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
  .tier { border: 1px solid var(--border-strong); border-radius: 12px; background: var(--surface); padding: 20px 22px; display: flex; flex-direction: column; gap: 10px; }
  .tier-pro { border-color: var(--accent); }
  .tier-name { font-family: var(--serif); font-size: 24px; font-weight: 500; }
  .tier-tag { font-family: var(--mono); font-size: 10px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--accent-ink); border: 1px dashed var(--accent); border-radius: 999px; padding: 2px 8px; vertical-align: middle; }
  .tier-price { font-family: var(--mono); font-size: 18px; color: var(--text); }
  .tier-price.soon { font-size: 14px; color: var(--accent-ink); }
  .tier ul { margin: 0; padding-left: 18px; font-size: 14.5px; line-height: 1.6; color: var(--text-2); flex: 1; }
  .tier-cta { align-self: flex-start; min-height: 38px; display: inline-flex; align-items: center; padding: 0 16px; border-radius: 999px; background: var(--text); color: var(--surface); text-decoration: none; font-size: 14px; font-weight: 600; }
  .tier-cta.disabled { background: transparent; color: var(--text-muted); border: 1px dashed var(--border-strong); }
  .tiers-note { max-width: 880px; margin: 14px auto 0; padding: 0 28px; }
  .guide-prose { max-width: 720px; margin: 0 auto; padding: 0 28px; }
  @media (max-width: 900px) {
    .tiers { grid-template-columns: 1fr; }
    .footer-v2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .footer-brand { grid-column: 1 / -1; }
    .arch-grid { grid-template-columns: 1fr; }
  }
"""
CSS = CSS + V2_CSS

CLOSE_SLUG_RE = re.compile(r"^(korea|us)-(market-)?close")


def close_kind(a):
    """'Korea Close', 'US Close', or None, from the slug (covers WordPress and local Closes)."""
    m = CLOSE_SLUG_RE.match(a.get("slug") or "")
    if not m:
        return None
    return "Korea Close" if m.group(1) == "korea" else "US Close"


def content_kind(a):
    if (a.get("path") or "").startswith("/briefs/") or a.get("type") == "Brief":
        return "Brief"
    if a.get("type") == "Daily Brief" or (a.get("path") or "").startswith("/notes/"):
        return "Daily Brief"
    if "Frameworks" in (a.get("categories") or []):
        return "Framework"
    return close_kind(a) or "Article"


def _item_rows(items, kind_attr=False):
    rows, month = [], None
    for a in items:
        m = datetime.fromisoformat(a["date"]).strftime("%B %Y")
        if m != month:
            rows.append('    <div class="month">%s</div>' % m)
            month = m
        kind = content_kind(a)
        rows.append("""    <a class="item" href="{path}"{ka}>
      <div class="meta"><time datetime="{iso}">{date}</time><span class="tag">{kind}</span></div>
      <h2>{title}</h2>
      <p>{desc}</p>
    </a>""".format(path=a["path"], ka=(' data-kind="%s"' % esc(kind)) if kind_attr else "",
                   iso=a["date"], date=fmt_date(a["date"]), kind=esc(kind),
                   title=esc(a["title"]), desc=esc(a.get("desc") or "")))
    return "\n".join(rows)


CLOSES_JS = r"""(function(){
  var pills=[].slice.call(document.querySelectorAll('#close-pills .pill'));
  var list=document.getElementById('close-list');if(!list||!pills.length)return;
  var kids=[].slice.call(list.children),count=document.getElementById('close-count');
  function apply(k){
    var shown=0,month=null,mShown=0;
    function close(){if(month)month.hidden=mShown===0;}
    kids.forEach(function(el){
      if(el.classList.contains('month')){close();month=el;mShown=0;return;}
      var ok=k==='All'||el.getAttribute('data-kind')===k;el.hidden=!ok;if(ok){shown++;mShown++;}
    });close();
    pills.forEach(function(p){p.setAttribute('aria-pressed',p.getAttribute('data-kind')===k?'true':'false');});
    count.textContent=shown+(shown===1?' close':' closes');
  }
  pills.forEach(function(p){p.addEventListener('click',function(){apply(p.getAttribute('data-kind'));
    if(history.replaceState)history.replaceState(null,'',location.pathname+(p.getAttribute('data-kind')==='All'?'':'?kind='+encodeURIComponent(p.getAttribute('data-kind'))));});});
  var m=/[?&]kind=([^&]+)/.exec(location.search);apply(m?decodeURIComponent(m[1].replace(/\+/g,' ')):'All');
})();"""


def render_closes(arts):
    closes = sorted([a for a in arts if close_kind(a)], key=lambda a: a["date"], reverse=True)
    url = SITE + "/closes/"
    desc = "RYZM Market Closes: Korea Close and US Close session recaps, read through rates, funding and FX."
    nk = sum(1 for a in closes if close_kind(a) == "Korea Close")
    nu = len(closes) - nk
    ld = jsonld({
        "@context": "https://schema.org", "@type": "CollectionPage", "@id": url, "url": url,
        "name": "RYZM Market Closes", "description": desc, "inLanguage": "en-US",
        "isPartOf": {"@id": SITE + "/#website"}, "publisher": ORG,
        "mainEntity": {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "url": SITE + a["path"], "name": a["title"]}
            for i, a in enumerate(closes)]},
    })
    body = """<main>
  <div class="page-head">
    <div class="section-title">Market Closes</div>
    <h1 class="page-title">Korea Close and US Close</h1>
    <p class="page-lead">Each session, read through US rates, dollar funding and FX. Dated and sourced.</p>
    <div class="page-count" id="close-count" aria-live="polite">%d closes</div>
  </div>
  <div class="lib-tools">
    <div class="lib-pills" id="close-pills" role="group" aria-label="Filter closes">
      <button type="button" class="pill" data-kind="All" aria-pressed="true">All <span class="n">%d</span></button>
      <button type="button" class="pill" data-kind="Korea Close" aria-pressed="false">Korea Close <span class="n">%d</span></button>
      <button type="button" class="pill" data-kind="US Close" aria-pressed="false">US Close <span class="n">%d</span></button>
    </div>
  </div>
  <div class="list" id="close-list">
%s
  </div>
</main>
<script>
%s
</script>""" % (len(closes), len(closes), nk, nu, _item_rows(closes, kind_attr=True), CLOSES_JS)
    return page("Market Closes · RYZM", desc, url, "website", "", ld, body)


def render_archive(arts, briefs):
    url = SITE + "/archive/"
    desc = "The RYZM archive: framework notes, Korea and US market closes, daily briefs and research articles."
    arts = sorted(arts, key=lambda a: a["date"], reverse=True)
    briefs = sorted(briefs, key=lambda a: a["date"], reverse=True)
    fws = [a for a in arts if "Frameworks" in (a.get("categories") or [])]
    closes = [a for a in arts if close_kind(a)]
    others = [a for a in arts if not close_kind(a) and "Frameworks" not in (a.get("categories") or [])]

    def card(title, href, count_label, lead, items, more):
        lis = "\n".join('        <li><a href="%s"><time datetime="%s">%s</time>%s</a></li>' % (
            a["path"], a["date"], fmt_date(a["date"]), esc(short_brief_title(a["title"])
                                                           if a in briefs else a["title"])) for a in items[:4])
        return """    <section class="arch-card">
      <h2><a href="%s">%s</a></h2>
      <div class="arch-count">%s</div>
      <p>%s</p>
      <ul>
%s
      </ul>
      <a class="panel-more" href="%s">%s</a>
    </section>""" % (href, title, count_label, lead, lis, href, more)

    cats = " · ".join('<a href="%s">%s</a>' % (cat_href(c), c) for c in CATEGORY_ORDER
                      if any(c in a.get("categories", []) for a in arts))
    cards = "\n".join([
        card("Frameworks", "/articles/frameworks/", "%d framework notes" % len(fws),
             "Reusable ways to read rates, funding and FX, and how they reach Korea.", fws, "All framework notes"),
        card("Market Closes", "/closes/", "%d closes (Korea and US)" % len(closes),
             "Session recaps for Seoul and New York, read through the same structure.", closes, "All closes"),
        card("Daily Briefs", "/notes/", "%d briefs" % len(briefs),
             "Dated, sourced morning notes on what changed overnight.", briefs, "All briefs"),
        card("Articles", "/articles/", "%d articles" % len(arts),
             "Research summaries and analysis. By topic: " + cats + ".", others, "All articles"),
    ])
    ld = jsonld({
        "@context": "https://schema.org", "@type": "CollectionPage", "@id": url, "url": url,
        "name": "RYZM Archive", "description": desc, "inLanguage": "en-US",
        "isPartOf": {"@id": SITE + "/#website"}, "publisher": ORG,
        "hasPart": [{"@type": "CollectionPage", "url": SITE + h, "name": n} for h, n in (
            ("/articles/frameworks/", "Frameworks"), ("/closes/", "Market Closes"),
            ("/notes/", "Daily Briefs"), ("/articles/", "Articles"))],
    })
    body = """<main>
  <div class="page-head">
    <div class="section-title">Archive</div>
    <h1 class="page-title">Everything RYZM has published</h1>
    <p class="page-lead">Four shelves: frameworks, market closes, daily briefs and research articles.</p>
  </div>
  <div class="arch-search">
    <form action="/search/" method="get" role="search">
      <label class="sr-only" for="arch-q">Search RYZM</label>
      <input type="search" id="arch-q" name="q" placeholder="Search briefs, closes and frameworks" autocomplete="off">
      <button type="submit">Search</button>
    </form>
  </div>
  <div class="arch-grid">
%s
  </div>
  <!-- ad-slot: archive-footer. Reserved for a future, clearly labeled sponsor unit below the archive only.
       Not active: no ad code, no tracking. Home, briefs and notes carry no ad slots. -->
</main>""" % cards
    return page("Archive · RYZM", desc, url, "website", "", ld, body)


SEARCH_JS = r"""(function(){
  var q=document.getElementById('s-q'),list=document.getElementById('s-list'),count=document.getElementById('s-count');
  var pills=[].slice.call(document.querySelectorAll('#s-pills .pill'));if(!q||!list)return;
  var data=null,kind='All',loading=false;
  function norm(v){return (v||'').toLowerCase().replace(/\u2019/g,"'").replace(/\s+/g,' ').trim();}
  function esc(v){return String(v).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function hl(t,re){
    if(!re)return esc(t);
    // Escape original text once. Never highlight the markup we just inserted.
    return t.split(re).map(function(part,i){return i%2?'<mark>'+esc(part)+'</mark>':esc(part);}).join('');
  }
  function run(){
    if(!data)return;
    var words=Array.from(new Set(norm(q.value).split(' ').filter(Boolean))),out=[];
    var terms=words.filter(function(w){return w.length>1;}).map(function(w){return w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');});
    var re=terms.length?new RegExp('('+terms.join('|')+')','ig'):null;
    data.forEach(function(d){
      if(kind!=='All'&&d.kind!==kind)return;
      var hay=d._h;if(!words.every(function(w){return hay.indexOf(w)!==-1;}))return;
      var sc=0;words.forEach(function(w){if(norm(d.title).indexOf(w)!==-1)sc+=3;if((d.tags||[]).join(' ').toLowerCase().indexOf(w)!==-1)sc+=1;});
      out.push([sc,d]);
    });
    out.sort(function(a,b){return b[0]-a[0]||b[1].date.localeCompare(a[1].date);});
    list.innerHTML=out.slice(0,60).map(function(r){var d=r[1];
      return '<a class="item" href="'+esc(d.url)+'"><div class="meta"><time datetime="'+esc(d.date)+'">'+esc(d.date_label)+'</time><span class="tag">'+esc(d.kind)+'</span></div><h2>'+hl(d.title,re)+'</h2><p>'+hl(d.summary||'',re)+'</p></a>';}).join('');
    count.textContent=(words.length||kind!=='All'?out.length+' result'+(out.length===1?'':'s'):data.length+' items')+(out.length>60?' (showing 60)':'');
    try{if(history.replaceState){var ps=[];if(q.value.trim())ps.push('q='+encodeURIComponent(q.value.trim()));if(kind!=='All')ps.push('type='+encodeURIComponent(kind));history.replaceState(null,'',location.pathname+(ps.length?'?'+ps.join('&'):''));}}catch(e){ /* History may be unavailable. Keep the results. */ }
  }
  function param(n){var m=new RegExp('[?&]'+n+'=([^&]*)').exec(location.search);try{return m?decodeURIComponent(m[1].replace(/\+/g,' ')):'';}catch(e){return '';}}
  pills.forEach(function(p){p.addEventListener('click',function(){kind=p.getAttribute('data-kind');pills.forEach(function(x){x.setAttribute('aria-pressed',x===p?'true':'false');});run();});});
  q.value=param('q');var t=param('type');if(pills.some(function(p){return p.getAttribute('data-kind')===t;})){kind=t;pills.forEach(function(x){x.setAttribute('aria-pressed',x.getAttribute('data-kind')===t?'true':'false');});}
  q.addEventListener('input',run);
  q.form.addEventListener('submit',function(e){
    e.preventDefault();
    if(data)run();else if(!loading)load();
  });
  async function load(){
    loading=true;
    count.textContent='Loading index…';
    var timer;
    try{
      var controller=new AbortController();
      var deadline=new Promise(function(_,reject){
        timer=setTimeout(function(){reject(new Error('Timeout'));controller.abort();},10000);
      });
      var body=fetch('/search-index.json',{signal:controller.signal}).then(function(r){
        if(!r.ok)throw new Error(r.status);
        return r.json();
      });
      var index=await Promise.race([body,deadline]);
      if(!Array.isArray(index.items))throw new Error('Missing items');
      data=index.items.map(function(d){
        if(!d || typeof d.title!=='string' || typeof d.url!=='string' || typeof d.kind!=='string' ||
           typeof d.date!=='string' || (d.summary!=null && typeof d.summary!=='string'))throw new Error('Invalid item');
        d._h=norm([d.title,d.summary,d.kind,(d.tags||[]).join(' '),(d.categories||[]).join(' ')].join(' '));
        return d;
      });
    }catch(e){
      count.textContent='Search index could not load. Try the archive instead.';
      return;
    }finally{clearTimeout(timer);loading=false;}
    run();
  }
  load();
})();"""


def render_search():
    url = SITE + "/search/"
    desc = "Search RYZM daily briefs, market closes, framework notes and articles."
    ld = jsonld({"@context": "https://schema.org", "@type": "SearchResultsPage", "@id": url, "url": url,
                 "name": "Search RYZM", "description": desc, "inLanguage": "en-US",
                 "isPartOf": {"@id": SITE + "/#website"}, "publisher": ORG})
    kinds = ["All", "Framework", "Korea Close", "US Close", "Daily Brief", "Brief", "Article"]
    pills = "\n      ".join('<button type="button" class="pill" data-kind="%s" aria-pressed="%s">%s</button>' % (
        k, "true" if k == "All" else "false", k) for k in kinds)
    body = """<main>
  <div class="page-head">
    <div class="section-title">Search</div>
    <h1 class="page-title">Search RYZM</h1>
    <p class="page-lead">Briefs, closes, frameworks and articles. Runs in your browser from a static index.</p>
  </div>
  <div class="search-box">
    <form action="/search/" method="get" role="search" class="lib-search">
      <label class="sr-only" for="s-q">Search</label>
      <input type="search" id="s-q" name="q" placeholder="Try SOFR, won, BOK, term premium" autocomplete="off" spellcheck="false">
    </form>
    <div class="lib-pills" id="s-pills" role="group" aria-label="Filter by type">
      %s
    </div>
  </div>
  <div class="search-count" id="s-count" aria-live="polite">Search needs JavaScript. You can also browse the <a href="/archive/">archive</a>.</div>
  <div class="list" id="s-list"></div>
</main>
<script>
%s
</script>""" % (pills, SEARCH_JS)
    return page("Search · RYZM", desc, url, "website", "", ld, body)


# ---------------------------------------------------------------- discussion, guidelines, membership
# Added 2026-11-27. Discussion is a placeholder: no backend, no form, no data
# collection. The markup is structured for future moderation: each comment type
# has a category tag (data-category), each comment a status and a report slot.
COMMENT_CATEGORIES = [
    ("path-check", "Transmission-path check", "Does the chain from US rates or dollar funding to Korean markets hold? Show where it breaks."),
    ("data", "Additional data", "A dataset, release or chart that tests the note, with its source and date."),
    ("korea-context", "Korea local context", "Local rules, flows, tax, household or corporate detail the note misses."),
]


# While discussion is closed, pages show nothing about it. Set to True to bring the block back.
DISCUSSION_OPEN = False


def discussion_block(slug, kind=""):
    if not DISCUSSION_OPEN:
        return ""
    cats = "\n".join('          <li data-category="%s"><strong>%s.</strong> %s</li>' % (c, esc(n), esc(d))
                     for c, n, d in COMMENT_CATEGORIES)
    return """  <section class="discussion" id="discussion" aria-labelledby="discussion-title" data-thread="%s" data-status="closed">
    <div class="disc-head">
      <h2 class="disc-title" id="discussion-title">Discussion</h2>
      <span class="disc-badge">Discussion opens soon</span>
    </div>
    <p class="disc-lead">Comments will open under each brief and note. Nothing is collected yet. Three kinds of comment will be welcome:</p>
    <ul class="disc-cats">
%s
    </ul>
    <p class="disc-rule">Forecasts, price targets and stock picks are off topic and may be removed. Read the <a href="/community-guidelines/">community guidelines</a>.</p>
    <div class="disc-list" data-role="comments" aria-live="polite"></div>
    <template id="comment-template">
      <article class="comment" data-comment-id="" data-category="" data-status="visible">
        <header class="comment-meta"><span class="comment-author"></span><span class="comment-cat"></span><time class="comment-time"></time></header>
        <div class="comment-body"></div>
        <button type="button" class="comment-report" data-action="report" disabled>Report</button>
      </article>
    </template>
  </section>""" % (esc(slug), cats)


def _simple_page(sub, title, desc, h1, lead, inner, name):
    url = SITE + "/%s/" % sub
    ld = jsonld({"@context": "https://schema.org", "@type": "WebPage", "@id": url, "url": url,
                 "name": name, "description": desc, "inLanguage": "en-US",
                 "isPartOf": {"@id": SITE + "/#website"}, "publisher": ORG})
    body = """<main>
  <div class="page-head %s-page">
    <div class="section-title">%s</div>
    <h1 class="page-title">%s</h1>
    <p class="page-lead">%s</p>
  </div>
%s
</main>""" % (sub, esc(name), h1, lead, inner)
    d = os.path.join(ROOT, sub)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(page(title, desc, url, "website", "", ld, body))


def write_community_guidelines():
    cats = "\n".join('      <li data-category="%s"><strong>%s.</strong> %s</li>' % (c, esc(n), esc(d))
                     for c, n, d in COMMENT_CATEGORIES)
    inner = """  <div class="prose guide-prose">
    <h2>What discussion is for</h2>
    <p>RYZM publishes frameworks, not forecasts. Discussion sits under each brief and note and stays on three topics:</p>
    <ul>
%s
    </ul>
    <h2>What may be removed</h2>
    <ul>
      <li>Forecasts, price targets, buy or sell calls and stock picks.</li>
      <li>Promotion, referral links, paid groups and signal services.</li>
      <li>Unsourced numbers. Give the source and the date for any figure.</li>
      <li>Personal attacks, harassment and anything unlawful.</li>
    </ul>
    <h2>How moderation will work</h2>
    <p>Each comment carries one of the three topic tags above. Readers will be able to report a comment; reported comments are reviewed against these guidelines and may be hidden or removed. Discussion is not open yet, and nothing is collected until it is.</p>
    <p>Nothing on RYZM or in its discussion is investment advice.</p>
  </div>""" % cats
    _simple_page("community-guidelines", "Community guidelines · RYZM",
                 "How discussion works on RYZM: transmission-path checks, additional data and Korea context. No forecasts or stock picks.",
                 "Community guidelines", "Discussion under RYZM briefs and notes is for testing frameworks, not for calls.",
                 inner, "Community guidelines")


def write_privacy():
    inner = """  <div class="prose guide-prose">
    <h2>How we count visits</h2>
    <p>RYZM uses two services to see which pages are read and where readers come from.</p>
    <ul>
      <li><strong>Vercel Web Analytics.</strong> It counts page views without cookies.</li>
      <li><strong>Google Analytics.</strong> It sets first-party cookies whose names start with <code>_ga</code> and records the pages you open, the page that sent you here, your rough location, and your browser and device type. If you visit from the European Economic Area, the UK or Switzerland, it sets no cookies and only tells Google that a page was opened.</li>
    </ul>
    <p>We use the numbers to decide what to write and what to fix. Google signals and ad personalization are switched off, and RYZM shows no ads. What you type in the site search is removed before a visit is counted.</p>
    <p>Google explains what it does with this data in <a href="https://policies.google.com/technologies/partner-sites" rel="noopener" target="_blank">How Google uses information from sites or apps that use our services</a>. The site also loads its fonts from Google Fonts, so your browser contacts Google even when you are not counted.</p>
    <h2>How to opt out</h2>
    <ul>
      <li><a href="/privacy/?count=off" rel="nofollow">Stop counting this browser</a>. This works for both services on ryzm.app. <a href="/privacy/?count=on" rel="nofollow">Count it again</a> if you change your mind.</li>
      <li>If your browser sends a Global Privacy Control signal, Google Analytics does not load.</li>
      <li>Google also offers a <a href="https://tools.google.com/dlpage/gaoptout" rel="noopener" target="_blank">browser add-on</a> that blocks Google Analytics on every site.</li>
    </ul>
    <h2>Email sign-up</h2>
    <p>On the subscribe page, the sign-up button opens Substack, where you enter your email. Other email forms may pass an address to the Substack sign-up screen in the URL. Substack stores the address and sends the emails. RYZM does not store the address. For site improvement we count selected link clicks (book preview, Google Play and Substack) or form submissions when counting is enabled; a click or form submission is not a purchase or confirmed subscription. Our Substack page has its own <a href="https://substack.com/privacy" rel="noopener" target="_blank">privacy policy</a>, and we use Google Analytics there too.</p>
    <p class="small">Last updated January 1, 2027.</p>
  </div>"""
    _simple_page("privacy", "Privacy · RYZM",
                 "How RYZM counts visits with Vercel Web Analytics and Google Analytics, what the cookies do, and how to opt out.",
                 "Privacy", "What this site records about a visit, and how to switch it off.", inner, "Privacy")


def write_membership():
    inner = """  <style>.tiers, .tiers-note { max-width: 920px; padding: 0; } .tiers { grid-template-columns: minmax(0, 460px); }</style>
  <div class="tiers">
    <section class="tier" aria-labelledby="tier-free">
      <div class="tier-name" id="tier-free">Free</div>
      <div class="tier-price">$0</div>
      <ul>
        <li>A Monday market note and true stories by email, via Substack</li>
        <li>The live Regime Dial, bubble map and Regime Ledger</li>
        <li>Daily briefs, market closes and framework notes</li>
      </ul>
      <a class="tier-cta" href="/subscribe/">Subscribe free on Substack</a>
    </section>
  </div>
  <p class="page-lead small tiers-note">No payment is taken on this site. Nothing here is a forecast, signal or investment advice.</p>"""
    _simple_page("membership", "RYZM is free",
                 "RYZM is free: a Monday market note and true stories by email, the live Regime Dial, Priced-In Map and Regime Ledger, daily briefs, market closes and framework notes.",
                 "RYZM is free", "Briefs, market closes, framework notes and the live dashboard are free to read. So is the email.",
                 inner, "Membership")


def write_v2_pages(arts, briefs):
    """Write /closes/, /archive/, /search/, /search-index.json and /data/frameworks.json."""
    write_membership()
    write_privacy()
    write_community_guidelines()
    for sub, html_out in (("closes", render_closes(arts)), ("archive", render_archive(arts, briefs)),
                          ("search", render_search())):
        d = os.path.join(ROOT, sub)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(html_out)
    items = []
    for a in list(arts) + list(briefs) + load_korea_briefs():
        items.append({
            "kind": content_kind(a), "title": a["title"], "url": a["path"], "date": a["date"],
            "date_label": fmt_date(a["date"]), "summary": a.get("desc") or "",
            "tags": a.get("tags") or [], "categories": a.get("categories") or [],
        })
    # Use the edition date from the book page, not the market rebuild date.
    items.append({
        "kind": "Book", "title": "PRICED IN: A Visual Guide to Interest Rates and Market Reactions",
        "url": "/book/priced-in/", "date": "2026-10-08", "date_label": "Oct 2026",
        "summary": "Four illustrated chapters on interest rates and market reactions, plus a bonus chapter on AI investment and a free illustrated preview.",
        "tags": [], "categories": [],
    })
    items.sort(key=lambda d: d["date"], reverse=True)
    with open(os.path.join(ROOT, "search-index.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": 1, "site": SITE, "count": len(items), "items": items}, f,
                  ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    fws = sorted([a for a in arts if "Frameworks" in (a.get("categories") or [])],
                 key=lambda a: a["date"], reverse=True)
    fw_json = {
        "version": 1, "site": SITE, "name": "RYZM framework notes",
        "description": "Framework notes on how US rates, dollar funding and FX reach Korean markets. Not forecasts.",
        "count": len(fws),
        "items": [{
            "slug": a["slug"], "title": a["title"], "summary": a.get("desc") or "",
            "url": SITE + a["path"], "path": a["path"], "date": a["date"], "modified": a.get("modified") or a["date"],
            "tags": a.get("tags") or [], "topics": [c for c in a.get("categories") or [] if c != "Frameworks"],
            "type": a.get("type") or "Framework",
        } for a in fws],
    }
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "frameworks.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(fw_json, f, ensure_ascii=False, indent=1)
        f.write("\n")


# ---------------------------------------------------------------- local closes
# Daily Korea/US Close posts are written on the box by X Ryzm, not WordPress.
# Ingest a folder with --local-close / --local-closes-dir; persist under
# sources/closes/ so later WordPress-driven runs keep the pages.

FOLDER_RE = re.compile(r"^(korea|us)-close-(\d{8})$")
META_LINE_RE = re.compile(
    r"^\*\*(Meta description|Suggested categories|Suggested tags):\*\*", re.I)
FORBIDDEN_LABEL = re.compile(r"SavePick|세이브픽|@Goeun_6121", re.I)
META_ALIASES = {
    "title": "title",
    "slug": "slug",
    "description": "description",
    "meta description": "description",
    "meta_description": "description",
    "metadescription": "description",
    "tags": "tags",
    "date": "date",
    "time": "time",
    "modified": "modified",
    "kind": "kind",
    "type": "type",
}


def parse_cli(argv):
    retemplate = False
    folders, scan_dirs = [], []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--retemplate":
            retemplate = True
            i += 1
        elif a == "--local-close":
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                raise SystemExit("Usage: --local-close <folder>")
            folders.append(argv[i + 1])
            i += 2
        elif a == "--local-closes-dir":
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                raise SystemExit("Usage: --local-closes-dir <dir>")
            scan_dirs.append(argv[i + 1])
            i += 2
        else:
            raise SystemExit("Unknown argument: %s" % a)
    for d in scan_dirs:
        folders.extend(find_close_folders(d))
    return retemplate, folders


def find_close_folders(root):
    if not os.path.isdir(root):
        raise SystemExit("Not a directory: %s" % root)
    found = []
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        if os.path.isdir(p) and FOLDER_RE.match(name) and os.path.isfile(os.path.join(p, "post.md")):
            found.append(p)
    return found


def parse_meta_txt(text):
    """Parse key: value lines. Keys are case-insensitive; aliases are accepted."""
    out = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = META_ALIASES.get(k.strip().lower())
        if key:
            out[key] = v.strip()
    return out


def default_close_slug(kind, session):
    prefix = "korea-close" if kind == "korea-close" else "us-close"
    return "%s-%s-%d" % (prefix, session.strftime("%B").lower(), session.year)


def parse_close_datetime(meta, session):
    """Return a timezone-aware KST datetime. Does not invent a clock time.

    Prefer meta 'date' as ISO-8601 (with offset, or a bare YYYY-MM-DD plus
    optional 'time' in HH:MM or HH:MM:SS, always KST). If no date is given,
    use the folder session date at 00:00 KST.
    """
    raw = (meta or {}).get("date") or ""
    raw = raw.strip()
    if raw:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            d = datetime.fromisoformat(raw).date()
            t = ((meta or {}).get("time") or "00:00:00").replace("KST", "").strip()
            parts = [int(x) for x in t.split(":")]
            while len(parts) < 3:
                parts.append(0)
            return datetime(d.year, d.month, d.day, parts[0], parts[1], parts[2], tzinfo=KST)
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt
    return datetime(session.year, session.month, session.day, 0, 0, tzinfo=KST)


def close_body_markdown(text):
    """Drop the leading H1 and **Meta description** / tags lines from post.md."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s or s.startswith("# ") or META_LINE_RE.match(s):
            i += 1
            continue
        break
    return "\n".join(lines[i:]).strip("\n")


def safe_href(url):
    url = (url or "").strip()
    if not url or url.startswith("#") or url.lower().startswith("javascript:"):
        return None
    low = url.lower()
    if "x.com/" in low or "twitter.com/" in low or "goeun_6121" in low:
        return None
    return url


def inline_md(s):
    s = html.escape(s, quote=True)

    def link_sub(m):
        href = safe_href(html.unescape(m.group(2)))
        text = m.group(1)
        if not href:
            return text
        return '<a href="%s">%s</a>' % (html.escape(href, quote=True), text)

    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link_sub, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return s


def md_to_html(md):
    """Small Markdown subset: headings, paragraphs, lists, links, bold, italic."""
    md = close_body_markdown(md)
    blocks, para, list_items, list_type = [], [], [], None

    def flush_para():
        if para:
            blocks.append("<p>%s</p>" % inline_md(" ".join(para)))
            para.clear()

    def flush_list():
        nonlocal list_type
        if list_items:
            blocks.append("<%s>\n%s\n</%s>" % (
                list_type,
                "\n".join("  <li>%s</li>" % inline_md(x) for x in list_items),
                list_type))
            list_items.clear()
            list_type = None

    ul_re = re.compile(r"^[-*+] (.+)$")
    ol_re = re.compile(r"^\d+\. (.+)$")
    for line in md.split("\n"):
        s = line.strip()
        if not s:
            flush_para()
            flush_list()
            continue
        if s.startswith("## "):
            flush_para()
            flush_list()
            blocks.append("<h2>%s</h2>" % inline_md(s[3:].strip()))
            continue
        if s.startswith("### "):
            flush_para()
            flush_list()
            blocks.append("<h3>%s</h3>" % inline_md(s[4:].strip()))
            continue
        if s.startswith("# "):
            flush_para()
            flush_list()
            continue
        m = ul_re.match(s)
        if m:
            flush_para()
            if list_type not in (None, "ul"):
                flush_list()
            list_type = "ul"
            list_items.append(m.group(1))
            continue
        m = ol_re.match(s)
        if m:
            flush_para()
            if list_type not in (None, "ol"):
                flush_list()
            list_type = "ol"
            list_items.append(m.group(1))
            continue
        flush_list()
        para.append(s)
    flush_para()
    flush_list()
    return "\n\n".join(blocks)


def assert_clean_html(html_body, slug):
    if FORBIDDEN_LABEL.search(html_body or ""):
        raise SystemExit("Refusing to publish %s: forbidden label (SavePick / @Goeun_6121)" % slug)
    for href in re.findall(r'href="([^"]*)"', html_body or ""):
        if href == "#" or href.startswith("#"):
            raise SystemExit("Refusing to publish %s: href=\"#\"" % slug)
        if re.search(r"(^|//)(x\.com|twitter\.com)/", href, re.I):
            raise SystemExit("Refusing to publish %s: x.com or twitter.com link" % slug)


def encode_featured_png(png_path, slug):
    data = open(png_path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("%s: featured.png is not a PNG" % png_path)
    w, h = struct.unpack(">II", data[16:24])
    if (w, h) != (1200, 630):
        print("warning: %s is %dx%d (expected 1200x630)" % (png_path, w, h))
    os.makedirs(ASSET_ARTICLES, exist_ok=True)
    rel = "assets/articles/%s.png.b64" % slug
    dest = os.path.join(ROOT, rel)
    wrapped = "\n".join(textwrap.wrap(base64.b64encode(data).decode("ascii"), 76)) + "\n"
    with open(dest, "w", encoding="ascii", newline="\n") as f:
        f.write(wrapped)
    return rel, "/assets/articles/%s.png" % slug


def write_local_record(article, markdown=None):
    os.makedirs(SOURCES, exist_ok=True)
    rec = {
        "slug": article["slug"],
        "title": article["title"],
        "date": article["date"],
        "modified": article["modified"],
        "type": article["type"],
        "desc": article["desc"],
        "tags": article["tags"],
        "wp_cats": article["wp_cats"],
        "kind": article.get("kind"),
        "source": "local",
        "image": article.get("image"),
        "image_b64": article.get("image_b64"),
        "html": article["html"],
    }
    if markdown is not None:
        rec["markdown"] = markdown
    path = os.path.join(SOURCES, article["slug"] + ".json")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rec, f, indent=1, ensure_ascii=False)
        f.write("\n")
    return path


def article_from_local_record(raw):
    a = {
        "slug": raw["slug"],
        "path": "/articles/%s/" % raw["slug"],
        "title": raw["title"],
        "date": raw["date"],
        "modified": raw.get("modified") or raw["date"],
        "wp_url": "",
        "type": raw.get("type") or "Market Close",
        "desc": raw.get("desc") or "",
        "tags": raw.get("tags") or [],
        "wp_cats": raw.get("wp_cats") or [],
        "html": raw["html"],
        "source": "local",
    }
    if raw.get("image"):
        a["image"] = raw["image"]
    if raw.get("kind"):
        a["kind"] = raw["kind"]
    apply_categories(a)
    return a


def load_local_closes():
    arts = []
    if not os.path.isdir(SOURCES):
        return arts
    for name in sorted(os.listdir(SOURCES)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(SOURCES, name), encoding="utf-8") as f:
            arts.append(article_from_local_record(json.load(f)))
    return arts


def merge_articles(wp_arts, local_arts):
    """Local Close posts win on slug collision; WordPress runs cannot drop them."""
    local_by = {a["slug"]: a for a in local_arts}
    out, seen = [], set()
    for a in wp_arts:
        if a["slug"] in local_by:
            print("note: local close %s overrides the WordPress post with the same slug" % a["slug"])
            continue
        out.append(a)
        seen.add(a["slug"])
    for a in local_arts:
        if a["slug"] not in seen:
            out.append(a)
            seen.add(a["slug"])
    out.sort(key=lambda a: a["date"], reverse=True)
    return out


def url_map_from_existing():
    """Map known WordPress and in-site URLs so Close bodies can reuse existing pages."""
    m = {}

    def add_from_manifest(manifest, fallback):
        if not os.path.exists(manifest):
            return
        with open(manifest, encoding="utf-8") as f:
            man = json.load(f)
        for it in man.get("items") or []:
            path = it.get("path") or (fallback % it["slug"])
            m[norm_url(SITE + path)] = path
        base = OUT if fallback.startswith("/articles/") else NOTES_OUT
        for sl in man.get("slugs") or []:
            try:
                ex = load_existing(sl, base)
            except (OSError, KeyError, ValueError, AttributeError, json.JSONDecodeError):
                continue
            m[norm_url(SITE + ex["path"])] = ex["path"]

    add_from_manifest(MANIFEST, "/articles/%s/")
    add_from_manifest(NOTES_MANIFEST, "/notes/%s/")
    # Old WordPress addresses of posts that moved here. ryzm.app is the only
    # original, so pages no longer name WordPress; this file keeps old links working.
    if os.path.exists(WP_SOURCES):
        with open(WP_SOURCES, encoding="utf-8") as f:
            for wp_path, path in json.load(f).items():
                m[norm_url("https://%s/%s/" % (WP_SITE, wp_path))] = path
    return m


def ingest_close_folder(folder):
    """Read one X Ryzm Close folder, persist source + b64 image, return an article dict."""
    folder = os.path.abspath(folder)
    name = os.path.basename(folder.rstrip(os.sep))
    m = FOLDER_RE.match(name)
    if not m:
        raise SystemExit(
            "Close folder must be named korea-close-YYYYMMDD or us-close-YYYYMMDD: %s" % name)
    kind = "%s-close" % m.group(1)
    session = datetime.strptime(m.group(2), "%Y%m%d").date()
    post_md = os.path.join(folder, "post.md")
    featured = os.path.join(folder, "featured.png")
    if not os.path.isfile(post_md):
        raise SystemExit("Missing post.md in %s" % folder)
    if not os.path.isfile(featured):
        raise SystemExit("Missing featured.png in %s" % folder)
    markdown = open(post_md, encoding="utf-8").read()
    meta = {}
    meta_path = os.path.join(folder, "meta.txt")
    if os.path.isfile(meta_path):
        meta = parse_meta_txt(open(meta_path, encoding="utf-8").read())
    if not meta.get("title"):
        hm = re.search(r"^#\s+(.+)$", markdown, re.M)
        if hm:
            meta["title"] = hm.group(1).strip()
        else:
            meta["title"] = "%s Close | %s" % (
                "Korea" if kind == "korea-close" else "US",
                (session.strftime("%B ") + str(session.day) + session.strftime(", %Y")))
            print("warning: no title in meta.txt or post.md; using %s" % meta["title"])
    if not meta.get("description"):
        dm = re.search(r"^\*\*Meta description:\*\*\s*(.+)$", markdown, re.M | re.I)
        if dm:
            meta["description"] = dm.group(1).strip()
    if not meta.get("tags"):
        tm = re.search(r"^\*\*Suggested tags:\*\*\s*(.+)$", markdown, re.M | re.I)
        if tm:
            meta["tags"] = tm.group(1).strip()
    title = meta["title"]
    slug = meta.get("slug") or default_close_slug(kind, session)
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise SystemExit("Invalid slug %r" % slug)
    if slug in CATEGORY_SLUGS:
        raise SystemExit("Slug collides with a category: %s" % slug)
    desc = meta.get("description") or ""
    if len(desc) > 200:
        desc = desc[:197].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
    tags = meta.get("tags") or ""
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    dt = parse_close_datetime(meta, session)
    date_iso = dt.isoformat()
    modified = date_iso
    if meta.get("modified"):
        modified = parse_close_datetime({"date": meta["modified"]}, session).isoformat()
    html_body = md_to_html(markdown)
    if not desc:
        desc = description({"content": html_body, "excerpt": ""})
    html_body = sanitize(html_body, url_map_from_existing())
    assert_clean_html(html_body, slug)
    b64_rel, image_path = encode_featured_png(featured, slug)
    article = {
        "slug": slug,
        "path": "/articles/%s/" % slug,
        "title": title,
        "date": date_iso,
        "modified": modified,
        "wp_url": "",
        "type": "Market Close",
        "desc": desc,
        "tags": tags,
        "wp_cats": ["Korea Close"] if kind == "korea-close" else ["US Close"],
        "kind": kind,
        "html": html_body,
        "source": "local",
        "image_b64": b64_rel,
        "image": image_path,
    }
    apply_categories(article)
    write_local_record(article, markdown=close_body_markdown(markdown))
    ko = os.path.join(folder, "post_ko.md")
    if os.path.isfile(ko):
        shutil.copy2(ko, os.path.join(SOURCES, slug + ".ko.md"))
    return article


def retemplate():
    """Re-render existing article pages with the current template, without fetching WordPress."""
    with open(MANIFEST, encoding="utf-8") as f:
        man = json.load(f)
    slugs = man.get("slugs", [])
    known = {it["slug"]: it for it in man.get("items", [])}
    local_arts = load_local_closes()
    local_slugs = {a["slug"] for a in local_arts}
    arts = []
    for sl in slugs:
        if sl in local_slugs:
            continue
        page_path = os.path.join(OUT, sl, "index.html")
        if not os.path.isfile(page_path):
            print("warning: skipping missing article page %s" % sl)
            continue
        a = load_existing(sl)
        a["wp_cats"] = known.get(a["slug"], {}).get("wp_categories") or []
        apply_categories(a)
        arts.append(a)
    arts = merge_articles(arts, local_arts)
    for a in arts:
        d = os.path.join(OUT, a["slug"])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(render_article(a, related=related_for(a, arts)))
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_index(arts))
    write_category_pages(arts)
    write_manifest(arts)
    update_home_chrome()
    briefs = []
    if os.path.exists(NOTES_MANIFEST):
        with open(NOTES_MANIFEST, encoding="utf-8") as f:
            nslugs = json.load(f).get("slugs", [])
        briefs = [load_existing(sl, NOTES_OUT) for sl in nslugs]
        for b in briefs:
            b["path"] = "/notes/%s/" % b["slug"]
        write_section(NOTES_OUT, NOTES_MANIFEST, briefs, render_brief, render_notes_index, with_related=True)
    about_path = os.path.join(ABOUT_OUT, "index.html")
    if os.path.exists(about_path):
        with open(about_path, encoding="utf-8") as f:
            about_html = f.read()
        ld_m = re.search(r'<script type="application/ld\+json">\n(.*?)\n</script>', about_html, re.S)
        start = about_html.index('<div class="prose">\n') + len('<div class="prose">\n')
        end = about_html.index('\n    </div>\n  </article>', start)
        ld = json.loads(ld_m.group(1)) if ld_m else {}
        about = {
            "title": ld.get("name") or "About RYZM",
            "content": about_html[start:end],
            "ready": True,
            "date": ld.get("datePublished", ""),
            "modified": ld.get("dateModified", ""),
            "URL": ld.get("url") or (SITE + "/about/"),
        }
        with open(about_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(render_about(about, {}))
        about_lastmod = about.get("modified", "")[:10]
    else:
        about_lastmod = None
    write_subscribe()
    write_v2_pages(arts, briefs)
    write_rss(arts, briefs)
    update_llms(arts, url_map_from_existing())
    update_home_panels(arts, briefs)
    write_sitemap(arts, briefs, about_lastmod)
    print("Re-rendered %d articles and %d daily briefs with the current template" % (len(arts), len(briefs)))


def main():
    retemplate_flag, close_folders = parse_cli(sys.argv[1:])
    for folder in close_folders:
        a = ingest_close_folder(folder)
        print("Ingested local close %s -> %s (%s / %s)" % (
            folder, a["path"], a["type"], a["category"]))
    if retemplate_flag:
        return retemplate()
    if os.environ.get("RYZM_FETCH_WORDPRESS") != "1":
        print("WordPress collection is paused (strategy reset 2026-11-28).")
        print("/articles and /notes stay as archived pages. Set RYZM_FETCH_WORDPRESS=1 to fetch.")
        if close_folders:
            print("Ingested local Close folders are on disk. Re-run with --retemplate to render them.")
        return 0
    posts = fetch_posts()
    chosen = sorted([p for p in posts if is_article(p)], key=lambda p: p["date"], reverse=True)
    brief_posts = sorted([p for p in posts if is_brief(p)], key=lambda p: p["date"], reverse=True)
    url_map = {norm_url(p["URL"]): "/articles/%s/" % p["slug"] for p in chosen}
    url_map.update({norm_url(p["URL"]): "/notes/%s/" % p["slug"] for p in brief_posts})
    about = fetch_page(ABOUT_SLUG)
    if about.get("URL"):
        url_map[norm_url(about["URL"])] = "/about/"
    arts = []
    for p in chosen:
        arts.append({
            "slug": p["slug"], "path": "/articles/%s/" % p["slug"],
            "title": plain(p["title"]), "date": p["date"], "modified": p["modified"],
            "wp_url": p["URL"], "type": type_label(p), "desc": description(p),
            "tags": [html.unescape(t) for t in (p.get("tags") or {})],
            "wp_cats": sorted(cats_of(p)),
            "html": sanitize(p["content"], url_map),
        })
    for a in arts:
        apply_categories(a)
    arts = merge_articles(arts, load_local_closes())

    os.makedirs(OUT, exist_ok=True)
    old = []
    if os.path.exists(MANIFEST):
        with open(MANIFEST, encoding="utf-8") as f:
            old = json.load(f).get("slugs", [])
    new = [a["slug"] for a in arts]
    collisions = sorted(set(new) & set(CATEGORY_SLUGS))
    if collisions:
        raise SystemExit("Category slug collides with an article slug: %s" % ", ".join(collisions))
    local_slugs = {a["slug"] for a in arts if a.get("source") == "local"}
    for slug in set(old) - set(new):
        if slug in CATEGORY_SLUGS or slug in local_slugs:
            continue
        d = os.path.join(OUT, slug)
        if os.path.isdir(d):
            shutil.rmtree(d)
    for a in arts:
        d = os.path.join(OUT, a["slug"])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(render_article(a, related=related_for(a, arts)))
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_index(arts))
    write_category_pages(arts)
    write_manifest(arts)

    briefs = [{
        "slug": p["slug"], "path": "/notes/%s/" % p["slug"],
        "title": plain(p["title"]), "date": p["date"], "modified": p["modified"],
        "wp_url": p["URL"], "type": "Daily Brief", "desc": description(p),
        "tags": [html.unescape(t) for t in (p.get("tags") or {})],
        "html": sanitize(p["content"], url_map),
    } for p in brief_posts]
    write_section(NOTES_OUT, NOTES_MANIFEST, briefs, render_brief, render_notes_index, with_related=True)
    if about.get("content"):
        os.makedirs(ABOUT_OUT, exist_ok=True)
        with open(os.path.join(ABOUT_OUT, "index.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(render_about(about, url_map))

    update_index_html(url_map)
    update_home_panels(arts, briefs)
    write_subscribe()
    write_v2_pages(arts, briefs)
    write_rss(arts, briefs)
    update_llms(arts, url_map)
    write_sitemap(arts, briefs, about.get("modified", "")[:10] if about.get("content") else None)
    print("Built %d articles (from %d posts)" % (len(arts), len(posts)))
    for a in arts:
        print("  %s  %-16s %s" % (a["date"][:10], a["type"], a["path"]))


# ---------------------------------------------------------------- house style
# RYZM never publishes an em dash or en dash. WordPress sources sometimes contain
# them, so every build ends by rewriting the generated files:
#   spaced dash ("a - b" with an em or en dash) and any em dash -> ", "
#   en dash in a range ("8-9", "10:00-16:30", "$2.84-$2.89") -> "-"
DASH_FILES_EXT = (".html", ".xml", ".txt", ".json")
DASH_SKIP_DIRS = {".git", "scripts", "node_modules", ".vercel", "sources", "assets"}


def no_dashes(text):
    text = re.sub(r"[ \t]+[–—][ \t]+", ", ", text)
    text = re.sub(r"\s*—\s*", ", ", text)
    return text.replace("–", "-")


def strip_dashes_everywhere(root=None):
    root = root or ROOT
    changed = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in DASH_SKIP_DIRS]
        for name in filenames:
            if not name.endswith(DASH_FILES_EXT):
                continue
            path = os.path.join(dirpath, name)
            data = open(path, "rb").read()
            if b"\xe2\x80\x93" not in data and b"\xe2\x80\x94" not in data:
                continue
            text = data.decode("utf-8")
            fixed = no_dashes(text)
            if fixed != text:
                with open(path, "wb") as f:
                    f.write(fixed.encode("utf-8"))
                changed += 1
    return changed


if __name__ == "__main__":
    rc = main()
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeline"))
    import thumbs  # noqa: E402  (photo thumbnails follow the article list)
    thumbs.write()
    n = strip_dashes_everywhere()
    if n:
        print("house style: removed dashes in %d file(s)" % n)
    sys.exit(rc)
