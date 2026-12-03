"""Home hero: "Today's recap" and "What to watch" cards under the ticker.

Content lives in data/home_hero.json. Every number in it must come from the latest published Close
pages or the dashboard data (scripts/tests/test_home_hero.py checks that each number appears in the
item's own sources). Nothing here is a forecast: the recap states what happened, and the watch lines
are conditional scenarios ("If X → Y").

Only the block between <!-- home-hero --> and <!-- /home-hero --> in index.html changes. When the
markers are missing, the block is inserted right before the intro section.

Refresh later (a routine, not wired yet): after a new Close is published, edit data/home_hero.json
(take, signal, noise, watch items, pulse date, spark values) and run
    python3 scripts/pipeline/home_hero.py
Then run the unit tests; they fail when a number is not found in its cited source.
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "data", "home_hero.json")
INDEX = os.path.join(ROOT, "index.html")
MARK_RE = re.compile(r"<!-- home-hero -->.*?<!-- /home-hero -->", re.S)
INTRO_RE = re.compile(r'<section class="intro">')


def e(s):
    return html.escape(s, quote=True)


def _link(href, label, cls=""):
    return '<a%s href="%s">%s</a>' % (' class="%s"' % cls if cls else "", e(href), e(label))


def _soon(label, note, cls="hh-soon"):
    return '<span class="%s" role="note">%s <em>%s</em></span>' % (cls, e(label), e(note))


def _fmt(n):
    return "{:,.2f}".format(n)


def sparkline(sp):
    vals = sp["values"]
    w, h, pad = 132, 36, 3
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pts = []
    for i, v in enumerate(vals):
        x = pad + (w - 2 * pad) * i / (len(vals) - 1)
        y = pad + (h - 2 * pad) * (1 - (v - lo) / span)
        pts.append((round(x, 1), round(y, 1)))
    d = " ".join("%s%s,%s" % ("M" if i == 0 else "L", x, y) for i, (x, y) in enumerate(pts))
    label = "%s: %s to %s, low %s, high %s" % (sp["label"], _fmt(vals[0]), _fmt(vals[-1]), _fmt(lo), _fmt(hi))
    return ('<svg class="hh-spark" viewBox="0 0 %d %d" role="img" aria-label="%s" focusable="false">'
            '<path d="%s" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>'
            '<circle cx="%s" cy="%s" r="3" fill="currentColor"/></svg>') % (w, h, e(label), d, pts[-1][0], pts[-1][1])


def block_html(d):
    r, wt, p, bar = d["recap"], d["watch"], d["pulse"], d["bar"]
    nav = []
    for n in d["nav"]:
        nav.append(_link(n["href"], n["label"]) if n.get("href") else _soon(n["label"], n["note"]))

    signal = []
    for s in r["signal"]:
        spark = ('\n          <div class="hh-chart">%s<span class="hh-chart-cap">%s</span></div>' %
                 (sparkline(s["spark"]), e(s["spark"]["label"]))) if s.get("spark") else ""
        signal.append('        <li><strong>%s</strong><span>%s</span>%s</li>' % (e(s["head"]), e(s["text"]), spark))
    noise = ['        <li><span class="hh-x" aria-hidden="true">&#10005;</span><span><em class="hh-tag">%s</em> %s</span></li>'
             % (e(n["tag"]), e(n["text"])) for n in r["noise"]]
    srcs = " &middot; ".join(_link(s["href"], s["label"]) for s in r["sources"])

    items = []
    for i, it in enumerate(wt["items"], 1):
        items.append(
            '        <li>\n'
            '          <div class="hh-when"><span class="hh-n">%d</span><span>%s</span><em>%s</em></div>\n'
            '          <h3>%s</h3>\n'
            '          <p class="hh-if"><span aria-hidden="true">&#8627;</span> %s</p>\n'
            '        </li>' % (i, e(it["when"]), e(it["kind"]), e(it["head"]), e(it["if"])))

    cta, book = bar["cta"], bar["book"]
    return """<!-- home-hero -->
<section class="home-hero" aria-labelledby="hh-recap-title">
  <div class="hh-nav">
    <a class="hh-brand" href="/"><span class="hh-mark" aria-hidden="true">R</span>RYZM</a>
    <div class="hh-links">%s</div>
  </div>
  <div class="hh-pulse">
    <span class="hh-live"><i aria-hidden="true"></i>Live market pulse</span>
    <span class="hh-date">%s</span>
    <span class="hh-handoff">%s</span>
    <span class="hh-asof">%s</span>
  </div>
  <div class="hh-cards">
    <article class="hh-card hh-recap">
      <div class="hh-head"><h2 id="hh-recap-title">%s</h2><p class="hh-q">%s</p></div>
      <p class="hh-take">%s</p>
      <section class="hh-sec hh-signal" aria-label="Signal">
        <h3><span class="hh-k">Signal</span> What actually moved</h3>
        <ul>
%s
        </ul>
      </section>
      <section class="hh-sec hh-noise" aria-label="Noise">
        <h3><span class="hh-k">Noise</span> What you can ignore</h3>
        <ul>
%s
        </ul>
      </section>
      <p class="hh-src">Sources: %s</p>
    </article>
    <article class="hh-card hh-watch">
      <div class="hh-head"><h2>%s</h2><p class="hh-q">Next up, as conditions</p></div>
      <ol>
%s
      </ol>
      <p class="hh-src">%s</p>
    </article>
  </div>
  <div class="hh-bar">
    %s
    <span class="hh-bar-note">%s</span>
    %s
  </div>
</section>
<!-- /home-hero -->""" % (
        "\n      ".join(nav), e(p["date"]), e(p["handoff"]), e(p["asof"]),
        e(r["title"]), e(r["question"]), e(r["take"]["text"]),
        "\n".join(signal), "\n".join(noise), srcs,
        e(wt["title"]), "\n".join(items), e(wt["note"]),
        _link(cta["href"], cta["label"], "hh-cta"), e(cta["note"]),
        _soon(book["label"], book["note"], "hh-soon hh-book"))


def build(path=None, data=None):
    path = path or INDEX
    if data is None:
        with open(DATA, encoding="utf-8") as f:
            data = json.load(f)
    text = open(path, encoding="utf-8").read()
    block = block_html(data)
    new, n = MARK_RE.subn(lambda _m: block, text, count=1)
    if not n:
        m = INTRO_RE.search(text)
        if not m:
            raise SystemExit("intro section not found; refusing to write")
        new = text[:m.start()] + block + "\n\n" + text[m.start():]
    if new == text:
        return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    return True


if __name__ == "__main__":
    print("HOME_HERO changed=%s" % build())
