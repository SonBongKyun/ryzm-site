"""Trading-day rules per series: a refresh may correct a reading, never move it back in time.

On Dec 23, 2026 Yahoo returned an empty close for the finished Dec 22 SOX bar. The bar was
dropped, so the Asia node went from Dec 22 back to Dec 21. Three rules stop that here:

  * valid_day   a reading must carry a day its market can trade, not a weekend or a future date
  * settle      a day the source had and now omits (or returns empty) keeps its last reading
  * overdue     sessions that should be out by now and are not; past the allowance, the series lags

Standard library only, so there is no time zone database: New York time comes from common.fx_close_hour.
"""
from datetime import date, datetime, timedelta, timezone

from . import common as c

# key: (clock, local hour when the day's value is due, sessions it may trail before it counts as lagging)
# The NYSE calendar is computed. Korea has the fixed closures plus the lunar holiday weeks. The allowances
# leave room for the other holidays and for publication lag.
RULES = {
    "US2Y": ("NY", 19, 2), "US10Y": ("NY", 19, 2), "SOFR": ("NY", 19, 3), "ONRRP": ("NY", 19, 2),
    "HYOAS": ("NY", 19, 3), "IGOAS": ("NY", 19, 3),
    "DXY": ("FX", 19, 1), "USDKRW": ("FX", 19, 1), "USDJPY": ("FX", 19, 1),
    "KOSPI": ("KRX", 17, 2), "MEMORY": ("KRX", 17, 2),
    "SOX": ("NYSE", 18, 0),
    "BTCFUND": ("UTC", 24, 1), "ETHFUND": ("UTC", 24, 1),
}
REBASED = ("MEMORY",)   # an index whose base moves with the one-year window
MONTH_END = ("HYOAS", "IGOAS")   # ICE BofA also publishes a month-end value on a weekend
KRX_FIXED = {(1, 1), (3, 1), (5, 1), (5, 5), (8, 15), (12, 25)}
# Seollal and Chuseok. Used only to judge whether a reading is late, never to drop one.
LUNAR = [date(2025, 10, 6), date(2026, 2, 17), date(2026, 9, 25), date(2027, 2, 7), date(2027, 9, 15), date(2028, 1, 27),
         date(2028, 10, 3), date(2029, 2, 13), date(2029, 9, 22), date(2030, 2, 3), date(2030, 9, 12)]


def local_now(clock, now=None):
    now = (now or c.now_kst()).astimezone(timezone.utc)
    if clock in ("KRX", "FX"):   # currencies trade around the clock, so Seoul has the newest date
        return now.astimezone(c.KST)
    if clock == "UTC":
        return now
    return now + timedelta(hours=17 - c.fx_close_hour(now.date()))   # 17:00 in New York is that UTC hour


def _nth(year, month, weekday, n):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _easter(y):
    a, b, cc = y % 19, y // 100, y % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (cc // 4) - d - cc % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(y, f // 31, f % 31 + 1)


def nyse_holidays(y):
    """Scheduled full-day closures. A Saturday New Year's Day is not observed on the Friday."""
    out = {_nth(y, 1, 0, 3), _nth(y, 2, 0, 3), _easter(y) - timedelta(days=2),
           _nth(y, 6, 0, 1) - timedelta(days=7), _nth(y, 9, 0, 1), _nth(y, 11, 3, 4)}
    for month, day in ((1, 1), (6, 19), (7, 4), (12, 25)):
        d = date(y, month, day)
        if d.weekday() == 6:
            d += timedelta(days=1)
        elif d.weekday() == 5:
            if month == 1:
                continue
            d -= timedelta(days=1)
        out.add(d)
    return out


def _day(iso):
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def krx_closed(d):
    last = date(d.year, 12, 31)
    while last.weekday() > 4:
        last -= timedelta(days=1)
    return (d.month, d.day) in KRX_FIXED or d == last   # the exchange also closes on the last weekday of the year


def trades(key, d):
    clock = RULES[key][0] if key in RULES else "FX"
    if clock == "UTC" or (key in MONTH_END and (d + timedelta(days=1)).day == 1):
        return True
    if d.weekday() > 4:
        return False
    return not (clock == "NYSE" and d in nyse_holidays(d.year)) and not (clock == "KRX" and krx_closed(d))


def valid_day(key, iso, now=None):
    """True when this series can have a reading dated `iso`."""
    d = _day(iso)
    if d is None:
        return False
    clock = RULES[key][0] if key in RULES else "FX"
    return trades(key, d) and d <= local_now(clock, now).date()


def is_older(key, new_iso, old_iso, now=None):
    """True when `new_iso` would move the series back from a valid trading day."""
    return bool(new_iso and old_iso) and str(new_iso)[:10] < str(old_iso)[:10] and valid_day(key, old_iso, now)


def settle(key, got, prev, now=None):
    """Merge a fetch with the stored history. Returns (rows, held_dates).

    The fetch wins on every day it has, so a revision still lands. A stored day survives only if it is
    newer than the whole fetch, the source lists the day without a value, or it is older than a shortened
    fetch. A day that the source has withdrawn while moving on (a holiday, a bad stamp) is dropped."""
    gaps = set(getattr(got, "gaps", ()))
    rows = {d: v for d, v in got if valid_day(key, d, now)}
    if not rows:
        return [], []
    old = {d: v for d, v in prev if valid_day(key, d, now)}
    first, newest = min(rows), max(rows)
    if key in REBASED:   # two bases never mix: the stored index stays whole until the source catches up
        held = sorted(d for d in old if d > newest)
        if not held and len(rows) < len(old) // 2:   # a cut-off answer has no range to score
            held = [max(old)]
        return sorted((old if held else rows).items()), held
    held = sorted(d for d in old if d not in rows and (d > newest or d in gaps))
    rows.update((d, old[d]) for d in old if d in held or d < first)
    return sorted(rows.items()), held


def overdue(key, last_iso, now=None):
    """How many sessions after `last_iso` should already have a value."""
    last = _day(last_iso)
    if last is None or key not in RULES:
        return 0
    clock, due, _allowed = RULES[key]
    local = local_now(clock, now)
    end = local.date() if local.hour >= due else local.date() - timedelta(days=1)
    days = [last + timedelta(days=i) for i in range(1, (end - last).days + 1)]
    if clock == "KRX":
        days = [d for d in days if not any(-2 <= (d - h).days <= 4 for h in LUNAR)]
    if key in MONTH_END:
        days = [d for d in days if d.weekday() < 5]
    if clock == "FX":
        days = [d for d in days if (d.month, d.day) not in ((1, 1), (12, 25))]
    return sum(trades(key, d) for d in days)


def lagging(key, last_iso, now=None):
    return key in RULES and overdue(key, last_iso, now) > RULES[key][2]
