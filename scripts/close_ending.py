"""Deploy-time work on finished pages: the way on from every Close, and the visit counter.

A Close is about fourteen phone screens long and half of that is sources, so few readers
reach the end. One line to the next Close sits right under the numbers, the email form
sits after WHERE THE SIGNAL STOPS, and the next reads sit after the last paragraph.
The committed pages stay as the publisher wrote them.
"""
from datetime import date
import html
import json
from pathlib import Path
import re

import color_cards
import site_chrome

SOURCES = re.compile(r"<h2>Sources</h2>")
SIGNUP = re.compile(r'\s*<aside class="subscribe" aria-label="Email subscription">.*?</aside>', re.S)
NUMBERS_END = re.compile(r"<h2>WHAT CHANGED</h2>", re.I)
READING_END = re.compile(r"<h2>WHERE THE SIGNAL STOPS</h2>", re.I)
CLOSE = re.compile(r"(korea|us)-close-([a-z]+)-(\d{1,2})-(\d{4})")
MONTHS = "january february march april may june july august september october november december".split()
# One standing explainer for each market. The titles come from the pages.
EXPLAINER = {"us": "how-us-treasury-yields-affect-korean-equities", "korea": "understanding-koreas-foreign-investor-flows"}
PROSE = '<div class="prose">'
BLOCKS = "div section article aside header footer ul ol li table blockquote figure details".split()
COUNTER = '<script defer src="/_vercel/insights/script.js"></script>'
VISITS = '<script defer src="/assets/js/visits.js"></script>'
# The counter uses Google Analytics too, so every page links to the notice about it.
FOOTER_END = '<a href="/data/frameworks.json">Frameworks API</a>'
PRIVACY = '<a href="/privacy/">Privacy</a>'


def with_counter(page):
    """The finished page: visits.js before the counter, and the privacy link in the footer."""
    if page.count(COUNTER) == 1 and VISITS not in page:
        page = page.replace(COUNTER, VISITS + "\n" + COUNTER)
    if "</footer>" not in page or PRIVACY in page[page.rindex("<footer"):]:
        return page
    head, mark, tail = page.rpartition(FOOTER_END)
    if mark:
        return head + mark + "\n      " + PRIVACY + tail
    head, mark, tail = page.rpartition("</footer>")  # another footer: the link still has to be there
    return head + '  <div class="footer-fine">' + PRIVACY + "</div>\n" + mark + tail


def closes(root):
    """Published Close pages, newest session first, per market."""
    found = {"us": [], "korea": []}
    for path in (root / "articles").glob("*-close-*/index.html"):
        m = CLOSE.fullmatch(path.parent.name)
        try:
            day = date(int(m[4]), MONTHS.index(m[2]) + 1, int(m[3]))
        except (TypeError, ValueError):  # another kind of page, or no such day
            continue
        found[m[1]].append((day, path.parent.name))
    return {kind: [slug for _, slug in sorted(days, reverse=True)] for kind, days in found.items()}


def close_card(root, slug):
    _, month, day, year = CLOSE.fullmatch(slug).groups()
    return "".join(color_cards.close_cards(root, [{
        "href": "/articles/%s/" % slug, "label": "Close, %s %s" % (month[:3].title(), day)}]))


def brief_card(root):
    item = json.loads((root / "briefs/manifest.json").read_text(encoding="utf-8"))["items"][0]
    day = re.match(r"\d{4}-(\d\d)-(\d\d)", item["date"])
    return color_cards.card(html.escape(item["path"]), "Korea Bridge", html.escape(item["title"]), fill="brief",
                            stamp="%s %d" % (MONTHS[int(day[1]) - 1][:3].title(), int(day[2])), note="Latest brief")


def explainer_card(root, kind):
    path = "articles/%s/index.html" % EXPLAINER[kind]
    title = re.search(r'<h1 class="title">(.*?)</h1>', (root / path).read_text(encoding="utf-8"), re.S)
    return color_cards.card("/articles/%s/" % EXPLAINER[kind], "Framework", title[1].strip(), fill="ledger", note="How it works")


def safe(make, *args):
    """A card that cannot be made is left out. It never stops a news deploy."""
    try:
        return make(*args)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return ""


def next_close(slug, kind, newest):
    """An older Close leads to the newest one of its market, the newest leads to the other market."""
    same, other = newest[kind], newest["korea" if kind == "us" else "us"]
    if same and same[0] != slug:
        return same[0]
    return other[0] if other else ""


def whole(text):
    """Every block opened in this piece of a page is closed in it."""
    return all(len(re.findall(r"<%s[\s>]" % tag, text)) == text.count("</%s>" % tag) for tag in BLOCKS)


def next_line(card):
    """One line of text to the Close on this card."""
    m = re.fullmatch(r'<a class="key"[^>]* href="([^"]+)">.*?<span class="n-tag">([^<]+)</span><time[^>]*>([^<]+)</time>.*?<strong>(.*?)</strong>.*</a>\s*', card, re.S)
    return ('<aside class="close-link" aria-label="Next close"><a href="%s"><span>Latest %s, %s</span> <strong>%s</strong></a></aside>\n\n' % m.groups()) if m else ""


def halfway(text):
    """Where the email form goes: before the heading that follows WHERE THE SIGNAL STOPS. -1 when there is none."""
    heads = list(READING_END.finditer(text))
    at = text.find("<h2", heads[0].end()) if len(heads) == 1 else -1
    return at if at > 0 and whole(text[:at]) and "<!--" not in text else -1


def ended(page, cards, line=""):
    """The page with the next line, the form and the next reads in place, or None when it is not laid out as expected."""
    signup = SIGNUP.findall(page)
    if len(signup) > 1 or page.count(PROSE) != 1 or 'class="close-next"' in page:
        return None
    form = signup[0].strip() if signup else ""
    block = ('<section class="close-next" aria-label="Read next">\n<h2>Read next</h2>\n<div class="keys">\n%s\n</div>\n</section>\n'
             % "\n".join(cards)) if cards else ""
    page = SIGNUP.sub("", page)
    heads = list(SOURCES.finditer(page))
    if not (block or form) or len(heads) != 1:
        return None
    at, start = heads[0].start(), page.rfind(PROSE, 0, heads[0].start())
    if start < 0 or not whole(page[start + len(PROSE):at]):  # the heading must sit directly in the text box
        return None
    text, tail = page[start + len(PROSE):at], page[at:]
    middle = halfway(text) if form else -1
    # the form and the cards go outside the text box, so its type styles stay out of them
    if middle > 0:
        text = text[:middle] + "</div>\n" + form + "\n" + PROSE + "\n" + text[middle:]
    else:
        block += form
    if block:
        tail = "</div>\n" + block + "\n" + PROSE + "\n" + tail
    if line and len(NUMBERS_END.findall(text)) == 1:
        text = NUMBERS_END.sub(lambda m: line + m[0], text)
    return page[:start + len(PROSE)] + text + tail


def end_closes(root):
    newest = closes(root)
    brief = safe(brief_card, root)
    cards = {slug: safe(close_card, root, slug) for slug in (days[0] for days in newest.values() if days)}
    done = 0
    for kind, slugs in newest.items():
        explainer = safe(explainer_card, root, kind)
        for slug in slugs:
            path = root / "articles" / slug / "index.html"
            onward = cards.get(next_close(slug, kind, newest), "")
            try:
                page = ended(path.read_text(encoding="utf-8"), [c for c in (onward, brief, explainer) if c], next_line(onward))
                page = page and page.encode("utf-8")
            except (OSError, ValueError):
                page = None
            if page:
                path.write_bytes(page)  # a failed write must stop the build
                done += 1
    return done


def count_visits(root):
    """Load visits.js before the counter, so a browser that opted out sends nothing."""
    done = 0
    for name, _ in site_chrome.pages(root):
        path = Path(name)
        try:
            page = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        made = with_counter(page)
        if made != page:
            path.write_text(made, encoding="utf-8", newline="\n")
            done += 1
    return done
