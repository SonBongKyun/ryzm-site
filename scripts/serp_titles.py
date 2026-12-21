"""Search-result titles for the deploy copy (2026-12-21).

Search Console showed close pages at positions 5 to 7 for queries like "kospi close november 26 2026"
with no clicks. Their titles said only "Korea Close | November 26, 2026". This step rewrites the
<title>, og:title and twitter:title of every close page in the deployment copy so the title carries
the searched words and the day's index move taken from the page's own description:

    KOSPI Close Nov 25, 2026: Falls 6.16% to 4,697.51 · RYZM
    US Stock Market Close Nov 27, 2026: S&P 500 Rises 1.60% · RYZM

When no move can be read, the title keeps the searched words without a number. Other dated
articles whose title runs past 65 characters lose the " | <date>" part so the topic is not cut.
The source pages and the publishers are not touched. Run from the site root: python3 scripts/serp_titles.py
"""
import html
import re
import sys
from pathlib import Path

MONTHS = {"january": "Jan", "february": "Feb", "march": "Mar", "april": "Apr", "may": "May", "june": "Jun",
          "july": "Jul", "august": "Aug", "september": "Sep", "october": "Oct", "november": "Nov", "december": "Dec"}
UP = r"rose|gained|jumped|climbed|added|rallied|surged|soared|rebounded|advanced|edged up|lifted|pushed|sent|up"
DOWN = r"fell|lost|dropped|slipped|dipped|declined|slid|sank|tumbled|plunged|edged down|dragged|down"
NUM = r"([\d,]+\.\d+)"
PCT = r"([\d.]+) ?(?:percent|%)"
OTHER = r"KOSDAQ|Kosdaq|Nasdaq|Dow|Russell|Philadelphia|KOSPI 200"


def _verb(word):
    return "Rises" if re.fullmatch(UP, word) else "Falls"


def move(index, text):
    """(verb, percent, level or None) for the first clear move of the index in the text, else None."""
    name = re.escape(index)
    patterns = (
        (rf"{name} closed (flat) at {NUM}", lambda m: ("Flat", None, m[2])),
        (rf"{name} closed at {NUM}, (up|down) [\d,.]+ points \(([+-]?[\d.]+)%\)",
         lambda m: (_verb(m[2]), m[3].lstrip("+-"), m[1])),
        (rf"{name} closed at {NUM}, (up|down) {PCT}", lambda m: (_verb(m[2]), m[3], m[1])),
        (rf"{name} (?:closed |was )?(up|down) {PCT} at {NUM}", lambda m: (_verb(m[1]), m[2], m[3])),
        (rf"{name}(?:(?!{OTHER})[^,;]){{0,45}}? close (up|down) {PCT} at {NUM}", lambda m: (_verb(m[1]), m[2], m[3])),
        (rf"(?:the )?{name} ({UP}|{DOWN})(?: another)? {PCT}(?: to {NUM})?", lambda m: (_verb(m[1]), m[2], m[3])),
        (rf"({UP}|{DOWN}) the {name} {PCT}(?: to {NUM})?",
         lambda m: ("Falls" if m[1] == "dragged" else "Rises", m[2], m[3])),
    )
    # The first sentence that names the index (a lead like "Stock markets were open." comes first sometimes).
    first = next((part for part in re.split(r"(?<=[.!?])\s", text) if index in part), "")
    for number, (pattern, pick) in enumerate(patterns):
        if number >= 5 and "intraday" in first:
            continue  # "fell 2% intraday but closed up 1%": only the closing phrases above are safe
        m = re.search(pattern, first)
        if m:
            return pick(m)
    return None


def close_title(slug, description):
    m = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)-(\d{1,2})-(\d{4})$", slug)
    if not m:
        return None
    day = "%s %d, %s" % (MONTHS[m[1]], int(m[2]), m[3])
    if slug.startswith("korea-"):
        found = move("KOSPI", description)
        if not found:
            return "KOSPI Close %s: Korea Market Recap · RYZM" % day
        verb, pct, level = found
        if verb == "Flat":
            return "KOSPI Close %s: Flat at %s · RYZM" % (day, level)
        return "KOSPI Close %s: %s %s%%%s · RYZM" % (day, verb, pct, " to %s" % level if level else "")
    if slug.startswith("us-"):
        found = move("S&P 500", description)
        if not found:
            return "US Stock Market Close %s: S&P 500, Nasdaq, Dow · RYZM" % day
        verb, pct, _level = found
        if verb == "Flat":
            return "US Stock Market Close %s: S&P 500 Flat · RYZM" % day
        return "US Stock Market Close %s: S&P 500 %s %s%% · RYZM" % (day, verb, pct)
    return None


def short_title(title):
    """Drop " | <Month D, YYYY>" from a long dated title so the topic shows in full."""
    if len(title) <= 65:
        return None
    new = re.sub(r" \| [A-Z][a-z]+ \d{1,2}, \d{4}(?= · RYZM$)", "", title)
    return new if new != title else None


def set_title(page, title):
    safe = html.escape(title, quote=True)
    page = re.sub(r"<title>[^<]*</title>", lambda _m: "<title>%s</title>" % safe, page, count=1)
    for attr in ('property="og:title"', 'name="twitter:title"'):
        page = re.sub(r'(<meta %s content=")[^"]*(")' % attr, lambda m: m[1] + safe + m[2], page, count=1)
    return page


def rewrite(root):
    changed = 0
    for path in sorted((root / "articles").glob("*/index.html")):
        page = path.read_text(encoding="utf-8")
        old = re.search(r"<title>([^<]*)</title>", page)
        desc = re.search(r'<meta name="description" content="([^"]*)"', page)
        if not old:
            continue
        slug = path.parent.name
        title = None
        if "close" in slug and desc:
            title = close_title(slug, html.unescape(desc[1]))
        if title is None:
            title = short_title(html.unescape(old[1]))
        if title and title != html.unescape(old[1]):
            path.write_text(set_title(page, title), encoding="utf-8", newline="\n")
            changed += 1
    return changed


if __name__ == "__main__":
    print("serp titles: %d pages" % rewrite(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()))
