#!/usr/bin/env python3
"""Refresh the home page market rail (wide screens only) from free public data.

Usage (from the repo root):
  python3 scripts/update_market_rail.py              # fetch, write data/market_rail.json and the block
  python3 scripts/update_market_rail.py --dry-run    # fetch and print the block; write nothing
  python3 scripts/update_market_rail.py --render-only  # no fetch; re-render the block from the JSON

What it writes
  data/market_rail.json                 the numbers and where each one came from
  index.html                            ONLY the block between <!-- market-rail --> and
                                        <!-- /market-rail -->. When the markers are missing the
                                        block is inserted right before <!-- home-hero -->.

Sources (no API keys, same free sources as scripts/update_ticker.py)
  Indices, stocks, FX, gold, WTI, bitcoin   Yahoo Finance chart API (delayed market data)
  US 2Y / 10Y                               US Treasury daily par yield curve (CSV);
                                            FRED DGS2/DGS10 only if Treasury fails

Rules
  * Every number is fetched; nothing is estimated. The change is last price minus the previous
    daily close on the same exchange calendar. A series that cannot be fetched, or has no
    previous close, is left out. KTB 3Y has no free machine-readable source here, so it is left out.
  * Each row carries its own session date. Rows whose date differs from the rest of their group
    (for example US rows while Seoul has already closed) show that date next to the name.
  * Quotes are delayed reference prices, not recommendations. Nothing here is a forecast.
  * If fewer than MIN_ROWS rows come back, nothing is written.

It never touches the ticker, market-read, ryzm-dash, regime-summary, breaking-list, feed or
data-ryzm-nav markup. Python 3 standard library only.
"""
import html
import json
import os
import re
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
DATA = os.path.join(ROOT, "data", "market_rail.json")
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (compatible; ryzm-market-rail/1.0)"}
MARK_RE = re.compile(r"<!-- market-rail -->.*?<!-- /market-rail -->", re.S)
ANCHOR = "<!-- home-hero -->"
MIN_ROWS = 14
SPARK_SESSIONS = 21
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1mo&interval=1d"
YAHOO_PAGE = "https://finance.yahoo.com/quote/%s/"
TREASURY_PAGE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"

# key, display label, Yahoo symbol, decimals, long name (tooltip)
# "sub" splits a group into labelled halves (currency differs).
GROUPS = [
    {"key": "indices", "title": "Indices", "tone": "mint", "rows": [
        {"key": "KOSPI", "label": "KOSPI", "symbol": "^KS11", "dec": 2, "sub": "Asia \u00b7 Europe", "name": "KOSPI Composite Index"},
        {"key": "KOSDAQ", "label": "KOSDAQ", "symbol": "^KQ11", "dec": 2, "sub": "Asia \u00b7 Europe", "name": "KOSDAQ Composite Index"},
        {"key": "N225", "label": "Nikkei 225", "symbol": "^N225", "dec": 2, "sub": "Asia \u00b7 Europe", "name": "Nikkei 225 Index"},
        {"key": "DAX", "label": "DAX", "symbol": "^GDAXI", "dec": 2, "sub": "Asia \u00b7 Europe", "name": "DAX Performance Index"},
        {"key": "SPX", "label": "S&P 500", "symbol": "^GSPC", "dec": 2, "sub": "US", "name": "S&P 500 Index"},
        {"key": "IXIC", "label": "Nasdaq Comp.", "symbol": "^IXIC", "dec": 2, "sub": "US", "name": "Nasdaq Composite Index"},
        {"key": "DJI", "label": "Dow Jones", "symbol": "^DJI", "dec": 2, "sub": "US", "name": "Dow Jones Industrial Average"},
    ]},
    {"key": "stocks", "title": "Large caps", "aria": "Large-cap benchmark stocks", "tone": "yellow", "rows": [
        {"key": "SAMSUNG", "label": "Samsung Elec.", "symbol": "005930.KS", "dec": 0, "sub": "Korea \u00b7 KRW", "name": "Samsung Electronics (005930)"},
        {"key": "SKHYNIX", "label": "SK hynix", "symbol": "000660.KS", "dec": 0, "sub": "Korea \u00b7 KRW", "name": "SK hynix (000660)"},
        {"key": "NVDA", "label": "NVIDIA", "symbol": "NVDA", "dec": 2, "sub": "US \u00b7 USD", "name": "NVIDIA (NVDA)"},
        {"key": "AAPL", "label": "Apple", "symbol": "AAPL", "dec": 2, "sub": "US \u00b7 USD", "name": "Apple (AAPL)"},
        {"key": "MSFT", "label": "Microsoft", "symbol": "MSFT", "dec": 2, "sub": "US \u00b7 USD", "name": "Microsoft (MSFT)"},
    ]},
    {"key": "fx", "title": "FX & rates", "tone": "sky", "rows": [
        {"key": "USDKRW", "label": "USD/KRW", "symbol": "KRW=X", "dec": 2, "name": "US dollar in Korean won"},
        {"key": "DXY", "label": "Dollar index", "symbol": "DX-Y.NYB", "dec": 2, "name": "US Dollar Index (DXY)"},
        {"key": "US10Y", "label": "US 10Y", "treasury": 10, "name": "US Treasury 10-year par yield"},
        {"key": "US2Y", "label": "US 2Y", "treasury": 2, "name": "US Treasury 2-year par yield"},
    ]},
    {"key": "other", "title": "Gold, oil, BTC", "aria": "Commodities and crypto", "tone": "lilac", "rows": [
        {"key": "GOLD", "label": "Gold", "symbol": "GC=F", "dec": 2, "name": "Gold futures, front month (USD per oz)"},
        {"key": "WTI", "label": "WTI crude", "symbol": "CL=F", "dec": 2, "name": "WTI crude oil futures, front month (USD per bbl)"},
        {"key": "BTC", "label": "Bitcoin", "symbol": "BTC-USD", "dec": 2, "name": "Bitcoin in US dollars"},
    ]},
]
SPARK_SYMBOL = {"key": "KOSPI", "symbol": "^KS11", "label": "KOSPI"}


# --------------------------------------------------------------------------- fetch

def get(url, timeout=20, tries=2):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8")
        except Exception as e:  # retried once, then the row is left out
            last = e
    raise last


def md(d):
    return "%s %d" % (d.strftime("%b"), d.day)


def parse_chart(doc):
    """Yahoo chart JSON -> last price, previous daily close, session date, quote time, closes.

    The previous close is the last daily bar dated before the session date of the quote, on the
    exchange's own calendar (gmtoffset). Without one there is no honest change, so it raises."""
    r = doc["chart"]["result"][0]
    m = r["meta"]
    tz = timezone(timedelta(seconds=int(m.get("gmtoffset") or 0)))
    price = float(m["regularMarketPrice"])
    qt = int(m["regularMarketTime"])
    session = datetime.fromtimestamp(qt, tz).date()
    closes = r["indicators"]["quote"][0].get("close") or []
    bars = [(datetime.fromtimestamp(t, tz).date(), float(c))
            for t, c in zip(r.get("timestamp") or [], closes) if c is not None]
    prior = [b for b in bars if b[0] < session]
    if not prior or prior[-1][1] <= 0:
        raise ValueError("no previous close")
    return {"last": price, "prev": prior[-1][1], "session": session, "quote_ts": qt,
            "bars": bars + ([] if bars and bars[-1][0] == session else [(session, price)])}


def yahoo_row(spec):
    q = parse_chart(json.loads(get(YAHOO % urllib.request.quote(spec["symbol"], safe=""))))
    chg = q["last"] - q["prev"]
    row = {
        "key": spec["key"], "label": spec["label"], "name": spec["name"], "symbol": spec["symbol"],
        "decimals": spec["dec"], "last": round(q["last"], 6), "chg": round(chg, 6),
        "pct": round(chg / q["prev"] * 100, 4), "chg_unit": "pt",
        "date": q["session"].isoformat(), "date_label": md(q["session"]),
        "quote_time": datetime.fromtimestamp(q["quote_ts"], KST).strftime("%Y-%m-%d %H:%M KST"),
        "source": "Yahoo Finance (delayed)", "source_url": YAHOO_PAGE % urllib.request.quote(spec["symbol"], safe=""),
    }
    if spec.get("sub"):
        row["sub"] = spec["sub"]
    return row, q


def treasury_rows(specs):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from pipeline import common
    rows, src = common.treasury_yields()
    days = sorted(rows)
    if len(days) < 2:
        raise ValueError("need two Treasury days")
    d1, d0 = days[-1], days[-2]
    out = []
    for spec in specs:
        i = 0 if spec["treasury"] == 2 else 1
        last, prev = rows[d1][i], rows[d0][i]
        day = datetime.strptime(d1, "%Y-%m-%d").date()
        out.append({
            "key": spec["key"], "label": spec["label"], "name": spec["name"], "decimals": 2,
            "last": round(last, 4), "chg": round((last - prev) * 100, 4), "pct": None, "chg_unit": "bp",
            "date": d1, "date_label": md(day), "quote_time": d1,
            "source": "US Treasury daily par yield curve" if src == "treasury" else "FRED (DGS2, DGS10)",
            "source_url": TREASURY_PAGE,
        })
    return out


def collect(now=None):
    now = now or datetime.now(KST)
    errors, groups, spark = [], [], None
    for g in GROUPS:
        rows = []
        tre = [s for s in g["rows"] if s.get("treasury")]
        by_key = {}
        for spec in g["rows"]:
            if spec.get("treasury"):
                continue
            try:
                row, q = yahoo_row(spec)
                by_key[spec["key"]] = row
                if spec["key"] == SPARK_SYMBOL["key"]:
                    bars = q["bars"][-SPARK_SESSIONS:]
                    spark = {"label": "%s, last %d sessions" % (SPARK_SYMBOL["label"], len(bars)),
                             "symbol": SPARK_SYMBOL["symbol"], "decimals": spec["dec"],
                             "dates": [b[0].isoformat() for b in bars], "values": [round(b[1], 4) for b in bars]}
            except Exception as e:
                errors.append("%s: %s" % (spec["key"], str(e)[:100]))
        if tre:
            try:
                for row in treasury_rows(tre):
                    by_key[row["key"]] = row
            except Exception as e:
                errors.append("US yields: %s" % str(e)[:100])
        rows = [by_key[s["key"]] for s in g["rows"] if s["key"] in by_key]
        if rows:
            groups.append({"key": g["key"], "title": g["title"], "aria": g.get("aria") or g["title"],
                           "tone": g["tone"], "rows": rows})
    data = {
        "version": 1,
        "description": "Market rail on the home page (wide screens). Written by scripts/update_market_rail.py; "
                       "every value is fetched, none is estimated. Change = last minus previous daily close.",
        "generated_at": now.strftime("%Y-%m-%dT%H:%M+09:00"),
        "stamp": "%s %s KST" % (md(now), now.strftime("%H:%M")),
        "basis": "delayed",
        "groups": groups,
    }
    if spark:
        data["spark"] = spark
    return data, errors


# --------------------------------------------------------------------------- render

def e(s):
    return html.escape(str(s), quote=True)


def fmt_num(v, dec):
    return "{:,.{d}f}".format(v, d=dec)


def _signed(v, dec):
    s = "{:,.{d}f}".format(abs(v), d=dec)
    if float(s.replace(",", "")) == 0:
        return s, "flat"
    return ("+" if v > 0 else "-") + s, ("up" if v > 0 else "dn")


def row_html(r, show_date):
    dec = r["decimals"]
    last = fmt_num(r["last"], dec)
    name = e(r["label"])
    if show_date:
        name += ' <small class="mq-d">%s</small>' % e(r["date_label"])
    if r["chg_unit"] == "bp":
        chg, cls = _signed(r["chg"], 1)
        cells = ('<td>%s%%</td><td class="mq-bp" colspan="2">%s%s bp</td>'
                 % (last, _glyph_span(cls), chg))
    else:
        chg, cls = _signed(r["chg"], dec)
        pct, _ = _signed(r["pct"], 2)
        cells = ('<td>%s</td><td>%s</td><td>%s%s%%</td>'
                 % (last, chg, _glyph_span(cls), pct))
    tip = "%s. %s. Session %s." % (r["name"], r["source"], r["date_label"])
    return '        <tr class="%s" title="%s"><th scope="row">%s</th>%s</tr>' % (cls, e(tip), name, cells)


def _glyph_span(cls):
    g = {"up": "&#9650;", "dn": "&#9660;"}.get(cls)
    return '<span class="mq-g" aria-hidden="true">%s</span>' % g if g else ""


def group_date(rows):
    """The session date most rows share; ties go to the newest."""
    c = Counter((r["date"], r["date_label"]) for r in rows)
    top = max(c.items(), key=lambda kv: (kv[1], kv[0][0]))[0]
    return top


def sparkline(sp):
    vals = sp["values"]
    w, h, pad = 132, 36, 3
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pts = [(round(pad + (w - 2 * pad) * i / (len(vals) - 1), 1),
            round(pad + (h - 2 * pad) * (1 - (v - lo) / span), 1)) for i, v in enumerate(vals)]
    d = " ".join("%s%s,%s" % ("M" if i == 0 else "L", x, y) for i, (x, y) in enumerate(pts))
    dec = sp.get("decimals", 2)
    label = "%s: %s to %s, low %s, high %s" % (sp["label"], fmt_num(vals[0], dec), fmt_num(vals[-1], dec),
                                                fmt_num(lo, dec), fmt_num(hi, dec))
    return ('<svg class="mq-spark" viewBox="0 0 %d %d" role="img" aria-label="%s" focusable="false">'
            '<path d="%s" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>'
            '<circle cx="%s" cy="%s" r="3" fill="currentColor"/></svg>') % (w, h, e(label), d, pts[-1][0], pts[-1][1])


def _runs(rows):
    """Consecutive rows that share a sub label: [(sub or None, [rows])]."""
    out = []
    for r in rows:
        sub = r.get("sub")
        if out and out[-1][0] == sub:
            out[-1][1].append(r)
        else:
            out.append((sub, [r]))
    return out


def block_html(data):
    parts = []
    for g in data["groups"]:
        rows = g["rows"]
        has_sub = any(r.get("sub") for r in rows)
        body = []
        for sub, run in _runs(rows):
            _, dlabel = group_date(run)
            if sub:
                body.append('        <tr class="mq-sub"><th scope="rowgroup" colspan="4">%s <small class="mq-d">%s</small></th></tr>'
                            % (e(sub), e(dlabel)))
            body.extend(row_html(r, r["date_label"] != dlabel) for r in run)
        cap_date = "" if has_sub else ' <small class="mq-d">%s</small>' % e(group_date(rows)[1])
        chart = ""
        if g["key"] == "indices" and data.get("spark"):
            sp = data["spark"]
            chart = ('\n      <div class="mq-chart">%s<span class="mq-cap">%s</span></div>'
                     % (sparkline(sp), e(sp["label"])))
        parts.append(
            '    <section class="mq-sec mq-%s" aria-label="%s">%s\n'
            '      <table class="mq-t">\n'
            '        <caption><span class="mq-k">%s</span>%s</caption>\n'
            '        <colgroup><col class="mq-c1"><col class="mq-c2"><col class="mq-c3"><col class="mq-c4"></colgroup>\n'
            '        <thead><tr><th scope="col">Name</th><th scope="col">Last</th><th scope="col">Chg</th><th scope="col">%%</th></tr></thead>\n'
            '        <tbody>\n%s\n        </tbody>\n'
            '      </table>\n'
            '    </section>' % (e(g["tone"]), e(g.get("aria") or g["title"]), chart, e(g["title"]), cap_date, "\n".join(body)))
    return ('<!-- market-rail -->\n'
            '<aside class="mq-rail" id="market-rail" aria-label="Market quotes">\n'
            '  <div class="mq-card">\n'
            '    <div class="mq-head"><h2>Markets</h2><span class="mq-stamp">Delayed &middot; %s</span></div>\n'
            '%s\n'
            '    <p class="mq-note">Quotes from Yahoo Finance; US yields from the U.S. Treasury. Delayed; may be revised. '
            'Change is versus the previous daily close. Reference quotes, not recommendations.</p>\n'
            '  </div>\n'
            '</aside>\n'
            '<!-- /market-rail -->') % (e(data["stamp"]), "\n".join(parts))


def apply(text, block):
    new, n = MARK_RE.subn(lambda _m: block, text, count=1)
    if n:
        return new
    i = text.find(ANCHOR)
    if i < 0:
        raise SystemExit("neither market-rail markers nor <!-- home-hero --> found; refusing to write")
    return text[:i] + block + "\n\n" + text[i:]


def write_json(path, obj):
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
        if old == text or old.rstrip("\n") == text:
            return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def build(index=INDEX, data=None):
    with open(DATA, encoding="utf-8") as f:
        data = data or json.load(f)
    with open(index, "rb") as f:
        raw = f.read().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    new = apply(text, block_html(data))
    if nl != "\n":
        new = new.replace("\n", nl)
    if new == raw:
        return False
    with open(index, "wb") as f:
        f.write(new.encode("utf-8"))
    return True


def main():
    dry = "--dry-run" in sys.argv
    if "--render-only" in sys.argv:
        print("MARKET_RAIL_%s" % ("UPDATED" if build() else "UNCHANGED"))
        return 0
    data, errors = collect()
    for err in errors:
        print("source error:", err, file=sys.stderr)
    n = sum(len(g["rows"]) for g in data["groups"])
    if n < MIN_ROWS:
        print("ABORT: only %d rows fetched (need %d); nothing written" % (n, MIN_ROWS))
        return 1
    if dry:
        print(block_html(data))
        return 0
    j = write_json(DATA, data)
    h = build(data=data)
    print("MARKET_RAIL_%s rows=%d json_changed=%s" % ("UPDATED" if h else "UNCHANGED", n, j))
    return 0


if __name__ == "__main__":
    sys.exit(main())
