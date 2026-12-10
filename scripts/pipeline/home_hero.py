"""Home hero: "Today's recap" and "What to watch" cards under the ticker.

Content lives in data/home_hero.json. Every number in it must come from the latest
published Close pages or the dashboard data (scripts/tests/test_home_hero.py checks
that each number appears in the item's own sources). Nothing here is a forecast:
the recap states what happened, and the watch lines are conditional scenarios
("If X → Y").

Only the block between <!-- home-hero --> and <!-- /home-hero --> in index.html
changes. When the markers are missing, the block is inserted right before the
intro section.

Refresh when a Close is published (see scripts/CLOSE_PUBLISH.md):

    python3 scripts/pipeline/home_hero.py --from-close <folder or slug>
        Prefills pulse, basis, source links and the KOSPI (or S&P) spark last
        point from that Close. Writes number/event candidates to
        data/home_hero_candidates.json. Does not invent the take, signal/noise
        picks, or the "If X → Y" watch lines (1 to 3, only events from the
        Close's Next section, never from facts.txt) — the publishing agent writes
        those, then renders:

    python3 scripts/pipeline/home_hero.py
    python3 scripts/pipeline/home_hero.py --check

--check fails if the hero is older than the newest published Korea or US Close
in sources/closes/, or if the take does not cite the newest of those Closes.
"""
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "data", "home_hero.json")
CANDIDATES = os.path.join(ROOT, "data", "home_hero_candidates.json")
INDEX = os.path.join(ROOT, "index.html")
CLOSES = os.path.join(ROOT, "sources", "closes")
HISTORY = os.path.join(ROOT, "data", "pipeline", "history_full.json")
MARK_RE = re.compile(r"<!-- home-hero -->.*?<!-- /home-hero -->", re.S)
# Home hero stays compact: the detail blocks are native <details> (closed by default, no JS).
# Items listed here as open are the first N watch events.
OPEN_EVENTS = 0
INTRO_RE = re.compile(r'<section class="intro">')
FOLDER_RE = re.compile(r"^(korea|us)-close-(\d{8})$")
SLUG_RE = re.compile(r"^(korea|us)-close-([a-z]+)-(\d+)-(\d{4})$")
KST = timezone(timedelta(hours=9))
FORBIDDEN = re.compile(
    r"savepick|세이브픽|saveticker|"
    r"(?<![A-Za-z0-9])x\.com|(?<![A-Za-z0-9])twitter\.com",
    re.I,
)
MONTHS = {datetime(2000, m, 1).strftime("%B").lower(): m for m in range(1, 13)}

# Official close lines in the "The close" section, e.g. "KOSPI 5,518.27, up ..."
CLOSE_LINE_RE = re.compile(
    r"\b(KTB 3-year|KTB 10-year|KTB 20-year|KTB 30-year|"
    r"Treasury 10-year|Treasury 2-year|"
    r"USD/KRW|Dollar index|"
    r"KOSPI|KOSDAQ|"
    r"S&P 500|Nasdaq Composite|Dow Jones Industrial Average|"
    r"PHLX Semiconductor Index|Russell 2000|VIX|"
    r"Brent \(February\)|WTI \(January\))"
    r"\s+([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?)",
    re.I,
)
KOSPI_CLOSE_RE = re.compile(
    r"\bKOSPI\s+([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?)\s*,", re.I)
SPX_CLOSE_RE = re.compile(
    r"\bS&P 500\s+([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?)\s*,", re.I)


def e(s):
    return html.escape(s, quote=True)


def _link(href, label, cls=""):
    attrs = []
    if cls:
        attrs.append('class="%s"' % cls)
    if href.startswith("http://") or href.startswith("https://"):
        attrs.append('target="_blank"')
        attrs.append('rel="noopener"')
    attr = (" " + " ".join(attrs)) if attrs else ""
    return '<a%s href="%s">%s</a>' % (attr, e(href), e(label))


def _soon(label, note, cls="hh-soon"):
    return '<span class="%s" role="note">%s <em>%s</em></span>' % (cls, e(label), e(note))


def _fmt(n):
    return "{:,.2f}".format(n)


def _date_label(d):
    return "%s %d, %d" % (d.strftime("%b"), d.day, d.year)


def _short_date(d):
    return "%s %d" % (d.strftime("%b"), d.day)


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


def _close_label_for_href(href):
    """'Korea Close, Dec 10' for /articles/korea-close-december-10-2026/."""
    m = re.search(r"/articles/([^/]+)/?$", href or "")
    if not m:
        return None
    kind, session = _slug_to_kind_date(m.group(1))
    if not kind or not session:
        return None
    return "%s Close, %s" % ("Korea" if kind == "korea-close" else "US", _short_date(session))


def watch_footer(wt):
    """Watch footer 'Dates: ...' derived from the Closes the Watch lines cite.

    Falls back to the stored watch.note when no Watch line cites a Close page.
    """
    labels = []
    for it in wt.get("items") or []:
        for src in it.get("sources") or []:
            lab = _close_label_for_href(src)
            if lab and lab not in labels:
                labels.append(lab)
    if not labels:
        return wt.get("note", "")
    if len(labels) == 1:
        joined = labels[0]
    else:
        joined = ", ".join(labels[:-1]) + ", and " + labels[-1]
    return "Dates: %s. Scenarios, not forecasts." % joined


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
            '          <details class="hh-ev"%s>\n'
            '            <summary><span class="hh-when"><span class="hh-n">%d</span><span>%s</span><em>%s</em></span>'
            '<h3>%s</h3></summary>\n'
            '            <p class="hh-if"><span aria-hidden="true">&#8627;</span> %s</p>\n'
            '          </details>\n'
            '        </li>' % (" open" if i <= OPEN_EVENTS else "", i, e(it["when"]), e(it["kind"]), e(it["head"]), e(it["if"])))

    cta, book = bar["cta"], bar["book"]
    return """<!-- home-hero -->
<section class="home-hero" aria-labelledby="hh-recap-title">
  <div class="hh-nav">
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
      <details class="hh-more">
        <summary><span class="hh-k">Signal</span><span class="hh-k">Noise</span> What moved, and what you can ignore</summary>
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
      </details>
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
        e(wt["title"]), "\n".join(items), e(watch_footer(wt)),
        _link(cta["href"], cta["label"], "hh-cta"), e(cta["note"]),
        _link(book["href"], book["label"], "hh-book") if book.get("href") else _soon(book["label"], book.get("note") or "Coming soon", "hh-soon hh-book"))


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


# ---------------------------------------------------------------------------
# Close ingest: prefill mechanical fields, leave editorial lines alone
# ---------------------------------------------------------------------------

def _parse_meta_txt(text):
    out = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        out[k.strip().lower()] = v.strip()
    return out


def _parse_dt(raw, time_raw=None):
    raw = (raw or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        d = datetime.fromisoformat(raw).date()
        t = (time_raw or "00:00:00").replace("KST", "").strip()
        parts = [int(x) for x in t.split(":") if x]
        while len(parts) < 3:
            parts.append(0)
        return datetime(d.year, d.month, d.day, parts[0], parts[1], parts[2], tzinfo=KST)
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt


def _slug_to_kind_date(slug):
    m = SLUG_RE.match(slug or "")
    if not m:
        return None, None
    month = MONTHS.get(m.group(2))
    if not month:
        return None, None
    return ("%s-close" % m.group(1), date(int(m.group(4)), month, int(m.group(3))))


def _folder_kind_date(name):
    m = FOLDER_RE.match(name or "")
    if not m:
        return None, None
    raw = m.group(2)
    return ("%s-close" % m.group(1), date(int(raw[:4]), int(raw[4:6]), int(raw[6:8])))


def load_close(arg):
    """Load a Close from a QA folder, a sources/closes JSON, or an article slug."""
    arg = os.path.expanduser(arg).rstrip("/")
    facts = ""
    folder = None
    if os.path.isdir(arg) and (os.path.isfile(os.path.join(arg, "post.md")) or
                               os.path.isfile(os.path.join(arg, "meta.txt"))):
        folder = arg
        meta = _parse_meta_txt(open(os.path.join(arg, "meta.txt"), encoding="utf-8").read()
                               if os.path.isfile(os.path.join(arg, "meta.txt")) else "")
        md_path = os.path.join(arg, "post.md")
        markdown = open(md_path, encoding="utf-8").read() if os.path.isfile(md_path) else ""
        facts_path = os.path.join(arg, "facts.txt")
        facts = open(facts_path, encoding="utf-8").read() if os.path.isfile(facts_path) else ""
        kind, session = _folder_kind_date(os.path.basename(arg))
        slug = meta.get("slug") or ""
        if not slug and kind and session:
            prefix = "korea-close" if kind == "korea-close" else "us-close"
            slug = "%s-%s-%d-%d" % (prefix, session.strftime("%B").lower(), session.day, session.year)
        if not kind:
            kind, session = _slug_to_kind_date(slug)
        published = _parse_dt(meta.get("date"), meta.get("time"))
        title = meta.get("title") or ""
    else:
        slug = os.path.basename(arg)
        if slug.endswith(".json"):
            slug = slug[:-5]
        if slug == "index.html":
            slug = os.path.basename(os.path.dirname(arg))
        path = arg if arg.endswith(".json") and os.path.isfile(arg) else os.path.join(CLOSES, slug + ".json")
        if not os.path.isfile(path):
            raise SystemExit("Close not found: %s (looked for %s)" % (arg, path))
        doc = json.load(open(path, encoding="utf-8"))
        slug = doc.get("slug") or slug
        kind = doc.get("kind")
        session = None
        if not kind or not session:
            k2, session = _slug_to_kind_date(slug)
            kind = kind or k2
        published = _parse_dt(doc.get("date"))
        if published and session is None:
            session = published.astimezone(KST).date()
        markdown = doc.get("markdown") or ""
        title = doc.get("title") or ""

    if FORBIDDEN.search(markdown) or FORBIDDEN.search(title):
        raise SystemExit("Refusing a Close that contains a forbidden label (SavePick, X, or similar)")
    if not kind or not session or not slug:
        raise SystemExit("Could not determine kind, date or slug for %s" % arg)
    href = "/articles/%s/" % slug
    if published is None:
        published = datetime(session.year, session.month, session.day, 0, 0, tzinfo=KST)
    return {
        "kind": kind,
        "slug": slug,
        "href": href,
        "title": title,
        "session": session,
        "published": published,
        "markdown": markdown,
        "facts": facts,
        "folder": folder,
        "label": "%s Close, %s" % ("Korea" if kind == "korea-close" else "US", _short_date(session)),
    }


def official_close_level(markdown, series):
    """Official cash close for KOSPI or S&P 500, parsed from the Close body."""
    pat = KOSPI_CLOSE_RE if series == "KOSPI" else SPX_CLOSE_RE
    # Prefer the "The close" section when it exists
    m_sec = re.search(r"^##+\s+the close\s*$", markdown, re.I | re.M)
    body = markdown
    if m_sec:
        rest = markdown[m_sec.end():]
        nxt = re.search(r"^##+\s+", rest, re.M)
        body = rest[:nxt.start()] if nxt else rest
    m = pat.search(body) or pat.search(markdown)
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def history_series(key):
    if not os.path.isfile(HISTORY):
        return []
    doc = json.load(open(HISTORY, encoding="utf-8"))
    for s in doc.get("series") or []:
        if s.get("key") == key:
            return s.get("history") or []
    return []


def build_spark(close, history=None):
    """21-session spark: 20 history points before the session, last point = official close.

    KOSPI history lives in data/pipeline/history_full.json. Same-day history is
    ignored whether it is still delayed or already matches the official close;
    the last point always comes from the Close. Pass history= in tests to inject
    a series. There is no sourced S&P 500 history on the site, so a US Close
    records the official last point only and leaves the full spark for the agent
    if a series is added later.
    """
    if close["kind"] == "korea-close":
        key, series, name = "KOSPI", "KOSPI", "KOSPI"
    else:
        key, series, name = None, "S&P 500", "S&P 500"
    official = official_close_level(close["markdown"], series)
    if official is None:
        return None
    session = close["session"]
    session_s = session.isoformat()
    if not key:
        return {
            "label": "%s close" % name,
            "values": [round(official, 2)],
            "dates": [session_s],
            "official_close": round(official, 2),
            "source_note": "%s is the final close from the US Close. No sourced S&P 500 history is on the site, so this is the last point only." % _short_date(session),
        }
    series_hist = history if history is not None else history_series(key)
    hist = [(p["date"], round(p["value"], 2)) for p in series_hist if p.get("date") < session_s]
    prev = hist[-20:]
    if not prev:
        return None
    dates = [d for d, _ in prev] + [session_s]
    values = [v for _, v in prev] + [round(official, 2)]
    prev_day = date.fromisoformat(prev[-1][0])
    return {
        "label": "%s, last %d sessions" % (name, len(values)),
        "values": values,
        "dates": dates,
        "official_close": round(official, 2),
        "source_note": "20 sessions to %s from data/pipeline/history_full.json; %s is the final close from the %s Close." % (
            _short_date(prev_day), _short_date(session), "Korea" if close["kind"] == "korea-close" else "US"),
    }


def _pulse_for(close):
    session = close["session"]
    date_s = _date_label(session)
    md = close["markdown"] + "\n" + close["facts"]
    if close["kind"] == "korea-close":
        handoff = "Seoul \u2192 NY Handoff"
        asof = "Seoul close, %s" % _short_date(session)
        if re.search(r"15:30|3:30 p\.m\. Seoul", md):
            asof += " 15:30 KST"
        asof += " \u00b7 data delayed"
    else:
        handoff = "NY \u2192 Seoul Handoff"
        asof = "New York close, %s" % _short_date(session)
        if re.search(r"4 p\.m\. ET|16:00 ET|4:00 p\.m\. ET", md, re.I):
            asof += " 16:00 ET"
        asof += " \u00b7 data delayed"
    return {"date": date_s, "handoff": handoff, "asof": asof}


def _extract_close_lines(markdown):
    m_sec = re.search(r"^##+\s+the close\s*$", markdown, re.I | re.M)
    body = markdown
    if m_sec:
        rest = markdown[m_sec.end():]
        nxt = re.search(r"^##+\s+", rest, re.M)
        body = rest[:nxt.start()] if nxt else rest
    out = []
    for m in CLOSE_LINE_RE.finditer(body):
        line = m.group(0)
        # rest of the source line, for context
        end = body.find("\n", m.start())
        raw = body[m.start(): end if end != -1 else m.start() + 200].strip()
        if FORBIDDEN.search(raw):
            continue
        out.append({"label": m.group(1), "value": m.group(2), "context": raw})
    return out


def _extract_next(markdown):
    """Next/Watch events from the Close body (post.md Next section) only.

    facts.txt is never read here: it can list events the author deliberately
    cut from the body (e.g. the Korea Close Dec 10 Huang hearing).
    """
    items = []
    text = markdown or ""
    m_sec = re.search(r"^##+\s+next\s*$|^NEXT\b", text, re.I | re.M)
    if not m_sec:
        return []
    rest = text[m_sec.end():]
    nxt = re.search(r"^##+\s+|^[A-Z][A-Z0-9 /]{3,}:", rest, re.M)
    block = rest[:nxt.start()] if nxt else rest
    for raw in block.splitlines():
        line = raw.strip().lstrip("-").strip()
        if len(line) < 16 or FORBIDDEN.search(line):
            continue
        if re.search(r"^https?://", line):
            continue
        if re.fullmatch(r"\(?verified\)?:?", line, re.I):
            continue
        items.append(line)
    # unique, keep order
    seen, out = set(), []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out


def candidates_from(close, spark):
    href = close["href"]
    numbers = []
    for row in _extract_close_lines(close["markdown"]):
        row = dict(row)
        row["source"] = href
        numbers.append(row)
    next_items = [{"text": t, "source": href} for t in _extract_next(close["markdown"])]
    pub = close["published"].astimezone(KST)
    return {
        "version": 1,
        "note": "Prefill only. The publishing agent writes the take, signal/noise picks and the If X → Y watch lines (1 to 3, only events from the Close body's Next section, never from facts.txt) from these sourced numbers. Not a forecast.",
        "close": {
            "kind": close["kind"],
            "slug": close["slug"],
            "href": href,
            "title": close["title"],
            "session": close["session"].isoformat(),
            "published": pub.isoformat(),
            "label": close["label"],
        },
        "pulse": _pulse_for(close),
        "spark": spark,
        "numbers": numbers,
        "next": next_items,
    }


def listed_closes():
    """Published Korea/US Closes in sources/closes, newest first."""
    out = []
    if not os.path.isdir(CLOSES):
        return out
    for name in os.listdir(CLOSES):
        if not name.endswith(".json"):
            continue
        path = os.path.join(CLOSES, name)
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        slug = doc.get("slug") or name[:-5]
        kind = doc.get("kind")
        if kind not in ("korea-close", "us-close"):
            k2, _ = _slug_to_kind_date(slug)
            kind = k2
        if kind not in ("korea-close", "us-close"):
            continue
        published = _parse_dt(doc.get("date"))
        _, session = _slug_to_kind_date(slug)
        if published is None and session:
            published = datetime(session.year, session.month, session.day, tzinfo=KST)
        if published is None:
            continue
        if session is None:
            session = published.astimezone(KST).date()
        out.append({
            "kind": kind,
            "slug": slug,
            "href": "/articles/%s/" % slug,
            "session": session,
            "published": published,
            "label": "%s Close, %s" % ("Korea" if kind == "korea-close" else "US", _short_date(session)),
        })
    out.sort(key=lambda c: (c["published"], c["session"], c["slug"]), reverse=True)
    return out


def latest_of(kind, closes=None):
    closes = listed_closes() if closes is None else closes
    for c in closes:
        if c["kind"] == kind:
            return c
    return None


def _basis_key(kind):
    return "korea_close" if kind == "korea-close" else "us_close"


def freshness_errors(data=None, closes=None):
    """Return human-readable reasons the hero is behind the newest published Close."""
    if data is None:
        data = json.load(open(DATA, encoding="utf-8"))
    closes = listed_closes() if closes is None else closes
    errors = []
    basis = data.get("basis") or {}
    for kind, key in (("korea-close", "korea_close"), ("us-close", "us_close")):
        latest = latest_of(kind, closes)
        if not latest:
            continue
        have = basis.get(key) or ""
        if have.rstrip("/") + "/" != latest["href"]:
            errors.append("%s is %s but the newest published Close is %s" % (
                key, have or "(missing)", latest["href"]))
    # The take must cite the newest Close the hero claims as its basis
    newest = closes[0] if closes else None
    if newest:
        take_sources = (data.get("recap") or {}).get("take", {}).get("sources") or []
        if newest["href"] not in take_sources:
            errors.append("the take does not cite the newest Close (%s); rewrite the editorial lines" % newest["href"])
    return errors


def check(data=None):
    errors = freshness_errors(data)
    if errors:
        for err in errors:
            print("STALE: %s" % err, file=sys.stderr)
        return False
    print("HOME_HERO fresh")
    return True


def _apply_close(data, close, spark):
    """Update mechanical fields only. Editorial take/signal/noise/watch stay as-is."""
    kind_key = _basis_key(close["kind"])
    pub = close["published"].astimezone(KST)
    data["basis"][kind_key] = close["href"]
    who = "Korea Close" if close["kind"] == "korea-close" else "US Close"
    data["basis"]["as_of"] = "%s, %02d:%02d KST (%s publication)" % (
        _date_label(close["session"]), pub.hour, pub.minute, who)
    data["pulse"] = _pulse_for(close)
    # Source chips: newest Close first, then the other session if we have it
    other_key = "us_close" if kind_key == "korea_close" else "korea_close"
    chips = [{"label": close["label"], "href": close["href"]}]
    other_href = (data.get("basis") or {}).get(other_key)
    if other_href:
        other = next((c for c in listed_closes() if c["href"] == other_href), None)
        if other:
            chips.append({"label": other["label"], "href": other["href"]})
        else:
            # keep the existing chip if the href is already listed
            for s in (data.get("recap") or {}).get("sources") or []:
                if s.get("href") == other_href:
                    chips.append(s)
                    break
    data["recap"]["sources"] = chips
    if spark and spark.get("values") and len(spark["values"]) > 1:
        attached = False
        for item in data.get("recap", {}).get("signal") or []:
            sp = item.get("spark")
            if not sp:
                continue
            label = (sp.get("label") or "") + " " + (spark.get("label") or "")
            if "KOSPI" in label or "S&P" in label:
                item["spark"] = {
                    "label": spark["label"],
                    "values": spark["values"],
                    "dates": spark["dates"],
                    "source_note": spark["source_note"],
                }
                attached = True
                break
        if not attached:
            # leave spark on candidates only; the agent attaches it to a signal line
            pass
    return data


def _dump_json(path, obj):
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    if os.path.isfile(path):
        old = open(path, encoding="utf-8").read()
        if old == text or old.rstrip("\n") == text:
            return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def from_close(arg, data_path=None, candidates_path=None):
    """Prefill mechanical hero fields from a Close. Does not write index.html."""
    data_path = data_path or DATA
    candidates_path = candidates_path or CANDIDATES
    close = load_close(arg)
    spark = build_spark(close)
    data = json.load(open(data_path, encoding="utf-8"))
    _apply_close(data, close, spark)
    cand = candidates_from(close, spark)
    json_changed = _dump_json(data_path, data)
    _dump_json(candidates_path, cand)
    print("HOME_HERO_FROM_CLOSE slug=%s kind=%s json_changed=%s official_close=%s" % (
        close["slug"], close["kind"], json_changed,
        (spark or {}).get("official_close")))
    print("  candidates: %s (%d numbers, %d next items)" % (
        os.path.relpath(candidates_path, ROOT), len(cand["numbers"]), len(cand["next"])))
    print("  Editorial lines (take, signal, noise, watch) are not written. Fill them from the candidates, then run:")
    print("    python3 scripts/pipeline/home_hero.py")
    print("    python3 scripts/pipeline/home_hero.py --check")
    return {"close": close, "spark": spark, "json_changed": json_changed, "data": data, "candidates": cand}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--check" in argv:
        return 0 if check() else 1
    if "--from-close" in argv:
        i = argv.index("--from-close")
        if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
            raise SystemExit("Usage: python3 scripts/pipeline/home_hero.py --from-close <folder or slug>")
        from_close(argv[i + 1])
        return 0
    print("HOME_HERO changed=%s" % build())
    return 0


if __name__ == "__main__":
    sys.exit(main())
