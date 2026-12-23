"""Shared helpers for the RYZM pipeline: paths, JSON I/O, the home-page
ticker parser, public data fetchers and the node-item validator.

Python 3 standard library only. No API keys.
"""
import csv
import io
import json
import math
import os
import re
import tempfile
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "data")
NODES = os.path.join(DATA, "nodes")
LASTGOOD = os.path.join(NODES, "_lastgood")
PIPE = os.path.join(DATA, "pipeline")
INDEX = os.path.join(ROOT, "index.html")
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "ryzm-pipeline/1.0 (+https://ryzm.app)"}
NODE_IDS = ("rates_funding", "global_credit_macro", "asia_early_signal", "crypto_leverage")
WINDOW = 20   # observations for the "1M" change used by the compass
WEEK = 5      # observations for the "1W" change and the ghost needle
KEEP = 260    # history points kept per series (about one year of sessions)


_HEAD_TAG = re.compile(
    r"""<(link)\b[^>]*>|<(script)\b[^>]*>.*?</script>""",
    re.I | re.S,
)
_HEAD_ASSET = re.compile(r"""\b(?:href|src)\s*=\s*["']([^"']+)["']""", re.I)


def inject_head(head, snippet):
    """Insert ``snippet`` before ``</head>``, skipping any <link> or <script>
    whose href or src is already in ``head``. Page-specific <style> blocks and
    tags without href/src are always kept. The same snippet can be applied
    twice without duplicating assets."""
    have = {m.group(1) for m in _HEAD_ASSET.finditer(head)}
    kept = []
    pos = 0
    text = snippet
    for m in _HEAD_TAG.finditer(text):
        # Only consume leading tags (and the whitespace between them).
        gap = text[pos:m.start()]
        if gap.strip():
            break
        tag = m.group(0)
        asset = _HEAD_ASSET.search(tag)
        if asset and asset.group(1) in have:
            pos = m.end()
            continue
        kept.append(tag)
        if asset:
            have.add(asset.group(1))
        pos = m.end()
    rest = text[pos:].lstrip("\n")
    parts = kept + ([rest] if rest.strip() else [])
    out = "\n".join(parts)
    if out and not out.endswith("\n"):
        out += "\n"
    if "</head>" not in head:
        raise ValueError("head is missing </head>")
    return head.replace("</head>", out + "</head>", 1)



def now_kst():
    return datetime.now(KST)


def iso_now():
    return now_kst().isoformat(timespec="minutes")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def history_rows(path, key):
    """Only absence starts a history. A read or format error must stop replacement."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        return []
    rows = doc.get(key) if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Invalid history: {path}")
    return rows


def upsert_reading(path, reading):
    """Only a missing file starts a history. Do not lose entries on a failed read.

    The pipeline records ISO timestamps in KST. A delayed replay must not
    replace a later correction to the same snapshot. Return None if stale.
    """
    entries = history_rows(path, "entries")
    stamp = reading["snapshot_stamp"]
    if any(row.get("snapshot_stamp") == stamp and
           (row.get("recorded_at") or "") > (reading.get("recorded_at") or "") for row in entries):
        return None
    return [row for row in entries if row.get("snapshot_stamp") != stamp] + [reading]


def write_json(path, obj):
    """Atomic write so a crash never leaves half a file behind."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def get(url, timeout=25, ua=None):
    req = urllib.request.Request(url, headers=ua or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


# ---------------------------------------------------------------- ticker
MONTHS = {m: i + 1 for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
TICKER_KEYS = {"US2Y": "US2Y", "US10Y": "US10Y", "SOFR": "SOFR", "ON RRP": "ONRRP",
               "USD/KRW": "USDKRW", "KOSPI": "KOSPI", "DXY": "DXY"}
TICKER_ITEM_RE = re.compile(
    r'<span class="ticker-item"><strong>([^<]+)</strong>\s*([^<]*?)\s*<em>([^<]+)</em>')


def read_ticker(text=None):
    """Parse the MARKET SNAPSHOT block of index.html.

    Returns ({key: {"label", "display", "value", "date_label"}}, "Nov 27 15:40 KST")."""
    if text is None:
        try:
            text = open(INDEX, encoding="utf-8").read()
        except OSError:
            return {}, None
    block = re.search(r"<!-- ticker -->(.*?)<!-- /ticker -->", text, re.S)
    if not block:
        return {}, None
    out = {}
    for label, rest, d in TICKER_ITEM_RE.findall(block.group(1)):
        key = TICKER_KEYS.get(label.strip())
        m = re.search(r"-?[\d,]+(?:\.\d+)?", rest)
        if key and m:
            out[key] = {"label": label.strip(), "display": rest.strip(),
                        "value": float(m.group(0).replace(",", "")), "date_label": d.strip()}
    stamp = re.search(r"[Uu]pdated ([^<]+)</span>", block.group(1))
    return out, (stamp.group(1).strip() if stamp else None)


def label_to_iso(mon_day, ref_iso):
    """'Nov 27' -> ISO date, using the year of a nearby reference date."""
    try:
        mon, day = mon_day.split()
        y = int(ref_iso[:4])
        # A nearby exchange close can be on either side of New Year.
        gap = MONTHS[mon] - int(ref_iso[5:7])
        if gap > 6:
            y -= 1
        elif gap < -6:
            y += 1
        return datetime(y, MONTHS[mon], int(day)).date().isoformat()
    except Exception:
        return None


# ---------------------------------------------------------------- sources
TREASURY_BASE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates"


def treasury_urls(year):
    """Official Treasury par yield curve CSVs for one calendar year, best first.

    The old daily-treasury-rates.csv/<year>/all?... endpoint now returns 404 (the site
    moved to static files). The per-year archive file is current through the latest
    published day; current-month.csv is a second route to the same rows.
    """
    urls = ["%s/daily-treasury-rate-archives/par-yield-curve-rates-%d.csv" % (TREASURY_BASE, year)]
    if year == now_kst().year:
        urls.append("%s/current-month/par-yield-curve/csv/current-month.csv" % TREASURY_BASE)
    return urls


def parse_treasury_csv(text):
    """Treasury par yield CSV text -> {ISO date: (2Y, 10Y)}. Rows without both values are skipped."""
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        try:
            d = datetime.strptime((r.get("Date") or "").strip(), "%m/%d/%Y").strftime("%Y-%m-%d")
            two, ten = float(r["2 Yr"]), float(r["10 Yr"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 < two < 25 and 0 < ten < 25:
            out[d] = (two, ten)
    return out


def treasury_rows():
    """{ISO date: (2Y, 10Y)} from Treasury for this year and last, or {} if both fail."""
    rows = {}
    for year in (now_kst().year, now_kst().year - 1):
        for url in treasury_urls(year):
            try:
                got = parse_treasury_csv(get(url, timeout=30))
            except Exception:
                continue
            if got:
                rows.update(got)
                break
    return rows


def fred_treasury_rows():
    """Fallback: the same par yields via FRED (DGS2, DGS10), on dates both series have."""
    two, ten = dict(fred("DGS2")), dict(fred("DGS10"))
    return {d: (two[d], ten[d]) for d in sorted(set(two) & set(ten))}


def treasury_yields():
    """(rows, source): Treasury first, FRED only if Treasury returned nothing."""
    rows = treasury_rows()
    if rows:
        return rows, "treasury"
    try:
        rows = fred_treasury_rows()
    except Exception as e:
        raise RuntimeError("no US Treasury yield data: Treasury empty, FRED failed (%s)" % str(e)[:80])
    if not rows:
        raise RuntimeError("no US Treasury yield data from Treasury or FRED")
    return rows, "fred"


def treasury_latest():
    """(ISO date, 2Y, 10Y) for the newest day with both values, in the source's own date."""
    rows, _ = treasury_yields()
    d = max(rows)
    return d, rows[d][0], rows[d][1]


def treasury():
    rows, _ = treasury_yields()
    days = sorted(rows)
    return [(d, rows[d][0]) for d in days], [(d, rows[d][1]) for d in days]


def sofr():
    data = json.loads(get("https://markets.newyorkfed.org/api/rates/secured/sofr/last/%d.json" % KEEP))
    return sorted((r["effectiveDate"], float(r["percentRate"])) for r in data["refRates"])


def rrp():
    start = (now_kst() - timedelta(days=380)).strftime("%Y-%m-%d")
    data = json.loads(get("https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json?startDate=" + start))
    out = {}
    for o in data["repo"]["operations"]:
        if o.get("totalAmtAccepted") is None:
            continue
        d = o["operationDate"]
        out[d] = out.get(d, 0.0) + float(o["totalAmtAccepted"]) / 1e9
    return sorted(out.items())


def is_weekend(iso):
    return bool(iso) and datetime.strptime(iso[:10], "%Y-%m-%d").weekday() > 4


def fx_close_hour(day):
    """17:00 in New York as a UTC hour: 21 in US summer time (second Sunday of March to first Sunday of November)."""
    first = lambda month: date(day.year, month, 7) - timedelta(days=(date(day.year, month, 7).weekday() + 1) % 7)  # noqa: E731
    return 21 if first(3) + timedelta(days=7) <= day < first(11) else 22


def fx_shut(ts):
    """When currency markets closed on Friday, if this time falls in that weekend. None while they are open."""
    utc = datetime.fromtimestamp(int(ts), timezone.utc)
    turn = fx_close_hour(utc.date())
    if utc.weekday() == 5 or (utc.weekday() == 4 and utc.hour >= turn) or (utc.weekday() == 6 and utc.hour < turn):
        friday = utc.date() - timedelta(days=utc.weekday() - 4)
        return datetime(friday.year, friday.month, friday.day, fx_close_hour(friday), tzinfo=timezone.utc)
    return None


def fx_day(ts, offset=0):
    """The trading day of a live currency quote (YYYY-MM-DD). Yahoo keeps stamping the current time on a
    quote while the market is closed, so a weekend belongs to Friday and Sunday evening to Monday."""
    shut = fx_shut(ts)
    if shut:
        return shut.strftime("%Y-%m-%d")
    utc = datetime.fromtimestamp(int(ts), timezone.utc)
    if utc.weekday() == 6:
        return (utc + timedelta(days=1)).strftime("%Y-%m-%d")
    return datetime.fromtimestamp(int(ts), timezone(timedelta(seconds=int(offset or 0)))).strftime("%Y-%m-%d")


def last_trade(symbol, shut):
    """The last 15-minute price in the two hours before currency markets closed. A weekend quote is not a trade."""
    data = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=5d&interval=15m" % symbol,
                          ua={"User-Agent": "Mozilla/5.0 (compatible; ryzm-pipeline/1.0)"}))
    res, end = data["chart"]["result"][0], shut.timestamp()
    bars = [(ts, c) for ts, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if c is not None and end - 7200 <= ts < end]
    if not bars:
        raise ValueError("no Friday price for the weekend")
    return float(max(bars)[1])


class Rows(list):
    """[(date, value)] plus `gaps`: days the source lists without a value."""

    def __init__(self, rows=(), gaps=()):
        super().__init__(rows)
        self.gaps = frozenset(gaps)


def final_quote(meta, day, off):
    """The quote of `day` once that session is over, else None. An intraday price never stands in for a close."""
    try:
        at, session = int(meta["regularMarketTime"]), meta["currentTradingPeriod"]["regular"]
        local = lambda ts: datetime.fromtimestamp(int(ts), off).strftime("%Y-%m-%d")  # noqa: E731
        # Half an hour of room: Yahoo ends the Seoul session at 15:00, before the closing auction.
        over = at >= int(session["end"]) + 1800 or day < local(session["start"])
        return float(meta["regularMarketPrice"]) if over and local(at) == day else None
    except (KeyError, TypeError, ValueError):
        return None


def yahoo(symbol):
    data = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d" % symbol,
                          ua={"User-Agent": "Mozilla/5.0 (compatible; ryzm-pipeline/1.0)"}))
    res = data["chart"]["result"][0]
    closes = res["indicators"]["quote"][0]["close"]
    off = timezone(timedelta(seconds=res["meta"].get("gmtoffset", 0)))
    meta = res["meta"]
    out, gaps = {}, set()
    for ts, c in zip(res["timestamp"], closes):
        local = datetime.fromtimestamp(int(ts), off)
        if local.hour == 23 and ts != res["timestamp"][-1]:
            local += timedelta(hours=1)   # a midnight bar from summer time, read with the winter offset
        day = local.strftime("%Y-%m-%d")
        if ts == res["timestamp"][-1] and symbol.endswith("%3DX"):  # the live quote
            day, shut = fx_day(ts, res["meta"].get("gmtoffset")), fx_shut(ts)
            if shut:  # the price the ticker shows, so the map and the ticker agree over a weekend
                try:
                    out[day] = last_trade(symbol, shut)
                except (OSError, ValueError, KeyError, IndexError, TypeError):
                    if day not in out:  # the caller keeps the history it has
                        raise
                continue
        if c is None and ts == res["timestamp"][-1]:
            c = final_quote(meta, day, off)   # for hours after a session the daily close can be empty while the quote has it
        if c is not None:
            out[day] = float(c)
        else:
            gaps.add(day)
    return Rows(sorted(out.items()), gaps - set(out))


def fred(series_id):
    """FRED keyless CSV download (no API key). Missing values are '.'."""
    start = (now_kst() - timedelta(days=400)).strftime("%Y-%m-%d")
    text = get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s&cosd=%s" % (series_id, start), timeout=40)
    out = []
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 2 or not re.match(r"\d{4}-\d{2}-\d{2}$", row[0]):
            continue
        try:
            out.append((row[0], float(row[1])))
        except ValueError:
            continue
    return out


def binance_funding(symbol):
    """Daily mean of Binance USD-M perpetual funding rates, in basis points per 8 hours."""
    data = json.loads(get("https://fapi.binance.com/fapi/v1/fundingRate?symbol=%s&limit=1000" % symbol))
    days = {}
    for r in data:
        d = datetime.fromtimestamp(int(r["fundingTime"]) / 1000, timezone.utc).strftime("%Y-%m-%d")
        days.setdefault(d, []).append(float(r["fundingRate"]) * 1e4)
    return sorted((d, sum(v) / len(v)) for d, v in days.items())


def basket(*series):
    """Equal-weight index (start = 100) of several price series on common dates."""
    maps = [dict(s) for s in series]
    common = sorted(set.intersection(*[set(m) for m in maps]))
    if not common:
        return []
    first = common[0]
    gaps = set().union(*[getattr(s, "gaps", ()) for s in series]) - set(common)
    return Rows([(d, round(100 * sum(m[d] / m[first] for m in maps) / len(maps), 4)) for d in common], gaps)


# ---------------------------------------------------------------- math
def change(series, back, unit, end_index=None):
    """Change over `back` observations ending at end_index (default: last)."""
    if end_index is None:
        end_index = len(series) - 1
    k = end_index - back
    if k < 0 or end_index >= len(series):
        return None
    (d1, v1), (d0, v0) = series[end_index], series[k]
    return {"value": delta(v1, v0, unit), "unit": unit, "from_date": d0, "to_date": d1,
            "from": round(v0, 4), "to": round(v1, 4)}


def delta(v1, v0, unit):
    if unit == "bp":
        return round((v1 - v0) * 100, 1)
    if unit in ("usd_bn", "level"):
        return round(v1 - v0, 3)
    return round((v1 / v0 - 1) * 100, 3) if v0 else 0.0


def finite(*vals):
    return all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals)


# ---------------------------------------------------------------- validation
ITEM_FIELDS = {
    "node_id": str, "asset_or_theme": str, "metric_value": (int, float, str, type(None)),
    "delta": (int, float, str, type(None)), "priced_in_score": (int, float),
    "momentum_score": (int, float), "tension_score": (int, float), "claim": str,
    "source_url": str, "published_at": str,
}
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?)?$")
FORBIDDEN = re.compile(r"x\.com|twitter\.com|@Goeun_6121|savepick|세이브픽", re.I)


def validate_item(it, node_id=None):
    """Return a list of problems (empty list = valid). Mirrors schema/item.schema.json."""
    errs = []
    if not isinstance(it, dict):
        return ["item is not an object"]
    for k, typ in ITEM_FIELDS.items():
        if k not in it:
            errs.append("missing %s" % k)
        elif not isinstance(it[k], typ) or isinstance(it[k], bool):
            errs.append("%s has wrong type" % k)
    if errs:
        return errs
    if node_id and it["node_id"] != node_id:
        errs.append("node_id %r != %r" % (it["node_id"], node_id))
    if it["node_id"] not in NODE_IDS:
        errs.append("unknown node_id")
    for k, lo, hi in (("priced_in_score", 0, 100), ("momentum_score", -50, 50), ("tension_score", 0, 100)):
        if not finite(it[k]) or not lo <= it[k] <= hi:
            errs.append("%s out of range [%s, %s]" % (k, lo, hi))
    if not re.match(r"^https://[^\s\"'<>]+$", it["source_url"]):
        errs.append("source_url must be an https URL")
    if not ISO_RE.match(it["published_at"]):
        errs.append("published_at must be ISO 8601")
    if not 8 <= len(it["claim"]) <= 400:
        errs.append("claim must be 8-400 characters")
    if not 2 <= len(it["asset_or_theme"]) <= 60:
        errs.append("asset_or_theme must be 2-60 characters")
    for k in ("claim", "source_url", "asset_or_theme"):
        if FORBIDDEN.search(str(it[k])):
            errs.append("%s contains a forbidden reference" % k)
    return errs


def validate_node(doc, node_id=None):
    errs = []
    if not isinstance(doc, dict):
        return ["node file is not an object"]
    if node_id and doc.get("node_id") != node_id:
        errs.append("node_id mismatch")
    if not isinstance(doc.get("items"), list):
        return errs + ["items must be a list"]
    if not doc["items"]:
        errs.append("items is empty")
    for i, it in enumerate(doc["items"]):
        errs += ["items[%d]: %s" % (i, e) for e in validate_item(it, doc.get("node_id"))]
    return errs
