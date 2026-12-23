#!/usr/bin/env python3
"""Refresh the home page ticker in index.html from public data sources.

Usage (from the repo root):
  python3 scripts/update_ticker.py            # fetch and write
  python3 scripts/update_ticker.py --dry-run  # print the new block only
  python3 scripts/update_ticker.py --json     # also write data/snapshot.json and
                                              # refresh data/snapshot_history.json
  python3 scripts/update_ticker.py --json-only  # no ticker fetch; rebuild the JSON
                                              # from the ticker already in index.html

The ticker HTML is written exactly as before; --json only adds the JSON files
(scripts/pipeline/snapshot.py). If the JSON step fails, the ticker still updates.

Sources (no API keys):
  US 2Y / 10Y   US Treasury daily par yield curve (CSV); FRED DGS2/DGS10 if Treasury fails
  SOFR          Federal Reserve Bank of New York reference rates API
  ON RRP        Federal Reserve Bank of New York repo operations API
  USD/KRW, KOSPI, DXY   Yahoo Finance chart API (delayed market data)

Each item carries its own as-of date. Market-data items (USD/KRW, KOSPI, DXY) also carry a
tiny basis label, from the quote time Yahoo returns: "Seoul close" (USD/KRW only when the quote
is the 15:30 KST mark), "weekend" (USD/KRW while currency markets are closed: the last price traded on Friday), "close" (KOSPI once the quote is at or after the 15:30 KST close),
otherwise "delayed". Treasury, SOFR and ON RRP keep just their as-of date. The stamp reads
"Prices updated <time> KST"; the Market read block states when the dial was computed.
An item whose source fails keeps its previous value and date from index.html
(carry_over), so a single failed fetch never drops a ticker item;
if fewer than four items are fetched, nothing is written. Only the block between
<!-- ticker --> and <!-- /ticker --> in index.html changes, and the file's
existing line endings are kept. Python 3 standard library only.
"""
import csv
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline import common, sessions  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (compatible; ryzm-ticker/1.0)"}
BLOCK_RE = re.compile(r"(<!-- ticker -->)(.*?)(\s*<!-- /ticker -->)", re.S)


def get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def md(d):
    """'Nov 23' without a leading zero, on any platform."""
    return "%s %d" % (d.strftime("%b"), d.day)


def treasury():
    # Same fetch as the pipeline (Treasury yearly CSV, then current-month CSV, then FRED);
    # the date shown is the source's own date for that row.
    iso, two, ten = common.treasury_latest()
    d = datetime.strptime(iso, "%Y-%m-%d")
    # The label has no year, so last year's archive alone must not pass for today's yield.
    if (datetime.now(KST).replace(tzinfo=None) - d).days > 30:
        raise ValueError("US Treasury yields end on %s" % iso)
    return [("US2Y", "%.2f%%" % two, md(d)),
            ("US10Y", "%.2f%%" % ten, md(d))]


def sofr():
    data = json.loads(get("https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json"))
    r = data["refRates"][0]
    d = datetime.strptime(r["effectiveDate"], "%Y-%m-%d")
    return [("SOFR", "%.2f%%" % float(r["percentRate"]), md(d))]


def rrp():
    start = (datetime.now(KST) - timedelta(days=14)).strftime("%Y-%m-%d")
    data = json.loads(get("https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json?startDate=" + start))
    ops = [o for o in data["repo"]["operations"] if o.get("totalAmtAccepted") is not None]
    ops.sort(key=lambda o: o["operationDate"], reverse=True)
    o = ops[0]
    d = datetime.strptime(o["operationDate"], "%Y-%m-%d")
    bn = float(o["totalAmtAccepted"]) / 1e9
    val = "$%.2fbn" % bn if bn < 10 else "$%.0fbn" % bn
    return [("ON RRP", val, md(d))]


def yahoo_basis(label, quote_ts, gmtoffset):
    """Basis label for a Yahoo quote, from the quote's own timestamp (pure, testable).

    KOSPI: "close" when the quote is at or after the 15:30 close on the exchange clock, else
    "delayed". USD/KRW: "Seoul close" only when the quote is the 15:30 KST mark (15:30-15:34),
    else "delayed". Everything else (DXY) is "delayed"."""
    if label == "USD/KRW" and common.fx_shut(quote_ts):
        return "weekend"  # Yahoo keeps stamping the last price while currency markets are closed
    local = datetime.fromtimestamp(int(quote_ts), timezone(timedelta(seconds=int(gmtoffset or 0))))
    if label == "KOSPI":
        return "close" if (local.hour, local.minute) >= (15, 30) else "delayed"
    if label == "USD/KRW":
        kst = local.astimezone(KST)
        return "Seoul close" if kst.hour == 15 and 30 <= kst.minute < 35 else "delayed"
    return "delayed"


def yahoo(symbol, label, fmt, show_change=False):
    data = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=5d&interval=1d" % symbol))
    m = data["chart"]["result"][0]["meta"]
    price = float(m["regularMarketPrice"])
    # exchange calendar date (gmtoffset), the same rule as pipeline/common.py, so the
    # snapshot date matches the history date for the same session
    d = datetime.fromtimestamp(int(m["regularMarketTime"]), timezone(timedelta(seconds=int(m.get("gmtoffset") or 0))))
    basis = yahoo_basis(label, m["regularMarketTime"], m.get("gmtoffset"))
    if basis == "weekend":  # Yahoo's weekend number is not a trade (Dec 19, 2026: 1,347.0 against a last trade of 1,343.0)
        price = common.last_trade(symbol, common.fx_shut(m["regularMarketTime"]))
    if label == "USD/KRW":
        d = datetime.strptime(common.fx_day(m["regularMarketTime"], m.get("gmtoffset")), "%Y-%m-%d")
    val = fmt.format(price)
    if show_change and m.get("regularMarketChangePercent") is not None:
        val += " %+.1f%%" % float(m["regularMarketChangePercent"])
    return [(label, val, md(d), basis)]


SOURCES = [
    treasury,
    sofr,
    rrp,
    lambda: yahoo("KRW%3DX", "USD/KRW", "{:,.1f}"),
    lambda: yahoo("%5EKS11", "KOSPI", "{:,.2f}", show_change=True),
    lambda: yahoo("DX-Y.NYB", "DXY", "{:.2f}"),
]


def collect():
    items, errors = [], []
    for fn in SOURCES:
        try:
            items.extend(fn())
        except Exception as e:  # one failing source must not block the rest
            errors.append(str(e)[:120])
    return items, errors


ITEM_RE = re.compile(r'<span class="ticker-item"><strong>(.*?)</strong> (.*?) <em>(.*?)</em>'
                     r'(?: <small class="tk-basis">(.*?)</small>)?</span>')


def carry_over(items, raw):
    """Merge fresh items with the ticker already in index.html.

    Keeps the old item order. A label that is missing from the fresh fetch, or comes back with
    an older day or one its market does not trade, keeps its previous value, date and basis. Returns (merged, kept_labels)."""
    today = datetime.now(KST).strftime("%Y-%m-%d")

    def older(label, new, old):   # or a day this market does not trade, while the shown day is a real one
        key, new, old = common.TICKER_KEYS.get(label), common.label_to_iso(new, today), common.label_to_iso(old, today)
        return sessions.is_older(key, new, old) or (sessions.valid_day(key, old) and not sessions.valid_day(key, new))
    m = BLOCK_RE.search(raw)
    old = [g for g in ITEM_RE.findall(m.group(2))] if m else []
    fresh = {i[0]: i for i in items}
    merged, kept, seen = [], [], set()
    for label, val, d, basis in old:
        if label in seen:
            continue
        seen.add(label)
        if label in fresh and not older(label, fresh[label][2], d):
            merged.append(fresh[label])
        else:
            merged.append((label, val, d, basis) if basis else (label, val, d))
            kept.append(label)
    merged += [value for label, value in fresh.items() if label not in seen]
    return merged, kept


def render(items, nl, now=None):
    def one(label, val, d, basis=""):
        # the basis label goes after </em> so the date stays the first <em> (dashboard.js and
        # pipeline/common.read_ticker both read value text, then <em> date)
        tag = ' <small class="tk-basis">%s</small>' % basis if basis else ""
        return ('      <span class="ticker-item"><strong>%s</strong> %s <em>%s</em>%s</span>'
                % (label, val, d, tag))
    now = now or datetime.now(KST)
    when = "%s %s KST" % (md(now), now.strftime("%H:%M"))
    # A static snapshot, not a scrolling marquee: one set of items plus an update stamp.
    lines = (['      <span class="ticker-label">Market snapshot</span>']
             + [one(*i) for i in items]
             + ['      <span class="ticker-item ticker-stamp">Prices updated %s</span>' % when])
    return nl + nl.join(lines)


def write_json_snapshot():
    """data/snapshot.json + history, parsed from the ticker now in index.html."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from pipeline import snapshot
        r = snapshot.refresh(fetch=True)
        for e in r.get("errors", []):
            print("history source error:", e, file=sys.stderr)
        for w in r.get("warnings", []):
            print(w, file=sys.stderr)
        print("SNAPSHOT_JSON_%s" % ("OK" if r["ok"] else "FAILED"))
    except Exception as e:  # the ticker must never fail because of the JSON step
        print("SNAPSHOT_JSON_FAILED", str(e)[:160], file=sys.stderr)


def main():
    dry = "--dry-run" in sys.argv
    if "--json-only" in sys.argv:
        if dry:
            print("DRY_RUN: JSON snapshot unchanged")
            return 0
        write_json_snapshot()
        return 0
    items, errors = collect()
    for e in errors:
        print("source error:", e, file=sys.stderr)
    distinct = len({item[0] for item in items})
    if distinct < 4:
        print("ABORT: only %d ticker items fetched; index.html unchanged" % distinct)
        return 1
    raw = open(INDEX, "rb").read().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    if raw.count("<!-- ticker -->") != 1 or raw.count("<!-- /ticker -->") != 1 or not BLOCK_RE.search(raw):
        print("ABORT: expected one ticker block in index.html")
        return 1
    items, kept = carry_over(items, raw)
    for label in kept:
        print("source failed or older, kept previous value:", label, file=sys.stderr)
    block = render(items, nl)
    if dry:
        print(block)
        return 0
    new, n = BLOCK_RE.subn(lambda m: m.group(1) + block + m.group(3), raw, count=1)
    if n != 1:
        print("ABORT: ticker markers not found in index.html")
        return 1
    if new != raw:
        open(INDEX, "wb").write(new.encode("utf-8"))
        print("TICKER_UPDATED %d items" % len(items))
    else:
        print("TICKER_UNCHANGED")
    if "--json" in sys.argv:
        write_json_snapshot()
    return 0


if __name__ == "__main__":
    sys.exit(main())
