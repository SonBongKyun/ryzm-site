"""The page readers see at ryzm.app: headlines first, one line each, grouped by day.

The committed index.html stays the publishers' source (Breaking rows, Feed cards,
ticker, recap, market read). build_home.py calls this module on the deploy copy:

    render(home, state, picks, total)  -> main content of the new home page
    place_moved_sections(root, home)  -> recap on /briefs/, framework notes on /articles/frameworks/

Three "Key news" cards lead the page. data/key_news.json holds the ids picked by the
Breaking publisher ({"ids": ["n-1a2b3c4d5e"]}, the data-src of a row); without fresh picks the newest headlines
in RYZM's own fields come first.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import math
import re
from urllib.parse import urlsplit

import color_cards
import glossary
from pipeline import common, sessions

ROW_RE = re.compile(r'<li\b.*?</li>', re.S)
WIRE_KEY = re.compile(r"n-[0-9a-f]{10}")  # data-src of a row whose source passes on no public address
FIRST = 20          # rows shown before "Show more headlines"
BREAK = 5           # RYZM's own blocks stand after this many headlines, so news comes first
KEY_HOURS = 30      # a pick older than this, against the newest row, is dropped
FOCUS = ("Rates", "Funding", "FX", "Credit", "Korea", "Policy")
CATEGORIES = ("Rates", "Funding", "FX", "Credit", "Korea", "Equities", "Tech", "Crypto", "Commodities", "Policy")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
TITLE = "Market news on US rates, dollar funding, FX and Korea"
# Names a reader may look for. The word is what the search box gets, so the count is what the reader then sees.
TOPICS = ("Nvidia", "Samsung", "SK hynix", "Micron", "TSMC", "OpenAI", "Apple", "Tesla", "Microsoft", "Google", "Amazon", "Broadcom",
          "Chips", "China", "Japan", "Taiwan", "Iran", "Israel", "Russia", "Ukraine", "Cuba", "Venezuela", "India", "Canada", "Mexico",
          "Fed", "ECB", "Bank of Korea", "Bank of Japan", "Treasury", "Pension", "Inflation", "Tariffs", "Jobs", "Oil", "Gold", "Copper", "Bitcoin")
# A figure with its unit: 24.8%, 25bp, $3.2 billion, 1,480 won
NUMBER = re.compile(r"(?<![\w.,])(?:[$€£¥]\s?)?\d[\d,]*(?:\.\d+)?(?:%|\s?(?:bps?|percent|percentage points?|million|billion|trillion)\b(?:\s(?:won|yen|yuan|euros?)\b)?|\s(?:won|yen|yuan)\b)"
                    r"|(?<![\w.,])[$€£¥]\d[\d,]*(?:\.\d+)?(?:(?:bn|tn|m)\b)?")


def one(pattern, text, default=""):
    m = re.search(pattern, text, re.S)
    return m.group(1).strip() if m else default


def between(text, start, end):
    """The block from one marker to the next, or '' when a marker is missing."""
    i = text.find(start)
    j = text.find(end, i + len(start)) if i >= 0 else -1
    return text[i + len(start):j].strip() if j >= 0 else ""


def when(stamp, near):
    """'Dec 20, 03:42 KST' as a date. The year is not published, so the one closest to `near` is used."""
    m = re.match(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{2}):(\d{2})", stamp)
    found = []
    for year in (near.year - 1, near.year, near.year + 1):
        try:
            found.append(datetime(year, MONTHS.index(m.group(1)) + 1, *(int(g) for g in m.groups()[1:])))
        except (AttributeError, ValueError):  # not a stamp, or Feb 29 in a common year
            continue
    return min(found, key=lambda day: abs(day - near)) if found else None


def original(address):
    """(link, site) when the row stores the publisher's own address, or None.

    Most rows reach RYZM through a news wire that does not pass on the address. Those name the outlet only."""
    url = html.unescape(address or "")
    try:
        parts = urlsplit(url)
        site = re.sub(r"^www\.", "", (parts.hostname or "").rstrip("."))
    except ValueError:
        return None
    if parts.scheme != "https" or "." not in site or re.search(r"(?:^|\.)(?:saveticker\.com|ryzm\.app)$", site) or re.search(r'[\s<>"]', url):
        return None
    if re.search(r"(?:^|&)(?:mod=|syn-)", parts.query):  # feed tracking, not part of the address
        url = url.split("?", 1)[0]
    return html.escape(url), html.escape(site)


def original_link(address):
    found = original(address)
    return '<p class="n-orig"><a href="%s" target="_blank" rel="noopener">Read the original at %s</a></p>' % found if found else ""


def before_view(text, link, end=""):
    """The link belongs to the reported facts, so it goes above the RYZM view, or to the end when there is none."""
    view = re.search(r'\s*<p class="(?:b-view|ryzm-view)">', text)
    at = view.start() if view else len(text) - len(end)
    return text[:at].rstrip() + "\n" + link + text[at:]


def link_cards(feed):
    """The same link at the end of each Feed card on /updates/."""
    def card(m):
        link = original_link(one(r'<article\b[^>]*data-src="([^"]*)"', m[0]))
        return before_view(m[0], link, "</article>") if link else m[0]
    return re.sub(r'<article class="card"(?:(?!<article\b).)*?</article>', card, feed, flags=re.S)


def rows_of(home):
    """Every Breaking row as a dict. Text stays as published (already escaped HTML)."""
    body = between(home, '<ul class="breaking-list">', "</ul>")
    rows = []
    for li in ROW_RE.findall(body):
        details = one(r'<details class="b-more">(.*)</details>', li)
        row = {
            "id": one(r'data-src="([^"]*)"', li),
            "stamp": one(r'class="b-time">([^<]+)', li),
            "tag": one(r'class="tag [a-z]+">([^<]+)', li),
            "head": one(r"<summary>(.*?)</summary>", details) if details else one(r'class="b-head">([^<]+)', li),
            "more": details.split("</summary>", 1)[1].strip() if "</summary>" in details else "",
            "source": one(r'class="b-src">([^<]+)', li),
        }
        if not row["head"] or ", " not in row["stamp"]:
            raise ValueError("Unreadable Breaking row: %s" % li[:120])
        row["day"], row["clock"] = row["stamp"].replace(" KST", "").split(", ", 1)
        rows.append(row)
    if not rows:
        raise ValueError("The Breaking list is empty")
    if len(re.findall(r"<li\b", body)) != len(rows):  # an unclosed row would swallow the next story
        raise ValueError("A Breaking row is not closed")
    seen = set()
    for row in rows:
        # The address of a row stays the same when newer stories push it down.
        # A row from the news wire already carries this address as its id, never the wire's own link.
        key = row["id"] if WIRE_KEY.fullmatch(row["id"]) else "n-" + hashlib.sha1((row["id"] or row["stamp"] + row["head"]).encode("utf-8")).hexdigest()[:10]
        while key in seen:
            key += "x"
        seen.add(key)
        row["key"] = key
    return rows


def hours_behind(row, newest, now=None):
    a = when(newest["stamp"], now or datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=9))
    b = when(row["stamp"], a) if a else None
    return (a - b).total_seconds() / 3600 if b else 0


def key_rows(rows, picks, count=3):
    """Indexes of the key headlines: the publisher's fresh picks, then RYZM's own fields, then the newest."""
    fresh = [i for i, r in enumerate(rows) if hours_behind(r, rows[0]) <= KEY_HOURS]
    chosen = []
    for pick in picks:
        chosen += [i for i in fresh if pick and (rows[i]["id"] == pick or rows[i]["id"].endswith("#" + pick))]
    chosen += [i for i in fresh if rows[i]["tag"] in FOCUS] + fresh + list(range(len(rows)))
    return list(dict.fromkeys(chosen))[:count]


def load_picks(root):
    """A missing or broken picks file must never stop a news deploy."""
    try:
        ids = json.loads((root / "data/key_news.json").read_text(encoding="utf-8")).get("ids") or []
        return [i for i in ids if isinstance(i, str)]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def tag(name):
    return '<span class="n-tag">%s</span>' % name


def plain(text):
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def marked(head):
    """The first two figures of a headline stand out. The words stay as published."""
    left = 2
    parts = re.split(r"(<[^>]*>|&#?\w+;)", head)  # never inside a tag or a character code
    for i in range(0, len(parts), 2):
        parts[i], made = NUMBER.subn(r'<mark class="num">\g<0></mark>', parts[i], count=left) if left else (parts[i], 0)
        left -= made
    return "".join(parts)


def topic_row(rows, most=5, least=3):
    """The names that most of the headlines on this page are about. Each one fills the search box."""
    texts = [" ".join(plain(r[k]) for k in ("tag", "head", "source")).lower() for r in rows]  # the text news.js searches
    found = []
    for i, name in enumerate(TOPICS):
        word = name.lower()
        word = word[:-1] if name in ("Chips", "Tariffs") else word
        hits = sum(word in t for t in texts)
        # A word that also sits inside other words ("oil" in "turmoil") would fill the list with other stories.
        if hits >= least and hits == sum(bool(re.search(r"\b" + re.escape(word), t)) for t in texts):
            found.append((-hits, i, name, word))
    if not found:
        return ""
    return '<div class="n-topics" role="group" aria-label="Names in the news"><b>In the news</b>%s</div>\n' % "".join(
        '<button type="button" data-q="%s"><span>%s</span> <i>%d</i></button>' % (word, name, -hits) for hits, _, name, word in sorted(found)[:most])


def key_card(row, newest):
    stamp = row["clock"] if row["day"] == newest["day"] else row["day"]
    return color_cards.card("#" + row["key"], row["tag"], row["head"], cat=row["tag"], stamp=stamp, note=row["source"])


def list_row(i, row):
    extra = ' class="n-late"' if i >= FIRST else ""
    moment = when(row["stamp"], datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=9))
    line = """<time%s>%s</time>%s<strong>%s</strong><span class="n-src">%s</span>""" % (
        ' datetime="%s+09:00"' % moment.strftime("%Y-%m-%dT%H:%M") if moment else "",
        row["clock"], tag(row["tag"]), marked(row["head"]), row["source"])
    link = original_link(row["id"])
    if not row["more"]:
        if link:
            line = line.replace('<span class="n-src">%s</span>' % row["source"],
                                '<span class="n-src"><a href="%s" target="_blank" rel="noopener">%s</a></span>' % (original(row["id"])[0], row["source"]))
        return '<li%s id="%s" data-cat="%s" tabindex="-1"><div class="n-line">%s</div></li>' % (extra, row["key"], row["tag"], line)
    view = "RYZM view" if 'class="b-view"' in row["more"] else "Details"
    return """<li%s id="%s" data-cat="%s"><details><summary class="n-line">%s<span class="n-open">%s</span></summary>
<div class="n-body">%s</div></details></li>""" % (extra, row["key"], row["tag"], line, view, before_view(row["more"], link) if link else row["more"])


def day_list(rows, block=""):
    """The rows by day, with RYZM's own blocks after the first few."""
    out, day = [], None
    for i, row in enumerate(rows):
        if row["day"] != day:
            day = row["day"]
            late = " n-late" if i >= FIRST else ""
            out.append('<li class="n-day%s"><h2 data-day="%s">%s</h2></li>' % (late, day, day))
        out.append(list_row(i, row))
        if block and i == min(BREAK, len(rows)) - 1:
            out.append('<li class="n-break">\n%s\n</li>' % block)
    return "\n".join(out)


STAMP_RE = re.compile(r'\s*<span class="ticker-item ticker-stamp">([^<]*)</span>')


def whole_sentences(text, limit=150):
    """The first whole sentences of a text that fit in a card, at least one: a card never cuts a sentence with dots."""
    ends = [m.end(1) for m in re.finditer(r"([.!?])\s+(?=[A-Z0-9$&])", text)
            if not re.search(r"(?:\b[A-Z]|\b(?:vs|No|St|Mr|Ms|Dr|Inc|Corp|Co|Ltd|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec))\.$", text[:m.end(1)])]
    fit = [end for end in ends + [len(text)] if len(html.unescape(text[:end])) <= limit]
    return text[:fit[-1] if fit else (ends + [len(text)])[0]]


def ryzm_strip(home):
    """Yesterday's close and the newest brief, one line each."""
    links = []
    hero = between(home, "<!-- home-hero -->", "<!-- /home-hero -->")
    take = one(r'<p class="hh-take">(.*?)</p>', hero)
    close = one(r'<p class="hh-src">Sources: <a href="([^"]+)"', hero)
    if take and close:
        links.append(("Market recap", close, whole_sentences(take)))
    brief = between(home, "<!-- home-latest-brief -->", "<!-- /home-latest-brief -->")
    href, head = one(r'class="panel-feature" href="([^"]+)"', brief), one(r"<h2>(.*?)</h2>", brief)
    if href and head:
        links.append(("Latest brief", href, head))
    if not links:
        return ""
    return '<div class="n-ours">%s</div>' % "\n".join(
        '<a href="%s"><span>%s</span><strong>%s</strong></a>' % (href, label, text) for label, href, text in links)


STAR = '<svg viewBox="0 0 24 24" width="20" height="20" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="m12 3.6 2.6 5.4 5.9.8-4.3 4.1 1 5.9-5.2-2.8-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z"/></svg>'

# The fixed place beside the prices: it never covers a number. What the dates and the rounding mean opens under it.
PRICE_ROW = """<div class="n-prices">
<div class="n-ticker" id="n-ticker" role="region" tabindex="0" aria-label="Market snapshot">%s</div>
<button type="button" class="tk-more" id="tk-more" aria-label="Show more prices" hidden><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>
%s
</div>
"""
PRICE_LINKS = """<div class="tk-links"><details class="info"><summary aria-label="About dates and rounding">i</summary><div class="info-pop">
@when@<p><strong>Dates.</strong> SOFR comes out on the next business day, so its date is often one day behind the other official numbers.</p>
<p><strong>Changes.</strong> The number after a price is its move since the previous trading day at the same source. Rates move in bp, and 1bp is 0.01 percentage point. ON RRP moves in billions of dollars.</p>
<p><strong>Rounding.</strong> Percent changes here have one decimal. A Market Close keeps the digits of its source, so +0.97% there is +1.0% here.</p>
@won@<p class="tk-in"><a href="/start/#terms">Glossary</a> <a href="/tools/#sources">Sources</a></p>
</div></details><p><a href="/start/#terms">Glossary</a><a href="/tools/#sources">Sources</a></p></div>"""


# update_ticker.yahoo_basis writes one of these three words behind the USD/KRW price
WON = {"delayed": "This is a delayed quote. A Korea Close uses the 15:30 Seoul price.",
       "weekend": "This is the last price before the weekend. A Korea Close uses the 15:30 Seoul price.",
       "Seoul close": "This is the 15:30 Seoul price, the same moment a Korea Close uses."}


def price_links(ticker):
    when, won = STAMP_RE.search(ticker), re.search(r'<strong>USD/KRW</strong>.*?class="tk-basis">([^<]+)<', ticker)
    won = WON.get(won[1]) if won else None
    return PRICE_LINKS.replace("@when@", "<p>%s</p>\n" % when[1] if when else "").replace(
        "@won@", '<p><strong>USD/KRW.</strong> %s <a href="/tools/#usd-krw">See each USD/KRW price</a></p>\n' % won if won else "")


NO_MOVE = r"^[+-](?=[0.]*(?:bp|bn|%)$)"  # zero has no sign


def quote_basis(ticker):
    """Every number says what it is: an official daily figure, a close or a delayed quote. The time of the last check is in the note."""
    ticker = STAMP_RE.sub("", ticker)
    ticker = re.sub(r'(<span class="ticker-item"><strong>(?:US\w+|SOFR|ON RRP)</strong>[^<]*<em>[^<]*</em>)(</span>)',
                    r'\1 <small class="tk-basis">official</small>\2', ticker)
    ticker = re.sub(r'<span class="ticker-item"><strong>([^<]+)</strong>',
                    lambda m: '<span class="ticker-item"><strong><span class="tk-term" title="%s">%s</span></strong>' % (html.escape(glossary.TERM[m[1]]), m[1])
                    if m[1] in glossary.TERM else m[0], ticker)
    return ticker


def load_history(root):
    """The daily readings behind the price row, by label. A bad file or reading must never stop a news deploy."""
    out = {}
    try:
        for s in json.loads((root / "data/snapshot_history.json").read_text(encoding="utf-8"))["series"]:
            readings = {}
            for h in s["history"]:
                try:
                    value = float(h["value"])
                    if math.isfinite(value):
                        readings[datetime.strptime(h["date"], "%Y-%m-%d").date()] = value
                except (ValueError, KeyError, TypeError):
                    continue
            try:
                read = datetime.fromisoformat(s["last_success"]).astimezone(timezone.utc)
            except (ValueError, KeyError, TypeError):
                read = None
            held = [d for d in s.get("held") or [] if isinstance(d, str)]  # days the source itself no longer gives
            out[s["label"]] = {"key": s["key"], "unit": s["unit"], "read": read, "held": held, "readings": readings}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return out


def no_session(key, day):
    """A day on which this series has no reading for certain. On Good Friday US yields can still come out, so it is not one."""
    clock = sessions.RULES[key][0] if key in sessions.RULES else "FX"
    if not sessions.trades(key, day):
        return True
    if clock == "FX":
        return (day.month, day.day) in ((1, 1), (12, 25))
    if clock != "NY":
        return False
    columbus = day.month == 10 and day.weekday() == 0 and 8 <= day.day <= 14
    return columbus or (day.month, day.day) == (11, 11) or (day in sessions.nyse_holidays(day.year) and not (day.weekday() == 4 and day.month in (3, 4)))


def change(label, shown, day, history, now=None):
    """(text, day before) for the move since the previous trading day, or None when that day is missing or unsure."""
    series = history.get(label)
    number = re.search(r"-?\d[\d,]*(?:\.\d+)?", shown)
    iso = common.label_to_iso(day, (now or datetime.now(timezone.utc) + timedelta(hours=9)).strftime("%Y-%m-%d"))
    if not series or not number or not iso:
        return None
    unit, readings, today = series["unit"], series["readings"], datetime.strptime(iso, "%Y-%m-%d").date()
    before = max((d for d in readings if d < today), default=None)
    # A missing session would turn the move of two days into one, and can even turn its sign.
    if before is None or (today - before).days > 7 or not all(
            no_session(series["key"], before + timedelta(days=i)) for i in range(1, (today - before).days)):
        return None
    old, new = readings[before], float(number[0].replace(",", ""))
    if unit == "bp":
        text = "%+dbp" % round((new - old) * 100)
    elif unit == "pct":
        # A price stored while its day was still running, or kept after the source dropped it, is not the end of that day.
        ended = datetime(before.year, before.month, before.day, common.fx_close_hour(before), tzinfo=timezone.utc)
        if old <= 0 or not series["read"] or series["read"] < ended or before.isoformat() in series["held"]:
            return None
        text = "%+.1f%%" % ((new / old - 1) * 100)
    elif unit == "usd_bn":
        exact, places = readings.get(today), len(number[0].partition(".")[2])
        if exact is None or "%.*f" % (places, exact) != number[0]:
            return None  # only the rounded number so far, or two sources that do not agree
        text = "%+.2fbn" % (exact - old)  # the row shows $12bn for 11.539
    else:
        return None
    return re.sub(NO_MOVE, "", text), "%s %d" % (MONTHS[before.month - 1], before.day)


def with_changes(ticker, history, now=None):
    """Each price with its move since the previous reading. KOSPI brings its own from the price source."""
    def item(m):
        own = re.search(r"\s([+-]\d+(?:\.\d+)?%)$", m["value"])
        if own:
            move, value = '<span class="tk-ch">%s</span>' % re.sub(NO_MOVE, "", own[1]), m["value"][:own.start()]
        else:
            found = change(html.unescape(m["label"]), m["value"], m["day"], history, now)
            if not found:
                return m[0]
            move, value = '<span class="tk-ch" title="Change from %s">%s</span>' % (found[1], found[0]), m["value"]
        return "%s%s %s <em>%s</em>" % (m["start"], value, move, m["day"])
    return re.sub(r'(?P<start><span class="ticker-item"><strong>(?:<span[^>]*>)?(?P<label>[^<]+)(?:</span>)?</strong> )(?P<value>[^<]+?) <em>(?P<day>[^<]+)</em>', item, ticker)


def render(home, state, picks, total, history=None):
    rows = rows_of(home)
    newest = rows[0]
    raw = between(home, "<!-- ticker -->", "<!-- /ticker -->")
    ticker = with_changes(quote_basis(raw), history or {})
    used = {r["tag"] for r in rows}
    chips = '<button type="button" class="chip" data-cat="All" aria-pressed="true">All</button>' + "".join(
        '<button type="button" class="chip" data-cat="%s" aria-pressed="false">%s</button>' % (c, c)
        for c in CATEGORIES if c in used)
    cards = "\n".join(key_card(rows[i], newest) for i in key_rows(rows, picks))
    compass = state.get("compass") or {}
    dial = html.escape((state.get("regime") or {}).get("label") or "") if compass else ""
    dial_card = """<a class="side-dial" href="/regime-dial/"><span>%s</span><strong>%s</strong><em>See why</em></a>
""" % ("Regime Dial, last reading" if compass.get("stale") else "Regime Dial now", dial) if dial else ""
    more = ('<button type="button" class="n-more" id="n-more" hidden>Show more headlines</button>'
            if len(rows) > FIRST else "")
    ours = ryzm_strip(home)
    side = """<aside class="n-side" aria-label="RYZM">
%s<a class="side-ryzm" href="/about/"><img src="/assets/img/brand/ryzm-card.webp" width="696" height="582" alt="RYZM, an illustrated character"><span><strong>Frameworks, not forecasts. <i>Korea as the early signal.</i></strong><em>Meet RYZM</em></span></a>
</aside>""" % dial_card
    # On a computer the recap and the brief stand above the list, on a phone after its first headlines (news.css shows one of the two).
    low = ours.replace('class="n-ours"', 'class="n-ours ours-low"') + "\n" + side if ours else side
    return """<h1 class="sr-only">%s</h1>
<noscript><style>.n-tools,.n-chips,.n-topics{display:none!important}.news-home .n-line{padding-right:18px}</style></noscript>
<p class="n-intro">US rates, the dollar and what they mean for Korea</p>
%s<div class="n-bar">
<div class="n-chips" role="group" aria-label="Filter headlines by topic">%s</div>
<div class="n-tools"><label class="n-search"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="m20 20-4.5-4.5"/></svg>
<span class="sr-only">Search headlines</span><input type="search" id="n-q" placeholder="Search headlines" autocomplete="off"></label>
<button type="button" class="n-saved" id="n-saved" aria-pressed="false" aria-label="Saved headlines">%s<span class="cnt">0</span></button></div>
</div>
%s<section class="n-keys" aria-labelledby="key-title">
<div class="n-head"><h2 id="key-title">Key news</h2><p>Updated %s</p></div>
<div class="keys">
%s
</div>
</section>
%s
<section aria-label="Latest headlines">
<ul class="news-list">
%s
</ul>
<p class="n-none" id="n-none" role="status" hidden></p>
<div class="n-foot">%s<a href="/updates/">All %d updates</a></div>
</section>""" % (TITLE, PRICE_ROW % (ticker, price_links(raw)) if 'class="ticker-item"><strong>' in ticker else "", chips, STAR, topic_row(rows), newest["stamp"], cards, ours.replace('class="n-ours"', 'class="n-ours ours-top"'),
                  day_list(rows, low), more, total)


def insert(path, anchor, block, after=False):
    """Add a block to a built page. A page whose markup moved on is left alone."""
    if not block or not path.is_file():
        return False
    page = path.read_text(encoding="utf-8")
    if page.count(anchor) != 1 or block in page:
        return False
    i = page.index(anchor) + (len(anchor) if after else 0)
    path.write_text(page[:i] + block + page[i:], encoding="utf-8", newline="\n")
    return True


def moved(title, note, items):
    """A plain titled block: (heading, text, small label) per item. Text is already escaped."""
    cells = "\n".join("<li>%s<strong>%s</strong><p>%s</p></li>" % (
        "<span>%s</span>" % label if label else "", head, text) for head, text, label in items)
    return """<section class="moved">
<div class="mv-head"><h2>%s</h2>%s</div>
<ul>
%s
</ul>
</section>
""" % (title, "<p>%s</p>" % note if note else "", cells)


def recap(root):
    """The daily recap and the dates to watch, from the same file that fills the source home page."""
    try:
        hero = json.loads((root / "data/home_hero.json").read_text(encoding="utf-8"))
        e = lambda value: html.escape(str(value))
        take = hero["recap"]["take"]
        links = " · ".join('<a href="%s">%s</a>' % (e(x["href"]), e(x["label"])) for x in hero["recap"]["sources"])
        today = [(e(x["head"]), e(x["text"]), "What moved") for x in hero["recap"]["signal"]]
        today += [(e(x["tag"]), e(x["text"]), "What to ignore") for x in hero["recap"]["noise"]]
        watch = [(e(x["head"]), e(x["if"]), e(x["when"])) for x in hero["watch"]["items"]]
        return (moved("Market recap", e(hero["pulse"]["asof"]), today)
                .replace("</div>\n<ul>", '</div>\n<p class="mv-take">%s</p>\n<p class="mv-src">%s</p>\n<ul>' % (e(take["text"]), links), 1)
                + moved("What to watch", "Scenarios, not forecasts", watch))
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def front_cards(root):
    """Three color cards at the top of Briefs: the latest US and Korea Close, and the newest brief."""
    try:
        hero = json.loads((root / "data/home_hero.json").read_text(encoding="utf-8"))
        cards = color_cards.close_cards(root, hero["recap"]["sources"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        cards = []
    path = root / "briefs/index.html"
    newest = one(r'<li class="brief-card">(.*?)</li>', path.read_text(encoding="utf-8")) if path.is_file() else ""
    link = re.search(r'<h2><a href="([^"]+)">(.*?)</a></h2>', newest, re.S)
    if link:
        meta = re.findall(r"<span>([^<]+)</span>", newest)
        stamp = meta[0].split(",")[0] if meta else ""
        cards.append(color_cards.card(link[1], "Korea Bridge", link[2], fill="brief", stamp=stamp, note=meta[1] if len(meta) > 1 else ""))
    return '<div class="keys page-keys">\n%s\n</div>\n' % "\n".join(cards) if cards else ""


# Where each framework card goes on reading. A card without an entry stays a plain card.
FRAMEWORK_READS = {
    "Cash is a position": ("/priced-in-map/", "See what is already priced in"),
    "Liquidity plumbing": ("/articles/how-us-dollar-liquidity-sofr-reverse-repo-moves-usd-krw/", "How US dollar liquidity moves USD/KRW"),
    "Korea as canary": ("/articles/why-does-usd-krw-matter-for-global-investors/", "Why USD/KRW matters for global investors"),
    "Credit leads equities": ("/articles/how-the-yield-curve-shapes-global-risk-appetite/", "How the yield curve shapes risk appetite"),
}


def framework_notes(home):
    grid = one(r'(<div class="frameworks-grid">.*</div>)\s*</div>\s*</main>', home)
    items = [(h.strip(), t.strip() + ('</p><p class="mv-go"><a href="%s">%s</a>' % FRAMEWORK_READS[h.strip()] if h.strip() in FRAMEWORK_READS else ""), "")
             for h, t in re.findall(r"<h3>(.*?)</h3>\s*<p>(.*?)</p>", grid, re.S)]
    return moved("Active frameworks", "", items) if items else ""


def market_read(home, dial):
    """The read describes the dial, so it goes when there is no reading, and says so when the reading is old."""
    if not dial:
        return ""
    block = between(home, "<!-- market-read -->", "<!-- /market-read -->").replace('href="#calendar"', 'href="/tools/#calendar"')
    items = [(dt, dd.strip(), "") for dt, dd in re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", block, re.S)]
    return moved("Last market read" if dial.get("stale") else "Market read", one(r'<p class="mr-stamp">(.*?)</p>', block), items) if items else ""


def place_moved_sections(root, home):
    """Extra blocks on two list pages. A page that cannot be read keeps its committed form."""
    done = []
    for path, anchor, block in (
            ("briefs/index.html", '<ul class="brief-list">', lambda: front_cards(root) + recap(root)),
            ("articles/frameworks/index.html", '<div class="lib-tools" id="lib-tools"', lambda: framework_notes(home))):
        try:
            (root / path).read_text(encoding="utf-8")
            extra = block()
        except (OSError, ValueError):
            done.append(False)
            continue
        done.append(insert(root / path, anchor, extra))  # a failed write must stop the build
    return done
