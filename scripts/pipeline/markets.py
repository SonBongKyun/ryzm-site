#!/usr/bin/env python3
"""Write data/markets.json: index levels, FX and commodities for the right-hand Markets rail.

    python3 scripts/pipeline/markets.py           # fetch and write data/markets.json
    python3 scripts/pipeline/markets.py --print   # fetch and print, write nothing

Source: Yahoo Finance chart API (delayed quotes, no key). api/markets.js serves the same
shape live (5-minute CDN cache); this file is the fallback when that fails. Rates (US 2Y, 10Y, SOFR, ON RRP)
are not fetched here: the rail reads them from data/snapshot.json, which the dashboard
refresh already writes from the US Treasury and the New York Fed.

Each item keeps its own as-of date. The daily change is the latest price against the last
daily close before the quote's own session date, so it is never a multi-day move. A symbol
that fails keeps its previous value and date from the old file; if fewer than half of the
symbols are fetched, nothing is written. Python 3 standard library only.
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "markets.json")
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (compatible; ryzm-ticker/1.0)"}

# (group, label, Yahoo symbol, decimals, prefix, suffix)
SYMBOLS = [
    ("Korea", "KOSPI", "^KS11", 2, "", ""),
    ("Korea", "KOSDAQ", "^KQ11", 2, "", ""),
    ("Korea", "USD/KRW", "KRW=X", 1, "", ""),
    ("US", "S&P 500", "^GSPC", 2, "", ""),
    ("US", "Nasdaq", "^IXIC", 2, "", ""),
    ("US", "Dow", "^DJI", 2, "", ""),
    ("US", "VIX", "^VIX", 2, "", ""),
    ("Asia", "Nikkei 225", "^N225", 2, "", ""),
    ("Asia", "Hang Seng", "^HSI", 2, "", ""),
    ("FX and commodities", "DXY", "DX-Y.NYB", 2, "", ""),
    ("FX and commodities", "USD/JPY", "JPY=X", 2, "", ""),
    ("FX and commodities", "Gold", "GC=F", 1, "$", ""),
    ("FX and commodities", "WTI crude", "CL=F", 2, "$", ""),
    ("FX and commodities", "Bitcoin", "BTC-USD", 0, "$", ""),
]


def md(d):
    return "%s %d" % (d.strftime("%b"), d.day)


def fetch(symbol):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1mo&interval=1d" % urllib.parse.quote(symbol)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    meta = res["meta"]
    tz = timezone(timedelta(seconds=int(meta.get("gmtoffset") or 0)))
    price = float(meta["regularMarketPrice"])
    when = datetime.fromtimestamp(int(meta["regularMarketTime"]), tz)
    closes = (res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    prev, spark = None, []
    for ts, c in zip(res.get("timestamp") or [], closes):
        if c is None:
            continue
        if datetime.fromtimestamp(int(ts), tz).date() < when.date():
            prev = float(c)  # last close before the quote's session date
            spark.append(float(c))
    spark.append(price)
    change = None if not prev else (price / prev - 1) * 100
    return price, change, when, [round(v, 4) for v in spark[-23:]]


def fmt(value, decimals, prefix, suffix):
    return "%s%s%s" % (prefix, format(value, ",.%df" % decimals), suffix)


def build(old):
    old_items = {it["symbol"]: it for g in (old or {}).get("groups", []) for it in g["items"]}
    groups, got = {}, 0
    for group, label, sym, dec, pre, suf in SYMBOLS:
        try:
            price, change, when, spark = fetch(sym)
            item = {
                "label": label, "symbol": sym, "value": round(price, 4),
                "display": fmt(price, dec, pre, suf),
                "change_pct": None if change is None else round(change, 2),
                "date": when.date().isoformat(), "date_label": md(when),
                "source": "Yahoo Finance (%s), delayed" % sym,
                "spark": spark,
            }
            got += 1
        except Exception as e:  # keep the last good value with its own date
            print("skip %s: %s" % (sym, e), file=sys.stderr)
            item = old_items.get(sym)
            if not item:
                continue
        groups.setdefault(group, []).append(item)
    if got < len(SYMBOLS) / 2:
        return None, got
    now = datetime.now(KST)
    order = []
    for g, *_ in SYMBOLS:
        if g not in order:
            order.append(g)
    return {
        "version": 1,
        "generated_at": now.isoformat(timespec="minutes"),
        "stamp": "%s %s KST" % (md(now), now.strftime("%H:%M")),
        "note": "Delayed quotes. Change is against the previous session close. Not investment advice.",
        "groups": [{"name": g, "items": groups[g]} for g in order if g in groups],
    }, got


def main():
    old = None
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT, encoding="utf-8"))
        except ValueError:
            old = None
    data, got = build(old)
    if data is None:
        print("ABORT: only %d of %d symbols fetched; data/markets.json unchanged" % (got, len(SYMBOLS)))
        return 2
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    if "--print" in sys.argv:
        print(text)
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print("markets.json: %d of %d symbols (%s)" % (got, len(SYMBOLS), data["stamp"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
