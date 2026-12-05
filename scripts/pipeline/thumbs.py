"""Photo thumbnails for Breaking items, Feed cards, article and brief links.

Writes assets/css/thumbs.css: one CSS custom property per item, so no page
markup changes. Each rule sets --thumb (480px list size) and --photo (960px)
for an element found by its data-src (Breaking and Feed) or its link (articles,
briefs). Photos come from data/photos.json: CC0 or public-domain images, chosen
by keywords in the headline, else by the item's category. The same item always
gets the same photo (stable hash of its id).

    python3 scripts/pipeline/thumbs.py          # rewrite assets/css/thumbs.css
    python3 scripts/pipeline/thumbs.py --check  # fail if the file is stale
"""
import glob
import hashlib
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "assets", "css", "thumbs.css")
PHOTOS = json.load(open(os.path.join(ROOT, "data", "photos.json"), encoding="utf-8"))["topics"]

# First match wins. Specific subjects before broad places and asset classes.
RULES = [
    (r"\bf-16\b|fighter|pentagon|military|missile|navy|warship|defen[cs]e (?:secretary|department)|hegseth", "jet"),
    (r"spacex|rocket|\blaunch(?:es|ed)?\b|nasa|satellite", "rocket"),
    (r"tesla|\bevs?\b|electric (?:vehicle|car)|byd|rivian", "ev"),
    (r"bitcoin|crypto|\bether\b|ethereum|stablecoin|coinbase|tether|blockchain", "bitcoin"),
    (r"\boil\b|crude|opec|brent|\bwti\b|hormuz|tanker|\blng\b|natural gas|refin|cheniere|energy", "oil"),
    (r"\bgold\b|silver|copper|platinum|commodit", "gold"),
    (r"nvidia|\bgpus?\b|chip|semiconductor|samsung|hynix|tsmc|intel|\barm\b|\bnand\b|\bdram\b|\bhbm\b|memory|kioxia|micron|foundry|wafer|megaspeed", "chip"),
    (r"openai|anthropic|\bai\b|data cent|google|alphabet|microsoft|amazon|\bmeta\b|cloud|oracle|hackers?|cyber", "datacenter"),
    (r"iphone|apple|smartphone", "phone"),
    (r"china|chinese|beijing|shanghai|hong kong|xi jinping", "china"),
    (r"japan|\byen\b|\bboj\b|tokyo|nikkei", "tokyo"),
    (r"\beu\b|europe|\becb\b|\beuro\b|german|france|french|britain|\buk\b", "europe"),
    (r"shipping|\bports?\b|tariff|exports?|imports?|trade deal|freight", "ship"),
    (r"factory|steel|manufactur|\bpmi\b|industrial", "factory"),
    (r"trump|white house|senate|\bhouse\b|congress|capitol|lawmakers|rubio|warren|commerce department", "capitol"),
    (r"\bbanks?\b|citi|jpmorgan|goldman|morgan stanley|blackrock|citadel|credit|loan|lender|debt|bond fund", "bank"),
    (r"kospi|kosdaq|korea|seoul|\bwon\b|\bbok\b|\bktb|usd/krw|\bkrw\b", "seoul"),
    (r"dollar|\bdxy\b|funding|\bsofr\b|\brepo\b|liquidity|treasur|yields?|\bfed\b|federal reserve|powell|fomc|hassett|payroll|jobs|inflation|\bcpi\b", "dollar"),
    (r"s&p|s&amp;p|nasdaq|\bdow\b|stocks?|shares|\bipo\b|earnings|wall street|index", "wallst"),
]
CATEGORY = {
    "Korea": "seoul", "Equities": "wallst", "Tech": "datacenter", "Policy": "capitol", "Rates": "dollar",
    "Funding": "dollar", "FX": "dollar", "Credit": "bank", "Commodities": "oil", "Frameworks": "bank",
    "Korea Bridge": "seoul", "Research Summary": "wallst", "Market Close": "wallst",
}
DEFAULT = "news"


def topic_for(text, category=""):
    t = html.unescape(text or "").lower()
    for pat, topic in RULES:
        if re.search(pat, t):
            return topic
    return CATEGORY.get(category, DEFAULT)


def photo(topic, key):
    files = PHOTOS.get(topic) or PHOTOS[DEFAULT]
    n = int(hashlib.sha1(key.encode()).hexdigest(), 16) % len(files)
    return files[n]["file"]


def rule(selector, topic, key, prop=None):
    f = photo(topic, key)
    if prop:  # page hero only: shown just on pages that have a photo
        return '%s :is(.article-head,.brief-head)::before{display:block;%s:url("/assets/img/photos/%s")}' % (selector, prop, f)
    return '%s{--thumb:url("/assets/img/photos/s/%s");--photo:url("/assets/img/photos/%s")}' % (selector, f, f)


def strip(s):
    return re.sub(r"<[^>]+>", " ", s or "")


def collect():
    out = {}
    home = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    # Breaking list items and Feed cards share data-src; the first text seen wins.
    for m in re.finditer(r'<li data-src="([^"]+)">(.*?)</li>', home, re.S):
        src, body = m.group(1), m.group(2)
        cat = re.search(r'<span class="tag[^"]*">([^<]+)</span>', body)
        head = re.search(r"<summary>(.*?)<p", body, re.S)
        out.setdefault(src, (strip(head.group(1) if head else body), cat.group(1) if cat else ""))
    for m in re.finditer(r'<article class="card" data-cat="([^"]*)" data-src="([^"]+)">(.*?)</article>', home, re.S):
        cat, src, body = m.groups()
        head = re.search(r"<h3>(.*?)</h3>", body, re.S)
        out.setdefault(src, (strip(head.group(1) if head else body), cat))
    links = {}
    pages = glob.glob(os.path.join(ROOT, "articles", "*", "index.html")) + glob.glob(os.path.join(ROOT, "briefs", "*", "index.html"))
    for p in pages:
        s = open(p, encoding="utf-8").read()
        canon = re.search(r'<link rel="canonical" href="https://ryzm\.app(/[^"]+)"', s)
        title = re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S)
        if not canon or not title:
            continue
        cat = re.search(r'class="(?:cat-label|brief-card-cat|kicker)"[^>]*>([^<]+)<', s)
        path = canon.group(1)
        fallback = "Korea Bridge" if path.startswith("/briefs/") else ""
        links[path] = (strip(title.group(1)), cat.group(1).strip() if cat else fallback)
    return out, links


def build():
    items, links = collect()
    rules = []
    for src in sorted(items):
        text, cat = items[src]
        rules.append(rule('[data-src="%s"]' % src, topic_for(text, cat), src))
    for path in sorted(links):
        text, cat = links[path]
        topic, sel = topic_for(text, cat), '[href="%s"]' % path
        rules.append(rule('a:is(.feat-item,.panel-feature,.item,.rel-item)%s,.brief-card:has(a%s)' % (sel, sel), topic, path))
        canon = 'html:has(link[rel="canonical"][href="https://ryzm.app%s"])' % path
        rules.append(rule(canon, topic, path, prop="--hero"))
    # Framework cards and the home recap card: fixed picks
    fw = ["dollar", "bank", "seoul", "wallst"]
    for i, t in enumerate(fw, 1):
        rules.append(rule(".frameworks-grid .fw-card:nth-child(%d)" % i, t, "fw%d" % i))
    # Home recap card: a fixed market photo, so hero text edits never make this file stale
    rules.append(rule(".hh-recap", "wallst", "recap"))
    head = "/* Generated by scripts/pipeline/thumbs.py from data/photos.json. Do not edit by hand. */\n"
    return head + "\n".join(rules) + "\n"


def write():
    """Rewrite assets/css/thumbs.css; return the number of item rules."""
    css = build()
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(css)
    return css.count("{--thumb")


def main():
    css = build()
    if "--check" in sys.argv:
        cur = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
        if cur != css:
            sys.exit("thumbs.css is stale: run python3 scripts/pipeline/thumbs.py")
        print("thumbs.css up to date")
        return
    print("thumbs.css: %d rules" % write())


if __name__ == "__main__":
    main()
