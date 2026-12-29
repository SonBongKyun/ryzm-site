"""Build the deploy copy only. Publishers keep every row and card in the source index.

index.html becomes the news-first home (news_home.py). The Feed cards move to
/updates/ (the latest days) and /updates/2026-12/ (one page a month, updates_pages.py). The recap and the framework notes of the source
page move to /briefs/ and /articles/frameworks/, the market read to /tools/.

The Tools page (/tools/) is written here too, from the home calendar and the
published dashboard state, so both stay current with every deploy. close_ending.py
then puts the next read and the email form at the end of each Close.
"""
from datetime import datetime
import html
import json
from pathlib import Path
import re

import close_ending
import color_cards
import news_home
import page_guides
import reading_aids
import site_chrome
import topics
import update_ticker
import updates_pages


FEED = '<div class="feed">'
END = '<p id="feed-status"'
CSS = '<link rel="stylesheet" href="/assets/css/home.css">'
# the two title fonts load with the page, so the headlines do not change shape while someone reads
FONTS = "\n".join('<link rel="preload" href="/assets/fonts/%s.woff2" as="font" type="font/woff2" crossorigin>' % f for f in ("ryzm-hand", "ryzm-script"))
UPDATES = "/updates/"
SITE = "https://ryzm.app"
URL = SITE + UPDATES
TITLE = "Market updates | RYZM"
DESCRIPTION = "Market headlines, sources and RYZM analysis on rates, funding, FX and Korea."
TOOLS = "/tools/"
TOOLS_TITLE = "Tools | RYZM"
TOOLS_DESCRIPTION = ("RYZM market tools in one place: the Regime Dial, the Priced-In Map, the macro calendar "
                     "and the public ledger of past readings.")


def page_metadata(url, title, description, crumb, parent=None):
    """parent: (name, address) of the page between Home and this one."""
    collection = {
        "@context": "https://schema.org", "@type": "CollectionPage",
        "@id": url, "url": url, "name": title, "description": description,
        "inLanguage": "en-US", "isPartOf": {"@id": SITE + "/#website"},
        "publisher": {"@id": SITE + "/#org"}, "breadcrumb": {"@id": url + "#breadcrumb"},
    }
    breadcrumb = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "@id": url + "#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": n, "name": name, "item": item}
            for n, (name, item) in enumerate([("Home", SITE + "/"), *([parent] if parent else []), (crumb, url)], 1)
        ],
    }
    return f"""<title>{title}</title>
<meta name="description" content="{description}">
<meta name="robots" content="index, follow, max-snippet:-1">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="RYZM">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE}/og-image.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{SITE}/og-image.png">
<script type="application/ld+json">{json.dumps(collection)}</script>
<script type="application/ld+json">{json.dumps(breadcrumb)}</script>"""


def page_bottom(home):
    # Reuse the published bottom signup and footer, never the intro form.
    start = home.index('<aside class="subscribe"', home.index("</main>"))
    return home[start:home.index("</footer>", start) + len("</footer>")]


def shell(meta, styles, header, main, bottom, *, scripts="", body_class=""):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
{meta}
<link rel="icon" type="image/png" href="/assets/img/ryzm-mark.png">
{styles}
{close_ending.COUNTER}
{scripts}
</head>
<body{body_class}>
{header}
<main id="main">
{main}
</main>
{bottom}
</body>
</html>
"""


TIMING = {"US2Y": "Official daily yield", "US10Y": "Official daily yield", "SOFR": "Official rate, published the next business day",
          "ON RRP": "Official result of the day's operation"}
BASIS = {"close": "Daily close", "Seoul close": "Seoul 15:30 KST mark", "delayed": "Delayed quote", "weekend": "Last price before the weekend, currency markets closed"}
# A day is the source's own: 15:59 in Seoul can still be the day before in New York.
ZONE = {"US2Y": "US", "US10Y": "US", "SOFR": "US", "ON RRP": "US", "DXY": "US", "KOSPI": "Seoul", "USD/KRW": "London"}


def won_prices(ticker, read, state, root):
    try:
        return won_table(ticker, read, state or {}, root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""  # the table never stops a news deploy


def won_table(ticker, read, state, root):
    """Every USD/KRW price on the site with its source, its time and how far it is from the last Seoul close, or ""."""
    number = lambda text: float(text.replace(",", ""))  # noqa: E731
    rows, seoul = [], None
    closes = []
    for path in root.glob("articles/korea-close-*/index.html"):
        try:
            closes.append((datetime.strptime(path.parent.name[len("korea-close-"):], "%B-%d-%Y"), path))
        except ValueError:
            continue
    for day, path in sorted(closes, reverse=True)[:3]:
        page = path.read_text(encoding="utf-8")
        head = page_guides.CLOSE_HEAD.search(page)
        lines = re.findall(r"<p>.*?</p>", page[head.end():page.find("<h2", head.end())], re.S) if head else []
        found = [r for p in lines for r in page_guides.close_rows(p) if r[0] == "USD/KRW"]
        if found:
            seoul = number(found[0][1])
            rows.append(('<a href="/articles/%s/">Korea Close</a>' % path.parent.name, found[0][1], "%s %d, 15:30 in Seoul" % (day.strftime("%b"), day.day), "Seoul closing mark, sources in the Close"))
            break
    for label, value, day, basis in update_ticker.ITEM_RE.findall(ticker):
        if label == "USD/KRW":
            when = {"weekend": "%s, last price available on Friday afternoon in New York", "Seoul close": "%s, 15:30 in Seoul"}.get(basis, "%s, delayed quote")
            rows.append(("Ticker and the table above", value, when % day, "Yahoo Finance"))
    for b in (state.get("bubble_map") or {}).get("bubbles") or []:
        if b.get("id") == "krw" and b.get("metric_value") and not b.get("stale"):
            rows.append(('<a href="/priced-in-map/#readings">Priced-In Map</a>', html.escape(b["metric_value"]),
                         html.escape(reading_aids.reading_day(b)) + (", in the map reading of %s" % html.escape(state["as_of"]) if state.get("as_of") else ""), "Yahoo Finance"))
    if len(rows) < 2:
        return ""
    gap = lambda value: "" if seoul is None else "same" if abs(number(value) - seoul) < 0.05 else "%+.1f won" % (number(value) - seoul)  # noqa: E731
    return """<h3 id="usd-krw">Why USD/KRW differs from page to page</h3>
<p class="tbl-note">On weekdays the won trades nearly around the clock, so each price belongs to its own moment. These are the USD/KRW prices RYZM shows now.</p>
<div class="tbl"><table>
<thead><tr><th scope="col">Where</th><th scope="col">Price</th><th scope="col">Against the Seoul close</th><th scope="col">Moment</th><th scope="col">Source</th></tr></thead>
<tbody>
%s
</tbody></table></div>
<p class="tbl-note">The price chart below uses TradingView's own feed, which updates at other times. A brief keeps the price of its own date.</p>
""" % "\n".join('<tr><th scope="row">%s</th><td data-label="Price">%s</td><td data-label="Against the Seoul close">%s</td><td data-label="Moment">%s</td><td data-label="Source">%s</td></tr>' % (
        w, v, "this is the Seoul close" if "Korea Close" in w else gap(v), m, src) for w, v, m, src in rows)


def sources_table(home, root, state=None):
    """Every ticker number with its date, timing and source. The values come from the ticker block itself."""
    try:
        known = json.loads((root / "data/snapshot.json").read_text(encoding="utf-8"))["items"].values()
        known = {item["label"]: item for item in known}
        rows = []
        ticker = news_home.between(home, "<!-- ticker -->", "<!-- /ticker -->")
        read = news_home.one(r'ticker-stamp">(?:Prices )?[Uu]pdated ([^<]+)<', ticker)
        for label, value, day, basis in update_ticker.ITEM_RE.findall(ticker):
            item = known[label]
            rows.append('<tr><th scope="row">%s</th><td data-label="Latest">%s</td><td data-label="As of">%s</td><td data-label="Timing">%s</td>'
                        '<td data-label="Source"><a href="%s" target="_blank" rel="noopener">%s</a></td></tr>' % (
                label, value, day + (" (%s)" % ZONE[label] if label in ZONE else ""), BASIS.get(basis) or TIMING.get(label, "Delayed quote"), html.escape(item["source_url"]), html.escape(item["source"])))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""  # the table never stops a news deploy
    if not rows:
        return ""
    return """<section id="sources">
<h2>Where the numbers come from</h2>
%s<div class="tbl"><table>
<thead><tr><th scope="col">Number</th><th scope="col">Latest</th><th scope="col">As of</th><th scope="col">Timing</th><th scope="col">Source</th></tr></thead>
<tbody>
%s
</tbody></table></div>
%s</section>
""" % ('<p class="tbl-note">RYZM last checked these prices on %s. "As of" is the trading day at the source, in the time zone shown. Percent changes in the price row of the news page have one decimal; a Market Close keeps the digits of its source. SOFR comes out on the next business day, so its date is often one day behind.</p>\n' % read if read else "", "\n".join(rows), won_prices(ticker, read, state, root))


EXAMPLE = """<section class="moved" id="worked-example"><ul>
<li><span>Worked example</span><strong><a href="/tools/korean-stock-weight/">A fund’s Korean stock weight can rise without a single trade</a></strong>
<p>Move USD/KRW and watch the weight change while the fund buys nothing.</p></li>
</ul></section>
"""


def tools_main(home, state, root):
    """Three live cards, then the calendar exactly as published on the home page."""
    start = home.index('<aside id="calendar"')
    calendar = home[start:home.index("</aside>", start)]
    # An empty calendar must never stop an hourly news deploy.
    calendar = calendar[calendar.index('<div class="calendar-card">'):].rstrip() if 'class="calendar-item"' in calendar \
        else '<p class="cal-note">No releases are scheduled right now.</p>'
    # The pipeline may publish no bubbles, no dial, or a kept dial marked stale.
    dial = state.get("compass") or {}
    bubbles = [b for b in (state.get("bubble_map") or {}).get("bubbles") or []
               if not b.get("stale") and isinstance(b.get("tension"), (int, float))]
    bubbles.sort(key=lambda b: -b["tension"])
    top = ", ".join(html.escape("%s %d" % (b.get("short") or b["label"], reading_aids.whole(b["tension"]))) for b in bubbles[:3])
    stamp = html.escape(dial.get("snapshot_stamp") or state.get("as_of") or "")
    dial_text = "The reading is unavailable right now."
    if dial:
        dial_text = "Rate pressure %+.1f, liquidity flow %+.1f on a -50 to +50 scale." % (dial["y"], dial["x"])

    def card(fill, href, kicker, value, text, foot, art):
        return color_cards.card(href, kicker, value, fill=fill, stamp=foot, note=text, art=art, extra=" tool-card")

    cards = "\n".join((
        card("dial", "/regime-dial/", "Regime Dial", html.escape(state["regime"]["label"]) if dial else "No reading",
             ("Last valid reading, data to %s. " % html.escape(dial.get("as_of_data") or "an earlier date") if dial.get("stale") else "") + dial_text,
             "" if dial.get("stale") else stamp, color_cards.dial(dial)),
        card("map", "/priced-in-map/", "Priced-In Map", html.escape(bubbles[0]["label"]) if bubbles else "No scores",
             "Highest tension now. Top scores: %s." % top if bubbles else "Scores are unavailable right now.", stamp, color_cards.tension(bubbles)),
        card("ledger", "/regime/", "Ledger", "Every past reading",
             "Each published dial reading, kept in order. A record, not a forecast.", "Archive", color_cards.history(root)),
    ))
    read = news_home.market_read(home, dial)
    return f"""<div class="tools-hub">
{site_chrome.tabs("tools", "Overview")}
<h1 class="page-title">Tools</h1>
<p class="page-lead">Where the market sits now, what is already priced in, and what is due next.</p>
<div class="keys tool-cards">
{cards}
</div>
{read}{EXAMPLE}<section id="calendar">
<h2>Macro calendar</h2>
{calendar}
</section>
{sources_table(home, root, state)}<section id="markets"></section>
</div>
<script>
(function () {{
  var links = document.querySelectorAll(".sec-tabs a");
  function mark() {{
    var want = location.hash === "#calendar" ? "/tools/#calendar" : "/tools/";
    links.forEach(function (a) {{
      var on = a.getAttribute("href") === want;
      a.classList.toggle("active", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }});
  }}
  mark();
  addEventListener("hashchange", mark);
}})();
</script>"""


SEARCH = """<label class="n-search feed-search"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="m20 20-4.5-4.5"/></svg>
<span class="sr-only">%s</span><input type="search" id="feed-q" placeholder="%s" autocomplete="off"></label>"""


def updates_page(meta, styles, bottom, title, lead, search, filters, feed, *, menu="", days="", onward="", month=""):
    return shell(meta, styles, site_chrome.header("feed"), f"""<div id="feed" class="tab-section tab-active"{month}>
{site_chrome.tabs("feed", "All updates")}
<h1>{title}</h1>
<p class="feed-lead">{lead}</p>
{menu}{SEARCH % (search, search)}
{filters}{days}<p class="feed-count" id="feed-count" role="status" hidden></p>
{feed}
{onward}</div>""", bottom, body_class=' class="tab-mode"',
        scripts="""<script src="/assets/js/refresh.js" defer></script>
<noscript><style>.feed-filters, .feed-search { display: none; }</style></noscript>""")


def write_updates(root, feed, filters, styles, bottom):
    """/updates/ with the latest days and one page for every month. A list that cannot be split stays whole on /updates/."""
    lead = "Most items name the outlet that reported them. Where we have the publisher's address, the item links to the original."
    home = root / "updates"
    home.mkdir(exist_ok=True)
    cards, split = updates_pages.read(feed)
    groups = updates_pages.months(cards)
    latest = updates_pages.latest(cards)
    extra = {"menu": updates_pages.month_menu(groups, None, latest) + "\n", "onward": updates_pages.onward(groups, latest)} if split else {}
    (home / "index.html").write_text(updates_page(
        page_metadata(URL, TITLE, DESCRIPTION, "Market updates"), styles, bottom, "Market updates", lead, "Search all updates",
        filters, updates_pages.feed(latest) if split else feed, **extra), encoding="utf-8", newline="\n")
    for month, own in groups.items():
        name, url = updates_pages.name(month), URL + month + "/"
        (home / month).mkdir(exist_ok=True)
        (home / month / "index.html").write_text(updates_page(
            page_metadata(url, "Market updates, %s | RYZM" % name, "Every RYZM market update from %s: headlines, sources and analysis on rates, funding, FX and Korea." % name,
                          name, ("Market updates", URL)),
            styles, bottom, 'Market updates <span class="feed-when">%s</span>' % name, "%d updates, newest first. Times are KST." % len(own), "Search %s" % name,
            filters, updates_pages.feed(own), menu=updates_pages.month_menu(groups, month) + "\n", days=updates_pages.day_menu(own),
            onward=updates_pages.onward(groups, own, month), month=' data-month="%s"' % month), encoding="utf-8", newline="\n")
    sitemap = root / "sitemap.xml"
    if groups and sitemap.is_file():
        sitemap.write_text(updates_pages.sitemap(sitemap.read_text(encoding="utf-8"), groups), encoding="utf-8", newline="\n")


def build(root):
    page = root / "index.html"
    archive = root / "updates/index.html"
    hub = root / "tools/index.html"
    sheet = root / "assets/css/home.css"
    home = page.read_text(encoding="utf-8")
    if CSS in home:
        months = re.findall(r'href="/(updates/\d{4}-\d\d)/"', archive.read_text(encoding="utf-8")) if archive.is_file() else []
        if not all(path.is_file() and path.stat().st_size for path in (archive, hub, sheet, *(root / m / "index.html" for m in months))):
            raise ValueError("Incomplete home build. Start from the source index.")
        return

    if home.count(FEED) != 1 or home.count(END) != 1:
        raise ValueError("Expected one Feed list and status")
    home = topics.retag(home)
    start = home.index(FEED)
    end = home.index(END, start)
    feed = home[start:end].rstrip()
    if not feed.endswith("</div>") or '<article class="card"' not in feed:
        raise ValueError("Missing or incomplete feed cards")

    feed = news_home.link_cards(feed)
    filters = home[home.index('<div class="feed-filters">'):start]
    before, css = home.split("<style>", 1)
    css, after = css.split("</style>", 1)
    page_styles = "\n".join(re.findall(r'<link [^>]*rel="(?:preconnect|stylesheet)"[^>]*>', before + CSS + after))
    bottom = page_bottom(home)
    state = json.loads((root / "data/dashboard_state.json").read_text(encoding="utf-8"))

    tools = shell(page_metadata(SITE + TOOLS, TOOLS_TITLE, TOOLS_DESCRIPTION, "Tools"), page_styles,
                  site_chrome.header("tools"), tools_main(home, state, root), bottom,
                  scripts='<script src="/assets/js/rail.js" defer></script>')
    news = landing(before, after, news_home.render(home, state, news_home.load_picks(root),
                                                   feed.count('<article class="card"'), news_home.load_history(root)), bottom)
    write_updates(root, feed, filters, page_styles, bottom)
    hub.parent.mkdir(exist_ok=True)
    news_home.place_moved_sections(root, home)
    hub.write_text(tools, encoding="utf-8", newline="\n")
    sheet.write_text(css, encoding="utf-8", newline="\n")
    close_ending.end_closes(root)
    reading_aids.apply(root, state)
    page_guides.apply(root)
    close_ending.count_visits(root)
    news = reading_aids.BAR.sub(rb'\1#f9f4ea"', news.encode("utf-8")).decode("utf-8")
    page.write_text(close_ending.with_counter(news), encoding="utf-8", newline="\n")


def live_graph(m):
    """Search data for the news home: no article list and no fixed date, because neither is on the page."""
    try:
        data = json.loads(m.group(2))
        data["@graph"] = [node for node in data["@graph"] if node.get("@type") != "ItemList"]
        for node in data["@graph"]:
            node.pop("dateModified", None)
        return m.group(1) + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + m.group(3)
    except (ValueError, KeyError, TypeError, AttributeError):
        return m.group(0)


def landing(before, after, main, bottom):
    """The source head (metadata, JSON-LD, icons, analytics) around the news-first body."""
    head = before + CSS + after[:after.index("</head>")]
    head = head.replace('<link rel="stylesheet" href="/assets/css/thumbs.css">\n', "")  # no photos here
    head = head.replace('<script defer src="/assets/js/rail.js"></script>\n', "")
    head = re.sub(r'<script>if \("IntersectionObserver" in window\).*?</script>\n', "", head)
    head = re.sub(r'(<script type="application/ld\+json" id="ryzm-jsonld">)(.*?)(</script>)', live_graph, head, flags=re.S)
    # Restore the first-edition preview in the home footer, not the main menu.
    search_link = '<a href="/search/">Search</a>'
    book_link = '<a href="/book/priced-in/#free-preview">PRICED IN · Free preview</a>'
    if book_link not in bottom and search_link in bottom:
        bottom = bottom.replace(search_link, book_link + "\n      " + search_link, 1)

    return f"""{head.rstrip()}
{FONTS}
<link rel="stylesheet" href="/assets/css/news.css">
<script src="/assets/js/news.js" defer></script>
</head>
<body class="news-home">
{site_chrome.header("feed").replace('href="/" class="active"', 'href="/" class="active" aria-current="page"')}
<main id="main">
{main}
</main>
{bottom}
</body>
</html>
"""


if __name__ == "__main__":
    build(Path.cwd())
