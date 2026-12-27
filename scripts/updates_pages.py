"""Deploy-time split of the Feed: /updates/ holds the latest whole days, /updates/2026-12/ one full month.

The committed index.html keeps one long Feed list, newest first. build_home.py calls this on the deploy copy:

    cards, whole = read(feed)      every card with its date, or whole=False when the list cannot be split safely
    latest(cards)                  the newest whole days, at least LATEST cards
    months(cards)                  {"2026-12": cards of that month}, newest first

A list this module cannot read stays on /updates/ in one piece, as before. No card is ever dropped.
"""
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

import news_home

LATEST = 100        # /updates/ shows whole days until it holds this many cards
FULL = "January February March April May June July August September October November December".split()
WEEK = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
OPEN = '<article class="card"'
CARD = re.compile(re.escape(OPEN) + r"(?:(?!<article\b).)*?</article>", re.S)


def read(feed, now=None):
    """([(day, card)], True), newest day first. The page prints no year, so it follows from the card above."""
    feed = re.sub(r"<!--.*?-->", "", feed, flags=re.S)  # a card inside a note is not on the page
    found = CARD.findall(feed)
    rest = re.sub(r"\s+", "", CARD.sub("", feed))
    if not found or len(found) != feed.count("<article") or rest != '<divclass="feed"></div>':
        return [], False
    near = now or datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=9)
    days = []
    for card in found:
        stamp = news_home.one(r'class="time">\s*([A-Z][a-z]{2} \d{1,2})\b', card)  # the date is enough, whatever the clock says
        day = news_home.when(stamp + ", 12:00", near - timedelta(days=90))  # the next card is older
        near = day or near
        days.append(day.date() if day else None)
    known = [d for d in days if d]
    if not known:
        return [], False
    last = known[0]                     # a card without a date belongs to the day above it
    for i, day in enumerate(days):
        last = days[i] = day or last
    order = sorted(range(len(found)), key=lambda i: days[i], reverse=True)  # stable: the published order stays within a day
    return [(days[i], card) for i, card in zip(order, named([found[i] for i in order]))], True


def given():
    """Addresses that cards had before 2026-12-27, when the wire's links left the page. Posts elsewhere point to some."""
    try:
        return json.loads((Path(__file__).resolve().parent.parent / "data/update_addresses.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def named(cards):
    """Every card gets an address that stays the same: /updates/2026-12/#u-1a2b3c4d5e."""
    seen, out, old = set(), [], given()
    for card in reversed(cards):        # the oldest of two equal cards keeps its address when a new one is added
        key = old.get(news_home.one(r'data-src="([^"]*)"', card)) or "u-" + hashlib.sha1("|".join(news_home.one(p, card) for p in (r'data-src="([^"]*)"', r'class="time">([^<]*)<', r"<h3>(.*?)</h3>")).encode("utf-8")).hexdigest()[:10]
        while key in seen:
            key += "x"
        seen.add(key)
        out.append(OPEN + ' id="%s"' % key + card[len(OPEN):])
    return out[::-1]


def latest(cards):
    if len(cards) <= LATEST:
        return cards
    last = cards[LATEST - 1][0]
    return [c for c in cards if c[0] >= last]


def months(cards):
    out = OrderedDict()
    for day, card in cards:
        out.setdefault(day.strftime("%Y-%m"), []).append((day, card))
    return out


def name(month):
    return "%s %s" % (FULL[int(month[5:]) - 1], month[:4])


def long_day(day):
    return "%s, %s %d, %d" % (WEEK[day.weekday()], FULL[day.month - 1], day.day, day.year)


def feed(cards):
    """The list with a heading over each day."""
    out, last = ['<div class="feed">'], None
    for day, card in cards:
        if day != last:
            out.append('<h2 class="feed-day" id="d-%s">%s</h2>' % (day.isoformat(), long_day(day)))
            last = day
        out.append(card)
    return "\n".join(out + ["</div>"])


def month_menu(groups, current=None, shown=()):
    """The latest days, then one link per month with its number of updates. data-here: the page already shows all of it."""
    shown = {card for _, card in shown}
    here = ' class="active" aria-current="page"'
    rows = ['<a href="/updates/"%s>Latest days</a>' % ("" if current else here)]
    for month, cards in groups.items():
        rows.append('<a href="/updates/%s/" data-month="%s"%s%s>%s <span>%d</span></a>' % (
            month, month, here if month == current else "", " data-here" if all(card in shown for _, card in cards) else "", name(month), len(cards)))
    return '<div class="feed-months" role="navigation" aria-label="Updates by month">\n%s\n</div>' % "\n".join(rows)


def day_menu(cards):
    """The days of a month that have updates, newest first."""
    days = list(OrderedDict.fromkeys(day for day, _ in cards))
    if len(days) < 3:
        return ""
    return ('<div class="feed-days" role="navigation" aria-labelledby="days-title">\n<p id="days-title">Go to a day</p>\n<div>%s</div>\n</div>\n'
            % "".join('<a href="#d-%s" aria-label="%s %d">%d</a>' % (d.isoformat(), FULL[d.month - 1], d.day, d.day) for d in days))


def onward(groups, cards, current=None):
    """The way on at the end of the list: older days from /updates/, the months before and after from a month."""
    links = []
    if current is None:
        shown = cards[-1][0]
        older = next((day for group in groups.values() for day, _ in group if day < shown), None)
        if older:
            links.append(('/updates/%s/#d-%s' % (older.strftime("%Y-%m"), older.isoformat()), "Older updates, from %s %d" % (FULL[older.month - 1], older.day)))
    else:
        order = list(groups)
        i = order.index(current)
        if i + 1 < len(order):
            links.append(("/updates/%s/" % order[i + 1], "Older: %s" % name(order[i + 1])))
        links.append(("/updates/%s/" % order[i - 1], "Newer: %s" % name(order[i - 1])) if i else ("/updates/", "Latest days"))
    return '<div class="feed-onward" role="navigation" aria-label="More updates">%s</div>\n' % "".join('<a href="%s">%s</a>' % link for link in links) if links else ""


def sitemap(text, groups):
    """The month pages after /updates/. A sitemap without that entry stays as it is."""
    at = re.search(r"<loc>https://ryzm\.app/updates/</loc>.*?</url>", text, re.S)
    if not at:
        return text
    text = re.sub(r"\n  <url>\s*<loc>https://ryzm\.app/updates/\d{4}-\d\d/</loc>.*?</url>", "", text, flags=re.S)
    at = re.search(r"<loc>https://ryzm\.app/updates/</loc>.*?</url>", text, re.S)
    rows = "".join("\n  <url>\n    <loc>https://ryzm.app/updates/%s/</loc>\n    <lastmod>%s</lastmod>\n  </url>" % (month, cards[0][0].isoformat())
                   for month, cards in groups.items())
    return text[:at.end()] + rows + text[at.end():]
