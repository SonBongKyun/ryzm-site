"""Thumbnails: photos for the news, dark typography cards for RYZM originals.

Writes assets/css/thumbs.css: one rule with CSS custom properties per item, so no
page markup changes.

News (Breaking items, Feed cards): --thumb (480px) and --photo (960px) from
data/photos.json, CC0 or public-domain images chosen by keywords in the headline,
else by the category. The same item always gets the same photo.

Originals (Frameworks, Briefs, Articles, Closes, Daily Briefs): never a stock
photo. Each one gets a card: --tk is the card text, --ta the line art, --tb the
background. data/thumbs.json can set the text, the art or an illustration for a
page. Without an entry the card is made from the title and the type of the page.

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
    "Funding": "dollar", "FX": "dollar", "Credit": "bank", "Crypto": "bitcoin", "Commodities": "oil", "Frameworks": "bank",
    "Korea Bridge": "seoul", "Research Summary": "wallst", "Market Close": "wallst",
}
DEFAULT = "news"

CARDS = json.load(open(os.path.join(ROOT, "data", "thumbs.json"), encoding="utf-8"))["items"]
NEUTRAL = ("rings", "cross", "gap", "curve")  # art for a title without a known topic
ARTS = ("curve", "flow", "cross", "bridge", "gap", "bars", "dial", "rings", "session", "session-us")
# One quiet background per kind, so a list reads at a glance.
TINTS = {"framework": "#f3e2b9", "brief": "#dce8dc", "close": "#f3ddca", "daily": "#e8e4da", "article": "#efe3d1", "tool": "#dde6ea"}
BRIEF_TINTS = {"gap": "#d3e0ee", "rings": "#e2daef", "flow": "#cfe3dc", "bars": "#f3d0c4", "bridge": "#f3ddb0",
               "curve": "#e2e6c4", "cross": "#f0d5de", "dial": "#dfe2e6"}  # pale, so the dark text and line art stay readable
CLOSE_PATH = re.compile(r"^/articles/(korea|us)-(?:market-)?close-(?:[a-z-]+-)?([a-z]+)-(\d{1,2})-\d{4}/$")
DAILY_PATH = re.compile(r"^/notes/ryzm-(daily|weekend)-brief-(\d{4})-(\d{2})-(\d{2})/$")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
# Card text and art for a long title without an entry in data/thumbs.json. First match wins.
TERMS = [
    (r"term premium", "Term Premium", "curve"), (r"yield curve|steepen|flatten", "Yield Curve", "curve"),
    (r"stagflation", "Stagflation", "dial"), (r"hedg", "FX Hedging", "cross"),
    (r"usd/krw|\bwon\b", "The Won", "cross"), (r"\bsofr\b|\biorb\b", "SOFR", "flow"),
    (r"reverse repo|\brrp\b", "Reverse Repo", "flow"), (r"reserves", "Reserves", "flow"),
    (r"liquidity|funding", "Dollar Funding", "flow"), (r"bank of korea|\bbok\b", "Bank of Korea", "dial"),
    (r"fomc|federal reserve|\bfed\b", "The Fed", "dial"), (r"inflation|\bcpi\b|\bpce\b", "Inflation", "curve"),
    (r"payroll|jobs", "Jobs", "bars"), (r"treasur|yields?\b", "Treasuries", "curve"),
    (r"spreads?|credit|debt|bonds?", "Credit", "gap"), (r"\bhbm\b|\bdram\b|chip|semiconductor", "Chips", "bars"),
    (r"kospi|korea", "Korea", "bridge"), (r"\bai\b", "AI", "rings"), (r"earnings|stocks?|equit|s&p", "Equities", "bars"),
]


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


def rule(selector, topic, key):
    f = photo(topic, key)
    return '%s{--thumb:url("/assets/img/photos/s/%s");--photo:url("/assets/img/photos/%s")}' % (selector, f, f)


def strip(s):
    return re.sub(r"<[^>]+>", " ", s or "")


def kind_of(path, category=""):
    if path.startswith("/notes/"):
        return "daily"
    if path.startswith("/briefs/"):
        return "brief"
    if CLOSE_PATH.match(path) or "Close" in category:
        return "close"
    if not path.startswith("/articles/"):
        return "tool"
    return "framework" if category.startswith("Framework") else "article"


def short_title(title):
    """The title without its trailing date; long titles keep the part before a colon or their first words."""
    t = re.sub(r"\s+", " ", html.unescape(title)).strip()
    t = re.sub(r"\s*\|\s*[A-Z][a-z]+ \d{1,2}, \d{4}$", "", t)
    if len(t) <= 34:
        return t
    head = re.split(r"[:|]", t)[0].strip()
    if len(head) <= 34:
        return head
    words = re.sub(r"^(?:How|Why|What|When|Does|Do|Is|Are)\s+(?:(?:to|does|do|is|are|the)\s+)*", "", head).split()
    out = words[:1]
    for w in words[1:5]:
        if len(" ".join(out + [w])) > 26:
            break
        out.append(w)
    while len(out) > 1 and out[-1].lower() in ("a", "an", "the", "of", "to", "in", "on", "and", "as", "with", "for", "from", "by", "its"):
        out.pop()
    return " ".join(out)


def card_for(path, title, category="", used=()):
    """{'word', 'art', 'tint'} or {'image'}. `used` holds card texts already taken in the list."""
    kind = kind_of(path, category)
    entry = CARDS.get(path, {})
    if entry.get("image"):
        return {"image": entry["image"]}
    t = html.unescape(title or "")
    term = next(((w, a) for pat, w, a in TERMS if re.search(pat, t.lower())), None)
    close, daily = CLOSE_PATH.match(path), DAILY_PATH.match(path)
    if close:
        side, month, day = close.groups()
        word, art = "%s\n%s %s" % ("Seoul" if side == "korea" else "New York", month[:3].title(), day), "session" if side == "korea" else "session-us"
    elif daily:
        word, art = "%s\n%s %d" % (daily[1].title(), MONTHS[int(daily[3]) - 1], int(daily[4])), "rings"
    else:
        brief_title = short_title(t)
        long_title = len(re.sub(r"\s*\|.*$", "", t)) > 34
        word, art = term if term and long_title else (brief_title, term[1] if term else NEUTRAL[int(hashlib.sha1(path.encode()).hexdigest(), 16) % len(NEUTRAL)])
        if word in used and brief_title not in used:
            word = brief_title
    word = entry.get("word") or word
    if word in used:  # last resort: two originals never share one card
        n = 2
        while "%s\nNo. %d" % (word, n) in used:
            n += 1
        word = "%s\nNo. %d" % (word, n)
    art = entry.get("art") or art
    return {"word": word, "art": art, "tint": BRIEF_TINTS.get(art, TINTS[kind]) if kind == "brief" else TINTS[kind]}


def css_text(s):
    """A CSS string that is safe for any title: letters that could end it are escaped by code point."""
    return '"%s"' % re.sub(r'[\\"\n<>{}]', lambda m: "\\%06x" % ord(m.group()), s)


def card_rule(selector, card):
    if "image" in card:
        return '%s{--tk:"";--thumb:url("%s")}' % (selector, card["image"])
    return '%s{--tk:%s;--ta:url("/assets/img/cards/%s.svg");--tb:%s}' % (selector, css_text(card["word"]), card["art"], card["tint"])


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
    for p in (f for d in ("articles", "briefs", "notes") for f in glob.glob(os.path.join(ROOT, d, "*", "index.html"))):
        s = open(p, encoding="utf-8").read()
        canon = re.search(r'<link rel="canonical" href="https://ryzm\.app(/[^"]+)"', s)
        title = re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S)
        if not canon or not title:
            continue
        cat = re.search(r'class="(?:cat-label|brief-card-cat|kicker)"[^>]*>([^<]+)<', s)
        published = re.search(r'<meta property="article:published_time" content="([^"]+)"', s)
        if not published:  # a topic list such as /articles/rates/, not a piece
            continue
        links[canon.group(1)] = (strip(title.group(1)).strip(), cat.group(1).strip() if cat else "", published.group(1))
    return out, links


def cards(links):
    """One card per original. Oldest first, so a new piece never changes the card of an older one."""
    out = {"/regime-dial/": None, "/priced-in-map/": None, "/regime/": None}
    out = {p: card_for(p, "") for p in out}
    used = {c["word"] for c in CARDS.values() if c.get("word")}
    for path in sorted(links, key=lambda p: (links[p][2], p)):
        title, cat, _ = links[path]
        mine = CARDS.get(path, {}).get("word")
        out[path] = card_for(path, title, cat, used - {mine})
        used.add(out[path].get("word"))
    return out


def build():
    items, links = collect()
    rules = []
    for src in sorted(items):
        text, cat = items[src]
        rules.append(rule('[data-src="%s"]' % src, topic_for(text, cat), src))
    for path, card in sorted(cards(links).items()):
        sel = '[href="%s"]' % path
        rules.append(card_rule('a:is(.feat-item,.panel-feature,.item,.rel-item)%s,.brief-card:has(a%s)' % (sel, sel), card))
        if "image" in card:
            rules.append('html:has(link[rel="canonical"][href="https://ryzm.app%s"]) :is(.article-head,.brief-head)::before'
                         '{display:block;--hero:url("%s")}' % (path, card["image"]))
    # The four framework cards on the home page
    for i, (word, art) in enumerate((("Cash", "rings"), ("Plumbing", "flow"), ("Canary", "bridge"), ("Credit first", "gap")), 1):
        rules.append(card_rule(".frameworks-grid .fw-card:nth-child(%d)" % i, {"word": word, "art": art, "tint": TINTS["framework"]}))
    head = "/* Generated by scripts/pipeline/thumbs.py from data/photos.json and data/thumbs.json. Do not edit by hand. */\n"
    return head + "\n".join(rules) + "\n"


def write():
    """Rewrite assets/css/thumbs.css; return the number of item rules."""
    css = build()
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(css)
    return css.count("{--")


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
