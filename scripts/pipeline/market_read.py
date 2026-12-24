"""Home page "Today's market read": five plain-HTML lines a first-time visitor can read in 30 seconds.

Built only from data the pipeline already publishes (data/dashboard_state.json, data/regime_ledger.json)
and from the macro calendar already on the home page. Nothing here is a forecast: it states the current
reading, how it moved against the reading about a week earlier, the framework's quadrant text, one
sourced Korea fact, and the next scheduled release.

Only the block between <!-- market-read --> and <!-- /market-read --> in index.html changes. When the
markers are missing, the block is inserted right after the intro section.

Run alone:  python3 scripts/pipeline/market_read.py
render.py calls build() on every dashboard refresh.
"""
import html
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipeline import common as c  # noqa: E402

MARK_RE = re.compile(r"<!-- market-read -->.*?<!-- /market-read -->", re.S)
INTRO_RE = re.compile(r'<section class="intro">.*?</section>\n', re.S)
CAL_RE = re.compile(
    r'<div class="calendar-item" data-ts="([^"]+)">\s*<div class="cal-time">(.*?)</div>\s*'
    r'<div class="cal-event"><strong>(.*?)</strong>', re.S)


def _num(v):
    return ("%+.1f" % v).replace("-", "−")


def _quadrant_label(state, x, y):
    for q in state.get("quadrants") or []:
        if (x >= 0) == (q.get("x", 0) > 0) and (y >= 0) == (q.get("y", 0) > 0):
            return q.get("label")
    return None


def _held_since(cur_quadrant):
    doc = c.read_json(os.path.join(c.DATA, "regime_ledger.json"), {}) or {}
    entries = [e for e in doc.get("entries") or [] if not e.get("stale")]
    since = None
    for e in reversed(entries):
        if e.get("quadrant") != cur_quadrant:
            break
        since = e
    if not since or since is entries[-1]:
        return ""
    d = datetime.strptime(since["date"], "%Y-%m-%d")
    return "Every reading in the Regime Ledger since %s %d has been in this regime." % (d.strftime("%b"), d.day)


def _next_event(index_text, now_iso):
    try:
        now = datetime.fromisoformat(now_iso)
    except (TypeError, ValueError):
        return None
    for ts, when, name in CAL_RE.findall(index_text):
        try:
            if datetime.fromisoformat(ts) > now:
                when = re.sub(r"<br\s*/?>", " ", when)
                return re.sub(r"<[^>]+>", "", name).strip(), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", when)).strip()
        except ValueError:
            continue
    return None


def block_html(state, index_text):
    cp, rg = state["compass"], state["regime"]
    q = {x["id"]: x for x in state.get("quadrants") or []}.get(rg["quadrant"], {})
    stamp = cp.get("snapshot_stamp") or cp.get("as_of_data") or ""
    prev = cp.get("prev_needle") or {}

    # plain sentence; only "Regime Ledger" is the link (no dangling period after the label)
    regime = "<strong>%s.</strong>" % html.escape(rg["label"])
    held = _held_since(rg["quadrant"])
    if held:
        regime += "<br>%s" % html.escape(held)
    regime += ' <a class="nowrap" href="/regime/">Regime Ledger &rarr;</a>'

    changed = "Rate pressure %s, liquidity flow %s on a &minus;50 to +50 scale." % (_num(cp["y"]), _num(cp["x"]))
    if c.finite(prev.get("x"), prev.get("y")):
        was = _quadrant_label(state, prev["x"], prev["y"])
        changed += " About a week earlier: %s and %s%s." % (
            _num(prev["y"]), _num(prev["x"]), (", %s" % html.escape(was)) if was else "")
    if rg.get("drivers"):
        changed += " Largest driver: %s" % html.escape(rg["drivers"][0]["text"])

    why = html.escape(" ".join(q.get("read") or []))

    note = rg.get("note") or {}
    korea = html.escape(note.get("text") or "")
    if korea and note.get("source_url"):
        korea += ' <a href="%s" rel="noopener">Source</a>' % html.escape(note["source_url"])

    nxt = _next_event(index_text, state.get("generated_at"))
    watch = ("%s (%s)." % (html.escape(nxt[0]), html.escape(re.sub(r"^(\w+ \d+) ", r"\1, ", nxt[1]))) if nxt
             else "The next scheduled releases are in the macro calendar.")
    watch += ' <a href="#calendar">Calendar</a>'

    rows = [("Current regime", regime), ("What changed", changed), ("Why it matters", why),
            ("Korea transmission", korea), ("What to watch next", watch)]
    items = "\n".join('    <div class="mr-row"><dt>%s</dt><dd>%s</dd></div>' % (k, v) for k, v in rows if v)
    return """<!-- market-read -->
<section class="market-read" aria-labelledby="mr-title">
  <div class="mr-head">
    <h2 id="mr-title">Today&rsquo;s market read</h2>
    <p class="mr-stamp">Dial computed %s &middot; <a href="/regime-dial/">How the dial is computed</a> &middot; not a forecast</p>
  </div>
  <dl class="mr-grid">
%s
  </dl>
</section>
<!-- /market-read -->""" % (html.escape(stamp), items)


def build(state=None, path=None):
    state = state or c.read_json(os.path.join(c.DATA, "dashboard_state.json")) or {}
    if not state.get("compass") or not state.get("regime"):
        return False
    path = path or c.INDEX
    text = open(path, encoding="utf-8").read()
    block = block_html(state, text)
    new, n = MARK_RE.subn(lambda _m: block, text, count=1)
    if not n:
        m = INTRO_RE.search(text)
        if not m:
            raise SystemExit("intro section not found; refusing to write")
        new = text[:m.end()] + "\n" + block + "\n" + text[m.end():]
    if new == text:
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    return True


if __name__ == "__main__":
    print("MARKET_READ changed=%s" % build())
