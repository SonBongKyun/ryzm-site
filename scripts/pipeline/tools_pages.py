"""Generate standalone SSG tool pages with pre-rendered SVGs, dynamic summaries,
long-form English methodology/FAQ copy, and structured data:
  - /regime-dial/index.html
  - /priced-in-map/index.html

Also generates self-contained 1200x630 HTML share cards (with ryzm.app watermark)
for the two tool pages. Brief share cards are a separate authoring step:
scripts/render_share_card.py writes assets/og/briefs/<slug>.png.b64.

Called by scripts/pipeline/render.py on every dashboard refresh; can also be run
standalone:  python3 scripts/pipeline/tools_pages.py
"""
import html
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipeline import common as c  # noqa: E402
import site_chrome  # noqa: E402
import glossary  # noqa: E402

ROOT = os.path.dirname(c.DATA)
SHELL = os.path.join(ROOT, "about", "index.html")
SITE = "https://ryzm.app"
SUBSTACK_ACTION = "https://ryzm6121.substack.com/subscribe"

NODE_KEYS = {
    "rates_funding": "rates",
    "global_credit_macro": "credit",
    "asia_early_signal": "asia",
    "crypto_leverage": "crypto",
}
NODE_NAMES = {
    "rates": "Rates & funding",
    "credit": "Credit & macro",
    "asia": "Asia early signal",
    "crypto": "Crypto leverage",
}
SHORT_MAP = {
    "us2y": "US 2Y",
    "us10y": "US 10Y",
    "usd": "DXY",
    "krw": "KRW",
    "kospi": "KOSPI",
    "memory": "KR Memory",
    "yen_carry": "Yen Carry",
    "sox": "US Semis",
    "hy": "HY Credit",
    "ig": "IG Credit",
    "btc_lev": "BTC Lev",
    "eth_lev": "ETH Lev",
}


def _whole(value):
    """Half away from zero, as the browser scripts and reading_aids.whole round (54.5 is 55, -41.5 is -42)."""
    value = float(value or 0)
    return int(math.copysign(math.floor(abs(value) + 0.5), value))


def _sgn(v, digits=1):
    val = round(float(v), digits) if digits else _whole(v)
    if val > 0:
        return ("+%." + str(digits) + "f") % val
    if val < 0:
        return ("-%." + str(digits) + "f") % abs(val)
    return ("%." + str(digits) + "f") % 0.0


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _short(b):
    if b.get("short") and b["short"] != b.get("label"):
        return b["short"]
    return SHORT_MAP.get(b.get("id"), re.sub(r"\s*\(.*\)\s*$", "", b.get("label") or ""))


def _node_key(b):
    return NODE_KEYS.get(b.get("node_id"), "asia")


def _quadrant_of(x, y):
    if x >= 0 and y < 0:
        return "liquidity_rally"
    if x >= 0:
        return "selective_growth"
    if y >= 0:
        return "stagflation_defense"
    return "safe_haven"


def _needle_path(cx, cy, px, py, wide=3.2, tail=13.0):
    dx, dy = px - cx, py - cy
    length = math.hypot(dx, dy)
    if length < 2.0:
        return ""
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    return (
        "M%.2f %.2fL%.2f %.2fL%.2f %.2fL%.2f %.2fZ"
        % (
            px,
            py,
            cx + nx * wide,
            cy + ny * wide,
            cx - ux * tail,
            cy - uy * tail,
            cx - nx * wide,
            cy - ny * wide,
        )
    )


# Where the words on the dial go. assets/js/dashboard.js (layoutDial) has the same numbers and rules.
# Zone names stand in the corners outside the rim, so no reading can cover them. The four axis words and
# "1W ago" pick the free one of a few places. Boxes: x is the middle of the word, y the baseline,
# with room for the 15 units the words have on a phone.
DIAL_ZONES = {"stagflation_defense": (-22, 14, "start"), "selective_growth": (322, 14, "end"),
              "safe_haven": (-22, 280, "start"), "liquidity_rally": (322, 280, "end")}
DIAL_WORDS = (
    ("Tightening", 81, ((150, 41), (188, 58), (112, 58), (150, 64), (202, 76), (98, 76), (150, 90))),
    ("Easing", 51, ((150, 271), (178, 262), (122, 262), (150, 246), (196, 244), (104, 244), (150, 220))),
    ("Contraction", 88, ((70, 144), (70, 165), (72, 130), (72, 179), (78, 116), (78, 193))),
    ("Expansion", 78, ((234, 144), (234, 165), (232, 130), (232, 179), (226, 116), (226, 193))),
)
AGO_WIDTH = 53


def _word_box(x, y, w):
    return (x - w / 2.0, y - 12.0, x + w / 2.0, y + 3.0)


def _near(box, point, r):
    x, y = min(max(point[0], box[0]), box[2]), min(max(point[1], box[1]), box[3])
    return (x - point[0]) ** 2 + (y - point[1]) ** 2 < r * r


def dial_layout(tip, ago=None):
    """((x, y) of the four axis words, (x, y) of "1W ago" or None) for a needle tip and a last-week dot in dial units."""
    def line(a, b):
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 4))
        return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
    hub = (150.0, 150.0)
    busy = [([tip], 17, 1000), (line(hub, tip), 5, 300)]
    if ago:
        busy += [([ago], 7, 300), (line(hub, ago), 3, 60), (line(ago, tip), 2, 15)]
    taken = lambda box: sum(w for points, r, w in busy if any(_near(box, q, r) for q in points))  # noqa: E731
    pick = [min(range(len(spots)), key=lambda k: (taken(_word_box(spots[k][0], spots[k][1], w)) + k, k)) for _name, w, spots in DIAL_WORDS]
    if not ago:
        return [w[2][k] for w, k in zip(DIAL_WORDS, pick)], None
    places = []
    for far in (12, 20, 30, 42, 56):
        for sx, sy in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, 1), (1, -1), (-1, -1)):
            k = far * (0.6 if sx and sy else 1.0)
            x, y = ago[0] + sx * (k + AGO_WIDTH / 2.0), ago[1] + sy * (k + 7) + 4
            box = _word_box(x, y, AGO_WIDTH)
            cost = taken(box) + far * 2
            cost += 900 if any(math.hypot(a - 150, b - 150) > 127 for a in (box[0], box[2]) for b in (box[1], box[3])) else 0
            cost += (6 if box[1] < 150 < box[3] else 0) + (6 if box[0] < 150 < box[2] else 0)
            places.append((cost, box, (x, y)))
    # "1W ago" stays close to its dot: one axis word may step aside for it
    best, least = None, float("inf")
    for i, k in [(0, pick[0])] + [(i, k) for i in range(4) for k in range(len(DIAL_WORDS[i][2])) if k != pick[i]]:
        ks = pick[:i] + [k] + pick[i + 1:]
        words = [w[2][n] for w, n in zip(DIAL_WORDS, ks)]
        boxes = [_word_box(p[0], p[1], w[1]) for p, w in zip(words, DIAL_WORDS)]
        moved = 0 if k == pick[i] else 20 + k * 2 + taken(boxes[i])
        for cost, box, at in places:
            cost += moved + sum(800 for b in boxes if box[0] < b[2] + 3 and b[0] < box[2] + 3 and box[1] < b[3] + 1 and b[1] < box[3] + 1)
            if cost < least - 1e-9:
                best, least = (words, at), cost
    return best


def render_compass_svg(state, svg_id="compass-svg"):
    """Pre-render the Regime Dial SVG in initial HTML (matches assets/js/dashboard.js)."""
    cp = state.get("compass") or {}
    x = float(cp.get("x", 0.0))
    y = float(cp.get("y", 0.0))
    ghost = cp.get("prev_needle")
    cx, cy, radius = 150.0, 150.0, 130.0

    def to_xy(vx, vy):
        mag = math.hypot(vx, vy)
        scale = 50.0 / mag if mag > 50.0 else 1.0
        return cx + (vx * scale) / 50.0 * radius, cy - (vy * scale) / 50.0 * radius

    nq = _quadrant_of(x, y)
    px, py = to_xy(x, y)
    quads = {
        "selective_growth": (cx, cy - radius),
        "stagflation_defense": (cx - radius, cy - radius),
        "safe_haven": (cx - radius, cy),
        "liquidity_rally": (cx, cy),
    }
    q_rects = []
    for qid, (qx, qy) in quads.items():
        on = " on" if qid == nq else ""
        q_rects.append(
            '<rect x="%.0f" y="%.0f" width="%.0f" height="%.0f" class="cmp-q q-%s%s"/>'
            % (qx, qy, radius, radius, qid, on)
        )

    ticks = []
    for deg in range(0, 360, 5):
        card = deg % 90 == 0
        big = deg % 45 == 0
        mid = deg % 15 == 0
        rad = math.radians(deg)
        r1 = 146.0
        r2 = 133.0 if card else 137.0 if big else 140.0 if mid else 142.5
        cls = "cmp-tick" + (" card" if card else " big" if big else " mid" if mid else "")
        ticks.append(
            '<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" class="%s"/>'
            % (
                cx + r1 * math.cos(rad),
                cy + r1 * math.sin(rad),
                cx + r2 * math.cos(rad),
                cy + r2 * math.sin(rad),
                cls,
            )
        )

    q_labels = []
    for qq in state.get("quadrants") or []:
        qid = qq.get("id")
        if qid not in DIAL_ZONES:
            continue
        lx, y0, side = DIAL_ZONES[qid]
        words = (qq.get("label") or "").split()
        # two lines, cut where the longer one is shortest, so a name stays in its corner
        lines = min(([" ".join(words[:k]), " ".join(words[k:])] for k in range(1, len(words))), key=lambda two: max(map(len, two)), default=words or [""])
        on = " on" if qid == nq else ""
        tspans = "".join(
            '<tspan x="%.1f" dy="%d">%s</tspan>' % (lx, 16 if idx else 0, html.escape(ln))
            for idx, ln in enumerate(lines)
        )
        q_labels.append(
            '<text x="%.1f" y="%.1f" class="cmp-ql q-%s%s" text-anchor="%s">%s</text>'
            % (lx, y0, qid, on, side, tspans)
        )

    ago = None
    if ghost and ghost.get("x") is not None and ghost.get("y") is not None:
        ago = to_xy(float(ghost["x"]), float(ghost["y"]))
    words, ago_at = dial_layout((px, py), ago)
    axis_words = "".join('<text x="%.1f" y="%.1f" class="cmp-ax" text-anchor="middle">%s</text>' % (wx, wy, w[0])
                         for w, (wx, wy) in zip(DIAL_WORDS, words))

    ghost_svg = ""
    if ghost and ghost.get("x") is not None and ghost.get("y") is not None:
        gx, gy = ago
        lx, ly = ago_at
        trail_op = "" if math.hypot(px - gx, py - gy) > 7.0 else ' style="opacity:0"'
        ghost_svg = (
            '<g class="cmp-ghost">'
            '<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" class="cmp-trail"%s/>'
            '<path d="%s" class="cmp-ghost-needle"/>'
            '<circle cx="%.2f" cy="%.2f" r="4"/>'
            '<text x="%.1f" y="%.1f" class="cmp-ghost-t" text-anchor="middle">1W ago</text>'
            "</g>"
            % (
                gx,
                gy,
                px,
                py,
                trail_op,
                _needle_path(cx, cy, gx, gy, wide=4.6),
                gx,
                gy,
                lx,
                ly,
            )
        )

    needle_d = _needle_path(cx, cy, px, py)
    return (
        '<svg id="%s" viewBox="-24 0 348 300" role="img" %s focusable="false">'
        '<defs><clipPath id="cmp-clip"><circle cx="150" cy="150" r="130"/></clipPath></defs>'
        '<circle cx="150" cy="150" r="146" class="cmp-bezel"/>'
        '<circle cx="150" cy="150" r="130" class="cmp-face"/>'
        '<g clip-path="url(#cmp-clip)">%s</g>'
        '<circle cx="150" cy="150" r="43.33" class="cmp-ring"/>'
        '<circle cx="150" cy="150" r="86.67" class="cmp-ring"/>'
        '<line x1="20" y1="150" x2="280" y2="150" class="cmp-axis"/>'
        '<line x1="150" y1="20" x2="150" y2="280" class="cmp-axis"/>'
        '<g class="cmp-ticks">%s</g>'
        "%s"
        "%s"
        '<path d="%s" class="cmp-needle"/>'
        "%s"
        '<circle cx="%.2f" cy="%.2f" r="10" class="cmp-halo"/>'
        '<circle cx="%.2f" cy="%.2f" r="4.5" class="cmp-tip"/>'
        '<circle cx="150" cy="150" r="6" class="cmp-hub"/>'
        '<circle cx="150" cy="150" r="1.8" class="cmp-hub-dot"/>'
        "</svg>"
        % (
            html.escape(svg_id),
            'aria-labelledby="regime-name"' if svg_id == "compass-svg" else 'aria-label="Regime Dial: %s"' % html.escape((state.get("regime") or {}).get("label") or "no reading"),
            "".join(q_rects),
            "".join(ticks),
            axis_words,
            ghost_svg,
            needle_d,
            "".join(q_labels),
            px,
            py,
            px,
            py,
        )
    )


def place_labels(spots, area, captions, char=7.4, high=17.0):
    """A place for each bubble name: no name touches another name, a caption or a bubble it does not belong to.

    spots are (x, y, radius, name). Returns (x, y, anchor, line) per bubble, relative to its centre. The line
    joins a name to its bubble when the name had to move away or stands among several bubbles."""
    left, top, right, bottom = area
    hit = lambda p, q, gap: (max(0.0, min(p[2], q[2]) - max(p[0], q[0]) + gap) * max(0.0, min(p[3], q[3]) - max(p[1], q[1]) + gap))  # noqa: E731
    choices = []
    for x, y, r, name in spots:
        w, mine = len(name) * char + 4, []
        for far in (4, 10, 18, 28, 40):
            for step in range(16):
                dx, dy = math.cos(step * math.pi / 8), math.sin(step * math.pi / 8)
                anchor = "start" if dx > 0.38 else "end" if dx < -0.38 else "middle"
                x0 = x + dx * (r + far) - (0 if anchor == "start" else w if anchor == "end" else w / 2)
                y0 = y + dy * (r + far) - (0 if dy > 0.38 else high if dy < -0.38 else high / 2)
                x0 = min(max(x0, left + 2), right - w)
                mine.append((x0, y0, x0 + w, y0 + high))
        choices.append(mine)

    def gap_to(box, spot):
        near = (min(max(spot[0], box[0]), box[2]), min(max(spot[1], box[1]), box[3]))
        return math.hypot(near[0] - spot[0], near[1] - spot[1]) - spot[2], near

    def cost(box, k, boxes):
        own = gap_to(box, spots[k])[0]
        total = own + (600 - 40 * own if own < 2 else 0) + 200 * (max(0.0, top - box[1]) + max(0.0, box[3] - bottom)) + sum(3000 for c in captions if hit(box, c, 1))
        for i, spot in enumerate(spots):
            if i != k:
                total += 5000 if boxes[i] and hit(box, boxes[i], 3) else 0
                away = gap_to(box, spot)[0]
                total += 2000 - 40 * away if away < 1 else 15 if away < own else 0
        return total
    best, best_total = None, float("inf")
    for key in (lambda k: spots[k][0], lambda k: -spots[k][0], lambda k: spots[k][1], lambda k: spots[k][2]):
        order, boxes = sorted(range(len(spots)), key=key), [None] * len(spots)
        for _ in range(4):
            for k in order:
                boxes[k] = min(choices[k], key=lambda box: cost(box, k, boxes))
        total = sum(cost(boxes[k], k, boxes) for k in order)
        if total < best_total:
            best, best_total = boxes, total
    out = []
    for k, (x, y, r, _name) in enumerate(spots):
        box = best[k]
        away, near = gap_to(box, spots[k])
        crowd = any(math.hypot(o[0] - x, o[1] - y) < r + o[2] + 14 for i, o in enumerate(spots) if i != k)
        line = None
        if away > 12 or (crowd and away > 4.5):
            d = away + r
            line = ((near[0] - x) * r / d, (near[1] - y) * r / d, (near[0] - x) * (d - 2) / d, (near[1] - y) * (d - 2) / d)
        out.append(((box[0] + box[2]) / 2 - x, box[3] - 4.5 - y, "middle", line))
    return out


def spread(spots, area, gap=9.0):
    """New centres for circles that would cover each other: every pair moves apart by half of what is missing.
    A circle that stands free keeps its exact spot. Same steps as spread() in assets/js/dashboard.js."""
    left, top, right, bottom = area
    at = [[x, y] for x, y, _r, _name in spots]
    for _ in range(80):
        moved = set()
        for i in range(len(spots)):
            for j in range(i + 1, len(spots)):
                need = spots[i][2] + spots[j][2] + gap
                dx, dy = at[j][0] - at[i][0], at[j][1] - at[i][1]
                d = math.hypot(dx, dy)
                if d >= need - 0.05:
                    continue
                if d < 0.01:
                    dx, dy, d = math.cos(2.4 * (i + 1)), math.sin(2.4 * (i + 1)), 1.0
                    push = need / 2.0
                else:
                    push = (need - d) / 2.0
                at[i][0] -= dx / d * push
                at[i][1] -= dy / d * push
                at[j][0] += dx / d * push
                at[j][1] += dy / d * push
                moved |= {i, j}
        for k in moved:
            r = spots[k][2] + 2
            at[k] = [_clamp(at[k][0], left + r, right - r), _clamp(at[k][1], top + r, bottom - r)]
        if not moved:
            break
    return [tuple(p) for p in at]


def _exact_mark(true, spot):
    """The small dot at the exact reading of a circle that had to move, and a line to the circle, or ""."""
    dx, dy = spot[0] - true[0], spot[1] - true[1]
    d = math.hypot(dx, dy)
    if d <= 1.5:  # a third of one point on the scale
        return ""
    reach = d - spot[2]
    tie = '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (true[0], true[1], true[0] + dx / d * reach, true[1] + dy / d * reach) if reach > 1 else ""
    return '%s<circle cx="%.1f" cy="%.1f" r="2.4"/>' % (tie, true[0], true[1])


def render_bubble_svg(state, svg_id="bubble-svg", width=520, height=300):
    """Pre-render the Priced-In Bubble Map SVG in initial HTML."""
    bubbles = (state.get("bubble_map") or {}).get("bubbles") or []
    default_sel = (state.get("bubble_map") or {}).get("default_selected")
    pad_l, pad_r, pad_t, pad_b = 40.0, 12.0, 14.0, 34.0
    fd = 60.0

    def sx(v):
        return pad_l + (v / 100.0) * (width - pad_l - pad_r)

    def sy(v):
        return pad_t + ((fd - v) / (2.0 * fd)) * (height - pad_t - pad_b)

    def bx(heat, rad):
        return _clamp(sx(heat), sx(0) + rad + 2.0, sx(100) - rad - 2.0)

    patterns = [
        '<pattern id="bm-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<line x1="0" y1="0" x2="0" y2="5" class="bm-hatch-line"/></pattern>'
    ]
    for nk in ("rates", "credit", "asia", "crypto"):
        patterns.append(
            '<pattern id="bm-hatch-%s" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<rect x="0" y="0" width="5" height="5" class="bm-hatch-bg n-%s"/>'
            '<line x1="0" y1="0" x2="0" y2="5" class="bm-hatch-line n-%s"/></pattern>'
            % (nk, nk, nk)
        )

    grid = []
    for v in (25, 50, 75, 100):
        grid.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (sx(v), pad_t, sx(v), height - pad_b))
    for v in (-60, -30, 30):
        grid.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (pad_l, sy(v), width - pad_r, sy(v)))

    x_ticks = []
    for v in (0, 25, 50, 75, 100):
        anc = "start" if v == 0 else "end" if v == 100 else "middle"
        lbl = "%d%%" % v if v == 100 else "%d" % v
        x_ticks.append(
            '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>'
            '<text x="%.1f" y="%.1f" class="bm-tick" text-anchor="%s">%s</text>'
            % (sx(v), height - pad_b, sx(v), height - pad_b + 4, sx(v), height - pad_b + 15, anc, lbl)
        )
    y_ticks = [
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % (pad_l - 4, sy(v), pad_l, sy(v))
        for v in (-30, 0, 30)
    ]

    spots = []
    for b in bubbles:
        rad = (8.0 + _clamp(float(b.get("tension", 30.0)), 10.0, 100.0) / 100.0 * 20.0) * 0.85  # at least 10, as model() in dashboard.js
        spots.append((bx(_clamp(float(b.get("priced_in", 50.0)), 0.0, 100.0), rad), sy(_clamp(float(b.get("flow", 0.0)), -58.0, 58.0)), rad, _short(b)))
    exact = [(sx(_clamp(float(b.get("priced_in", 50.0)), 0.0, 100.0)), y) for b, (_x, y, _r, _name) in zip(bubbles, spots)]  # before the edge or a neighbour moves it
    spots = [(x, y, r, name) for (x, y), (_x, _y, r, name) in zip(spread(spots, (sx(0), pad_t, sx(100), height - pad_b)), spots)]
    marks = "".join(_exact_mark(true, spot) for true, spot in zip(exact, spots))
    labels = place_labels(spots, (pad_l, pad_t, width - 2.0, height - pad_b), [
        (pad_l + 2, pad_t, pad_l + 72, pad_t + 16), (pad_l + 2, height - pad_b - 20, pad_l + 80, height - pad_b),
        (sx(75), height - pad_b - 20, sx(100), height - pad_b)])
    nodes_svg = []
    for b, (cx, cy, rad, short), (lx, ly, lanc, lead) in zip(bubbles, spots, labels):
        heat = _clamp(float(b.get("priced_in", 50.0)), 0.0, 100.0)
        flow = float(b.get("flow", 0.0))
        tension = _clamp(float(b.get("tension", 30.0)), 0.0, 100.0)
        nk = _node_key(b)
        tone = "in" if flow > 12 else "out" if flow < -12 else "flat"
        warn = " warn" if (heat >= 80 or tension >= 75) else ""
        sel = " is-sel" if b.get("id") == default_sel else ""
        rr = rad + 3.5
        nodes_svg.append(
            '<g class="bm-b n-%s tone-%s%s%s" data-id="%s" transform="translate(%.1f %.1f)">'
            '<circle r="%.1f" class="bm-ring bm-ring2"/>'
            '<circle r="%.1f" class="bm-ring"/>'
            '<circle r="%.1f" class="bm-sel"/>'
            '<circle r="%.1f" class="bm-c"/>'
            "%s"
            '<text x="%.1f" y="%.1f" class="bm-label" text-anchor="%s">%s</text>'
            "</g>"
            % (
                nk,
                tone,
                warn,
                sel,
                html.escape(str(b.get("id") or "")),
                cx,
                cy,
                rr,
                rr,
                rr,
                rad,
                '<line class="bm-lead" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % lead if lead else "",
                lx,
                ly,
                lanc,
                html.escape(short),
            )
        )

    my = (pad_t + height - pad_b) / 2.0
    return (
        '<svg id="%s" viewBox="0 0 %d %d" width="%d" height="%d" role="group" '
        'aria-label="Priced-in and tension bubble map. Select a bubble for details.">'
        "<defs>%s</defs>"
        '<g class="bm-grid">%s</g>'
        '<g class="bm-crowd">'
        '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f"/>'
        '<text x="%.1f" y="%.1f" text-anchor="middle">%s</text>'
        "</g>"
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" class="bm-zero"/>'
        '<g class="bm-axis">'
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>'
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>'
        "%s%s"
        "</g>"
        '<text x="%.1f" y="%.1f" class="bm-axl">&#8593; INFLOW</text>'
        '<text x="%.1f" y="%.1f" class="bm-axl">&#8595; OUTFLOW</text>'
        '<text x="%.1f" y="%.1f" class="bm-axl bm-axt" text-anchor="end">PRICED-IN, 1Y RANGE &#8594;</text>'
        '<text x="11" y="%.1f" class="bm-axl bm-axt" text-anchor="middle" transform="rotate(-90 11 %.1f)">FLOW MOMENTUM</text>'
        '<g class="bm-layer">%s</g><g class="bm-marks">%s</g>'
        "</svg>"
        % (
            html.escape(svg_id),
            width,
            height,
            width,
            height,
            "".join(patterns),
            "".join(grid),
            sx(75),
            pad_t,
            sx(100) - sx(75),
            height - pad_t - pad_b,
            sx(87.5),
            height - pad_b - 7,
            "CROWDED ZONE &middot; 75+" if sx(100) - sx(75) > 150 else "CROWDED" if sx(100) - sx(75) < 100 else "CROWDED 75+",
            pad_l,
            sy(0),
            width - pad_r,
            sy(0),
            pad_l,
            pad_t,
            pad_l,
            height - pad_b,
            pad_l,
            height - pad_b,
            width - pad_r,
            height - pad_b,
            "".join(x_ticks),
            "".join(y_ticks),
            pad_l + 6,
            pad_t + 11,
            pad_l + 6,
            height - pad_b - 7,
            width - pad_r,
            height - 3,
            my,
            my,
            "".join(nodes_svg),
            marks,
        )
    )


TOOL_CSS = """<link rel="stylesheet" href="/assets/css/dashboard.css">
<link rel="stylesheet" href="/assets/css/palette.css">
<link rel="stylesheet" href="/assets/css/thumbs.css">
<script defer src="/assets/js/rail.js"></script>
<style>
  .tool-wrap { max-width: 1040px; margin: 0 auto; padding: 12px 28px 64px; }
  .tool-head { margin-bottom: 18px; }
  .tool-kicker { font-family: var(--mono); font-size: 11px; letter-spacing: 0.12em; text-transform: uppercase; color: var(--accent-ink); font-weight: 600; }
  .tool-title { font-family: var(--serif); font-size: clamp(28px, 4vw, 38px); font-weight: 500; line-height: 1.15; letter-spacing: -0.02em; margin: 6px 0 8px; color: var(--text); }
  .tool-lead { font-size: 16.5px; color: var(--text-2); line-height: 1.55; max-width: 66ch; }
  .tool-nav { display: flex; gap: 16px; flex-wrap: wrap; margin-top: 12px; font-size: 13px; color: var(--text-muted); }
  .tool-nav a { color: var(--accent-ink); text-decoration: underline; text-underline-offset: 2px; }
  .ryzm-dash { margin: 0 0 28px; background-image: none !important; }
  .ryzm-dash .ck-head { flex-wrap: wrap; gap: 10px 16px; }
  .ryzm-dash .sc-row { flex-wrap: wrap; flex: 1 1 100%; justify-content: flex-start; max-width: 100%; }
  .ryzm-dash.has-ssr .ck-compass, .ryzm-dash.has-ssr .ck-map, .ryzm-dash.has-ssr .asset-panel { opacity: 1; }
  .ryzm-dash.tool-dial .ck-grid { grid-template-columns: 372px minmax(0, 1fr); grid-template-areas: "compass side"; }
  .ryzm-dash.tool-dial #compass-svg { max-width: 348px; }
  .ryzm-dash.tool-map .ck-grid { grid-template-columns: minmax(0, 1.35fr) minmax(280px, 0.85fr); grid-template-areas: "map side"; }
  .ryzm-dash.tool-map .ck-map { padding-left: 0; --bm-h: 320; }
  .tool-summary { background: var(--surface); border: 1px solid var(--border); border-left: 3px solid var(--accent); border-radius: 10px; padding: 20px 24px; margin: 0 0 36px; }
  .tool-summary h2 { font-family: var(--serif); font-size: 21px; font-weight: 500; margin: 0 0 8px; color: var(--text); }
  .tool-summary .summary-meta { font-family: var(--mono); font-size: 12px; color: var(--text-muted); margin-bottom: 10px; }
  .tool-summary p { font-size: 15.5px; line-height: 1.62; color: var(--text-2); margin: 0 0 8px; }
  .tool-summary p:last-child { margin-bottom: 0; }
  .tool-prose { max-width: 68ch; }
  .tool-prose h2 { font-family: var(--serif); font-size: 23px; font-weight: 500; letter-spacing: -0.015em; margin: 32px 0 12px; color: var(--text); }
  .tool-prose p { font-size: 16px; line-height: 1.72; color: var(--text-2); margin: 0 0 14px; }
  .tool-prose ul { margin: 0 0 16px 20px; color: var(--text-2); font-size: 15.5px; line-height: 1.68; }
  .tool-prose li { margin-bottom: 8px; }
  .tool-prose a { color: var(--accent-ink); text-decoration: underline; text-underline-offset: 2px; }
  .tool-prose code { font-family: var(--mono); font-size: 13.5px; background: var(--surface-2); padding: 1px 5px; border-radius: 4px; }
  .faq-list { margin-top: 12px; border-top: 1px solid var(--border); }
  .faq-item { padding: 16px 0; border-bottom: 1px solid var(--border); }
  .faq-item h3 { font-family: var(--sans); font-size: 16px; font-weight: 600; color: var(--text); margin: 0 0 6px; line-height: 1.4; }
  .faq-item p { margin: 0; font-size: 15.5px; line-height: 1.65; color: var(--text-2); }
  @media (max-width: 860px) {
    .tool-wrap { padding: 8px 16px 48px; }
    .ryzm-dash.tool-dial .ck-grid { grid-template-columns: minmax(0, 1fr); grid-template-areas: "compass" "side"; }
    .ryzm-dash.tool-map .ck-grid { grid-template-columns: minmax(0, 1fr); grid-template-areas: "map" "side"; }
    .ryzm-dash.tool-dial .ck-compass, .ryzm-dash.tool-map .ck-map { border-right: 0; padding-right: 0; }
    .ryzm-dash.tool-dial .ck-side, .ryzm-dash.tool-map .ck-side { padding-left: 0; padding-top: 14px; border-top: 1px solid var(--rd-hair); }
  }
</style>"""


def _subscribe_block(uid):
    return """<aside class="subscribe" aria-label="Email subscription">
  <div class="subscribe-inner">
    <div>
      <div class="sub-kicker">RYZM on Substack</div>
      <h2>Get RYZM by email</h2>
      <p>A short Monday note on the week in US and Korean markets, plus true stories from history and science. Free.</p>
    </div>
    <div class="sub-box">
      <form class="sub-form" data-provider="substack" action="%s" method="get" target="_blank">
        <label class="sr-only" for="%s">Email address</label>
        <input type="email" id="%s" name="email" placeholder="you@example.com" autocomplete="email" required>
        <button type="submit">Subscribe free on Substack</button>
      </form>
      <p class="sub-status">Sent by email via Substack. Free, unsubscribe anytime.</p>
    </div>
  </div>
</aside>""" % (SUBSTACK_ACTION, uid, uid)


def _prepare_shell(url, title, desc, og_image):
    shell = open(SHELL, encoding="utf-8").read()
    head, rest = shell.split("<main>", 1)
    _old_main, tail = rest.split("</main>", 1)
    old_title = re.search(r"<title>(.*?)</title>", head).group(1)
    old_desc = re.search(r'<meta name="description" content="([^"]*)"', head).group(1)
    head = head.replace(old_title, html.escape(title)).replace(old_desc, html.escape(desc))
    head = head.replace("https://ryzm.app/about/", url)
    head = re.sub(
        r'(<meta\s+(?:property="og:image"|name="twitter:image")\s+content=")[^"]+(")',
        r"\g<1>%s\g<2>" % og_image,
        head,
    )
    head = re.sub(r'<script type="application/ld\+json"[^>]*>.*?</script>', "", head, flags=re.S)
    head = c.inject_head(head, TOOL_CSS)
    return head, tail


def _finish(page, url):
    """Menu state and the Tools tabs, above the tool heading."""
    page = page.replace('<div class="tool-wrap">\n', '<div class="tool-wrap">\n  %s\n' % site_chrome.tabs_for(url), 1)
    return site_chrome.set_header(page, url)


def _faq_html_and_ld(faqs):
    items = []
    ld_entities = []
    for q, a in faqs:
        items.append(
            '<div class="faq-item"><h3>%s</h3><p>%s</p></div>' % (html.escape(q), html.escape(a))
        )
        ld_entities.append(
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
        )
    return '<div class="faq-list">%s</div>' % "".join(items), ld_entities


REGIME_DIAL_FAQS = [
    (
        "What do the -50 to +50 scores mean on the Regime Dial?",
        "Zero marks a flat 20-session balance. Positive rate pressure means US yields and SOFR rose over the past 20 observations, while negative readings mean they eased. Positive liquidity flow reflects a weaker dollar or falling ON RRP balance, and negative values reflect tighter dollar funding.",
    ),
    (
        "Why does a US macro dial track Korea transmission?",
        "Korea sits at the intersection of US rate sensitivity, global trade, and AI semiconductor supply chains. Foreign equity flows, KOSPI leadership, and USD/KRW often register shifts in dollar funding before broader regional indexes respond.",
    ),
    (
        "What is the 1W ago ghost needle?",
        "The ghost needle marks where the dial stood roughly one week earlier, drawn from archived weekly snapshots or recomputed five sessions back. Comparing it against the live needle shows whether pressure is building or unwinding inside a quadrant.",
    ),
    (
        "How often does the Regime Dial update?",
        "The pipeline refreshes three times daily at 08:40, 15:40, and 22:40 KST using the latest market snapshot. Because official feeds such as US Treasury yields, SOFR, and ON RRP post once per US business day, intraday updates hold steady until new official data clears.",
    ),
    (
        "Are the scenario presets and sliders predictions?",
        "No. Inflation Re-acceleration Shock, Yen Carry Unwind / Liquidity Crunch, and Rate Cuts / Liquidity Surge are illustrative coordinates. They let readers inspect directional tension shifts if rates and liquidity move to another quadrant.",
    ),
]

PRICED_IN_FAQS = [
    (
        "Do bubble scores measure real investor positioning or fund flows?",
        "No. Every score is a deterministic proxy built from public prices, yields, spreads, and perpetual funding rates. The map tracks stretched pricing relative to recent range and volatility without claiming private positioning data.",
    ),
    (
        "What does a pulsing ring around a bubble mean?",
        "A pulsing ring triggers under a fixed rule: priced-in at 80 or above (crowded) or tension at 75 or above (stretched). It flags elevated structural stress for closer reading and gives no reversal or trading signal.",
    ),
    (
        "Why are USD/KRW, KOSPI, and Korean memory chips always shown?",
        "RYZM maps how US rates and dollar liquidity transmit into Korea. Pinning those three assets keeps Korea transmission visible in every snapshot while the other four slots rotate toward the highest-tension global signals.",
    ),
    (
        "Why do bubbles shift when I use a scenario preset or slider?",
        "Live bubble size equals the tension score from 0 to 100. Scenario presets and Regime Dial sliders apply fixed illustrative sensitivities to show directional movement; those sensitivities are illustrative assumptions, never econometric betas.",
    ),
    (
        "Why does crypto funding sometimes display a range shorter than one year?",
        "A series is labeled 1-year only when fetched history covers at least 330 calendar days. Because exchange funding endpoints cap returned 8-hour records, ETH or BTC funding shows its exact covered span whenever shorter.",
    ),
]


def _mode(compass):
    """The label of what is on the screen. dashboard.js (readout) writes the same words."""
    old = compass.get("stale")
    return '<span class="ck-mode%s" id="ck-mode" aria-live="polite">%s</span>' % ("" if old else " live", "Last reading" if old else "Current reading")


def build_regime_dial(state):
    url = SITE + "/regime-dial/"
    title = "RYZM Regime Dial | US Rates, Dollar Liquidity, and Korea Transmission"
    desc = (
        "Track US rate pressure against global dollar liquidity on a -50 to +50 scale. "
        "Sourced public data, published formulas, and Korea market transmission context."
    )
    og_image = SITE + "/assets/og/regime-dial.png"
    head, tail = _prepare_shell(url, title, desc, og_image)

    cp = state.get("compass") or {}
    rg = state.get("regime") or {}
    q_map = {x["id"]: x for x in state.get("quadrants") or []}
    quad = q_map.get(rg.get("quadrant"), {})
    stamp = cp.get("snapshot_stamp") or state.get("as_of") or ""
    as_of_data = cp.get("as_of_data") or ""
    drivers = rg.get("drivers") or []
    drivers_li = "\n".join("          <li>%s</li>" % html.escape(d.get("text", "")) for d in drivers[:3])
    drivers_inline = " ".join(d.get("text", "") for d in drivers[:3])
    note_text = (rg.get("note") or {}).get("text") or ""
    quad_read = " ".join(quad.get("read") or [])
    plain = glossary.REGIME_PLAIN.get(rg.get("quadrant") or "")
    plain_html = ('    <p class="rg-plain"><strong>In plain words:</strong> %s</p>\n' % html.escape(plain)) if plain else ""
    prev = cp.get("prev_needle")
    prev_str = (
        " (1W ago: rates %s, liquidity %s)" % (_sgn(prev["y"]), _sgn(prev["x"]))
        if prev and prev.get("x") is not None and prev.get("y") is not None
        else ""
    )
    ghost_note = (
        "1W ago: rates %s &middot; liq. %s" % (_sgn(prev["y"]), _sgn(prev["x"]))
        if prev and prev.get("x") is not None and prev.get("y") is not None
        else "n/a"
    )
    faq_html, faq_ld = _faq_html_and_ld(REGIME_DIAL_FAQS)
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "SoftwareApplication",
                "@id": url + "#app",
                "name": "RYZM Regime Dial",
                "applicationCategory": "FinanceApplication",
                "operatingSystem": "Web",
                "url": url,
                "description": desc,
                "isAccessibleForFree": True,
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                "creator": {"@id": SITE + "/#org"},
                "isRelatedTo": {"@id": SITE + "/regime/"},
            },
            {
                "@type": "FAQPage",
                "@id": url + "#faq",
                "mainEntity": faq_ld,
            },
        ],
    }

    compass_svg = render_compass_svg(state)
    main = """<main>
<div class="tool-wrap">
  <header class="tool-head">
    <div class="tool-kicker">RYZM Market Tool &middot; Deterministic Public Data</div>
    <h1 class="tool-title">RYZM Regime Dial</h1>
    <p class="tool-lead">US rate pressure plotted against global dollar liquidity on a -50 to +50 scale, built to read how US funding transmits into Korean markets.</p>
    <div class="tool-nav">
      <a href="/data/dashboard_state.json">Public JSON</a>
    </div>
  </header>

  <section class="ryzm-dash tool-dial has-ssr" id="cockpit" data-theme="paper" aria-labelledby="ck-title">
    <div class="ck-head">
      <div>
        <span class="ck-kicker">Not a forecast &middot; a reading of where markets stand</span>
        <h2 class="ck-title" id="ck-title">Live Regime Dial</h2>
        <div class="ck-sub-row">
          <span class="ck-subtitle">20-session changes in US 2Y, US 10Y, SOFR, DXY, and ON RRP.</span>
          %s
          <details class="info"><summary aria-label="About these numbers">i</summary><div class="info-pop"><p><strong>Dates.</strong> Treasury yields and ON RRP carry the day of the reading. SOFR comes out on the next business day, so its last date is often one day earlier.</p><p><strong>Rounding.</strong> The scores keep one decimal. The sliders move in whole steps, so the knob can sit up to half a point away from the score.</p></div></details>
        </div>
      </div>
      <div class="sc-row" id="scenario-pills" role="group" aria-label="Scenarios"></div>
      <button type="button" class="ck-reset" id="ck-reset" hidden>Reset to current</button>
    </div>

    <div class="ck-controls">
      <div class="ck-slider">
        <label class="sl-lab" for="sl-rates">Rates / Tightening Pressure</label><output class="sl-out" id="sl-rates-v" for="sl-rates">%s</output>
        <input type="range" id="sl-rates" min="-50" max="50" step="1" value="%d" aria-describedby="sl-rates-scale">
        <div class="sl-scale" id="sl-rates-scale"><span>Easing</span><span>Neutral</span><span>Tightening</span></div>
      </div>
      <div class="ck-slider">
        <label class="sl-lab" for="sl-liq">Global Liquidity / Risk Appetite</label><output class="sl-out" id="sl-liq-v" for="sl-liq">%s</output>
        <input type="range" id="sl-liq" min="-50" max="50" step="1" value="%d" aria-describedby="sl-liq-scale">
        <div class="sl-scale" id="sl-liq-scale"><span>Contraction</span><span>Neutral</span><span>Expansion</span></div>
      </div>
      <div class="sc-note" id="scenario-note" aria-live="polite">Position from the latest sourced snapshot.</div>
    </div>

    <div class="ck-grid">
      <div class="ck-compass">
        <div class="ck-panel-h"><h3>Regime Dial</h3><span class="cap">US rates and funding regime</span></div>
        %s
        <div class="cmp-legend"><span class="lg-now">Now</span><span class="lg-ghost">1W ago</span><span class="lg-vals" id="ghost-note">%s</span></div>
        <div class="cmp-cap">US rates and funding regime</div>
      </div>
      <div class="ck-side" aria-live="polite">
        <div class="rg-static" id="regime-static" data-x="%s" data-y="%s">
          <div class="rg-mode" id="regime-mode">Sourced &middot; snapshot %s</div>
          <div class="rg-name" id="regime-name">%s</div>
          <dl class="rg-nums">
            <div><dt>Rate pressure</dt><dd id="ro-rates">%s</dd></div>
            <div><dt>Liquidity flow</dt><dd id="ro-liq">%s</dd></div>
          </dl>
          <ul class="rg-drivers" id="regime-drivers">
%s
          </ul>
          <p class="rg-read" id="regime-read">%s</p>
          <p class="rg-note" id="regime-note">%s</p>
        </div>
      </div>
    </div>

    <div class="ck-fine">
      <span id="data-stamp">Snapshot %s &middot; data through %s</span>
      <span>Reads recent market structure, not forecasts. <a href="/priced-in-map/">See Priced-In Map</a> &middot; <a href="/regime/">Regime Ledger</a></span>
    </div>
    <p class="ck-error" id="cockpit-error" hidden>Could not refresh live controls; showing the latest published snapshot.</p>
  </section>

  <!-- regime-dial-summary -->
  <section class="tool-summary" aria-label="Current regime summary">
    <h2>Current Regime Summary</h2>
    <p class="summary-meta">Snapshot: %s (data through %s)</p>
    <p>%s: Rate pressure stands at %s and liquidity flow stands at %s on a -50 to +50 scale%s.</p>
    <p>Primary 20-session drivers: %s</p>
    <p>%s %s</p>
%s  </section>
  <!-- /regime-dial-summary -->

  <article class="tool-prose">
    <h2>What the Regime Dial reads</h2>
    <p>The RYZM Regime Dial plots US rate pressure on the vertical axis against global dollar liquidity on the horizontal axis. Both axes run from -50 to +50 based on 20-session changes in public market series, showing whether bond yields and dollar funding reinforce or offset each other.</p>
    <p>Each of the four quadrants maps a distinct transmission channel into Korean assets, where USD/KRW, Korean Treasury yields, KOSPI foreign flows, and memory chips react early to dollar funding shifts:</p>
    <ul>
      <li><strong>Liquidity Rally</strong> (liquidity &gt;= 0, rate pressure &lt; 0): Easing US yields and expanding dollar liquidity lift risk appetite. Foreign capital reaches Korea more easily, softening USD/KRW pressure and broadening KOSPI gains.</li>
      <li><strong>Selective Growth</strong> (liquidity &gt;= 0, rate pressure &gt;= 0): Risk appetite holds even as US yields climb. Flows narrow toward earnings-backed themes like Samsung Electronics and SK hynix while rate-sensitive sectors lag.</li>
      <li><strong>Stagflation Defense</strong> (liquidity &lt; 0, rate pressure &gt;= 0): Rising US rate pressure meets contracting dollar liquidity. Funding stress transmits directly into USD/KRW weakness, higher Korean yield pressure, and foreign equity outflows.</li>
      <li><strong>Safe-Haven Bond Crowding</strong> (liquidity &lt; 0, rate pressure &lt; 0): US yields ease while dollar liquidity tightens. Money crowds into sovereign bonds while trade-sensitive currencies such as the won stay under funding strain.</li>
    </ul>

    <h2>Methodology</h2>
    <p>All scores are deterministic and calculated from public data using published formulas with no manual overrides.</p>
    <p>The vertical axis (<code>rate_pressure</code>) weights 20-observation basis-point changes across three US benchmarks: US 2-year Treasury yield (50%%), US 10-year Treasury yield (30%%), and SOFR (20%%). The weighted move is divided by 30 bp and scaled onto -50 to +50 with <code>50 * tanh(...)</code>.</p>
    <p>The horizontal axis (<code>liquidity_flow</code>) combines the 20-observation percentage move in DXY (60%% weight, scaled by 2%%) and the 20-observation dollar change in the Federal Reserve ON RRP facility (40%% weight, scaled by $50 billion), negated and compressed with <code>50 * tanh(...)</code>. A softer dollar and a lower ON RRP balance read as easier liquidity. When ON RRP sits near zero, that term is close to inert and DXY drives most horizontal movement.</p>
    <p>Endpoints come from the RYZM market snapshot (US Treasury daily par yield curve, NY Fed SOFR and ON RRP, and Yahoo Finance DXY). A muted ghost needle shows the reading roughly one week earlier from archived weekly snapshots or five sessions back. The pipeline refreshes three times daily at 08:40, 15:40, and 22:40 KST. Every reading is archived in the <a href="/regime/">Regime Ledger</a> and published in <a href="/data/dashboard_state.json">/data/dashboard_state.json</a>.</p>

    <h2>Limitations</h2>
    <p>The Regime Dial measures recent market structure. It makes no forecasts, timing calls, or investment recommendations. Daily public feeds can lag across market holidays or official release schedules. If a required input (US 2Y, US 10Y, or DXY) fails to load, the dial retains the last valid published reading and marks it stale. Interactive scenario presets and axis sliders are illustrative stress tests linked to the <a href="/priced-in-map/">Priced-In Bubble Map</a>, carrying no implied odds.</p>

    <h2>Frequently Asked Questions</h2>
    %s
  </article>

  %s
</div>
<script type="application/ld+json">%s</script>
<script src="/assets/js/dashboard.js" defer></script>
</main>""" % (
        _mode(cp),
        _sgn(cp.get("y", 0)),
        _whole(cp.get("y", 0)),
        _sgn(cp.get("x", 0)),
        _whole(cp.get("x", 0)),
        compass_svg,
        ghost_note,
        cp.get("x", 0),
        cp.get("y", 0),
        html.escape(stamp),
        html.escape(rg.get("label", "")),
        _sgn(cp.get("y", 0)),
        _sgn(cp.get("x", 0)),
        drivers_li,
        html.escape(quad_read),
        html.escape(note_text),
        html.escape(stamp),
        html.escape(as_of_data),
        html.escape(stamp),
        html.escape(as_of_data),
        html.escape(rg.get("label", "")),
        _sgn(cp.get("y", 0)),
        _sgn(cp.get("x", 0)),
        html.escape(prev_str),
        html.escape(drivers_inline),
        html.escape(quad_read),
        html.escape(note_text),
        plain_html,
        faq_html,
        _subscribe_block("sub-email-dial"),
        json.dumps(ld, ensure_ascii=False).replace("</", "<\\/"),
    )

    out_dir = os.path.join(ROOT, "regime-dial")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "index.html")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(_finish(head + main + tail, url))
    return out_path


def build_priced_in_map(state):
    url = SITE + "/priced-in-map/"
    title = "RYZM Priced-In Bubble Map | Cross-Market Crowding and Tension"
    desc = (
        "Compare 1-year priced-in range, 20-session flow momentum, and tension across US Treasuries, "
        "credit spreads, FX, Korean equities, semiconductors, and crypto funding."
    )
    og_image = SITE + "/assets/og/priced-in-map.png"
    head, tail = _prepare_shell(url, title, desc, og_image)

    cp = state.get("compass") or {}
    rg = state.get("regime") or {}
    bm = state.get("bubble_map") or {}
    bubbles = bm.get("bubbles") or []
    stamp = cp.get("snapshot_stamp") or state.get("as_of") or ""
    as_of_data = cp.get("as_of_data") or ""

    sorted_b = sorted(bubbles, key=lambda b: -float(b.get("tension", 0)))
    fresh = [b for b in sorted_b if not b.get("stale")]  # an old value kept after a failed source is not a current reading
    top3 = fresh[:3]
    top3_str = ", ".join(
        "%s (tension %d, priced-in %d%%, flow %s)"
        % (_short(b), _whole(b.get("tension", 0)), _whole(b.get("priced_in", 0)), _sgn(b.get("flow", 0), 0))
        for b in top3
    )
    crowded = [b for b in fresh if float(b.get("priced_in", 0)) >= 75]
    crowded_str = (
        "Signals in the 75+ Crowded Zone: " + ", ".join("%s (%d%%)" % (_short(b), _whole(b["priced_in"])) for b in crowded) + "."
        if crowded
        else "No plotted series currently sits inside the 75+ Crowded Zone."
    )

    default_id = bm.get("default_selected") or (sorted_b[0]["id"] if sorted_b else "")
    sel_b = next((b for b in bubbles if b.get("id") == default_id), sorted_b[0] if sorted_b else {})

    tt_items = []
    for b in sorted_b:
        nk = _node_key(b)
        t_val = _whole(b.get("tension", 0))
        h_val = _whole(b.get("priced_in", 0))
        fl = float(b.get("flow", 0))
        fw = "inflow" if fl > 12 else "outflow" if fl < -12 else "neutral"
        cls = "n-%s%s%s" % (
            nk,
            " is-sel" if b.get("id") == default_id else "",
            " warn" if (h_val >= 80 or t_val >= 75) else "",
        )
        tt_items.append(
            '<li class="%s"><button type="button" aria-label="%s: show details">'
            '<span class="tt-name">%s<small>%s &middot; priced-in %d</small></span>'
            '<span class="tt-val">%d</span>'
            '<span class="tt-bar"><i style="transform:scaleX(%.2f)"></i></span>'
            "</button></li>"
            % (cls, html.escape(b.get("label", "")), html.escape(b.get("label", "")), fw, h_val, t_val, t_val / 100.0)
        )

    faq_html, faq_ld = _faq_html_and_ld(PRICED_IN_FAQS)
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "SoftwareApplication",
                "@id": url + "#app",
                "name": "RYZM Priced-In Bubble Map",
                "applicationCategory": "FinanceApplication",
                "operatingSystem": "Web",
                "url": url,
                "description": desc,
                "isAccessibleForFree": True,
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                "creator": {"@id": SITE + "/#org"},
            },
            {
                "@type": "Dataset",
                "@id": url + "#dataset",
                "name": "RYZM Priced-In and Tension scores",
                "description": "Deterministic 1-year priced-in range, 20-session flow momentum, and tension scores across %d macro series (%s)."
                % (len(bubbles), stamp),
                "url": url,
                "dateModified": state.get("generated_at"),
                "creator": {"@id": SITE + "/#org"},
                "isAccessibleForFree": True,
                "distribution": [
                    {
                        "@type": "DataDownload",
                        "encodingFormat": "application/json",
                        "contentUrl": SITE + "/data/dashboard_state.json",
                    }
                ],
            },
            {
                "@type": "FAQPage",
                "@id": url + "#faq",
                "mainEntity": faq_ld,
            },
        ],
    }

    bubble_svg = render_bubble_svg(state)
    sel_heat = _whole(sel_b.get("priced_in", 50))
    sel_flow = _whole(sel_b.get("flow", 0))
    sel_tens = _whole(sel_b.get("tension", 30))
    sel_nk = _node_key(sel_b)
    sel_metric = ""
    if sel_b.get("metric_value") is not None:
        sel_metric = "%s%s" % (
            sel_b["metric_value"],
            (" &middot; " + html.escape(str(sel_b["delta"]))) if sel_b.get("delta") else "",
        )

    main = """<main>
<div class="tool-wrap">
  <header class="tool-head">
    <div class="tool-kicker">RYZM Market Tool &middot; Cross-Market Stress Map</div>
    <h1 class="tool-title">RYZM Priced-In Bubble Map</h1>
    <p class="tool-lead">Compare 1-year priced-in range, 20-session flow momentum, and structural tension across US Treasuries, credit spreads, FX, Korean equities, semiconductors, and crypto funding.</p>
    <div class="tool-nav">
      <a href="/data/dashboard_state.json">Public JSON</a>
    </div>
    <img class="ryzm-art" src="/assets/img/brand/ryzm-tulip.webp" width="1000" height="702" decoding="async" alt="RYZM, an illustrated character, reaches out to a tulip inside a soap bubble">
  </header>

  <section class="ryzm-dash tool-map has-ssr" id="cockpit" data-theme="paper" aria-labelledby="ck-title">
    <div class="ck-head">
      <div>
        <span class="ck-kicker">Deterministic proxies &middot; not measured positioning</span>
        <h2 class="ck-title" id="ck-title">Live Priced-In &amp; Tension Map</h2>
        <div class="ck-sub-row">
          <span class="ck-subtitle">Select any bubble or test an illustrative macro scenario.</span>
          %s
          <details class="info"><summary aria-label="About these numbers">i</summary><div class="info-pop"><p><strong>Dates.</strong> Each market uses its own last price. Select a circle to see its day and its source.</p><p><strong>Rounding.</strong> Map scores are whole numbers. Rate pressure and liquidity flow keep one decimal, and their sliders move in whole steps.</p></div></details>
        </div>
      </div>
      <div class="sc-row" id="scenario-pills" role="group" aria-label="Scenarios"></div>
      <button type="button" class="ck-reset" id="ck-reset" hidden>Reset to current</button>
    </div>

    <div class="ck-controls">
      <div class="ck-slider">
        <label class="sl-lab" for="sl-rates">Rates / Tightening Pressure</label><output class="sl-out" id="sl-rates-v" for="sl-rates">%s</output>
        <input type="range" id="sl-rates" min="-50" max="50" step="1" value="%d" aria-describedby="sl-rates-scale">
        <div class="sl-scale" id="sl-rates-scale"><span>Easing</span><span>Neutral</span><span>Tightening</span></div>
      </div>
      <div class="ck-slider">
        <label class="sl-lab" for="sl-liq">Global Liquidity / Risk Appetite</label><output class="sl-out" id="sl-liq-v" for="sl-liq">%s</output>
        <input type="range" id="sl-liq" min="-50" max="50" step="1" value="%d" aria-describedby="sl-liq-scale">
        <div class="sl-scale" id="sl-liq-scale"><span>Contraction</span><span>Neutral</span><span>Expansion</span></div>
      </div>
      <div class="sc-note" id="scenario-note" aria-live="polite">Position from the latest sourced snapshot.</div>
    </div>

    <div class="ck-grid">
      <div class="ck-map">
        <div class="ck-panel-h"><h3>Priced-In &amp; Tension Map</h3><span class="ck-tag" id="map-tag">Sourced prices &middot; model scores</span></div>
        <div class="bm-wrap">%s</div>
        <div class="tt-wrap">
          <div class="tt-head">Top Tension Signals</div>
          <ol class="tt-list" id="tension-list" aria-label="Top tension signals, ranked">%s</ol>
        </div>
        <div class="bm-legend" aria-hidden="true">
          <span><i class="in"></i>Inflow</span><span><i class="flat"></i>Neutral</span><span><i class="out"></i>Outflow</span><span><i class="warn"></i>Pulse: priced-in 80+ or tension 75+</span><span><i class="size"></i>Size: tension</span><span><i class="spot"></i>Dot: exact spot of a moved circle</span>
        </div>
      </div>
      <div class="ck-side" aria-live="polite">
        <div class="asset-panel" id="asset-panel" data-node="%s"%s>
          <div class="ap-kicker">Selected asset</div>
          <div class="ap-name-row"><span class="ap-name" id="ap-name">%s</span><span class="ap-chip" id="ap-group">%s</span><span class="ap-chip ex" id="ap-ex" hidden>Example</span><span class="ap-status" id="ap-status" hidden></span></div>
          <p class="ap-src" id="ap-src">%s</p>
          <p class="ap-read" id="ap-read">%s</p>
          <div class="ap-bottom">
            <div class="ap-metrics">
              <div class="ap-m"><div class="k" title="Priced-in: position in past range">Priced in</div><div class="v" id="ap-heat">%d</div><div class="ap-track"><span class="ap-fill" id="ap-heat-bar" style="transform:scaleX(%.2f)"></span></div></div>
              <div class="ap-m"><div class="k" title="Flow momentum: 20-session move, scaled">Flow</div><div class="v" id="ap-flow">%s</div><div class="ap-track ap-flow-track"><span class="ap-fill ap-flow %s" id="ap-flow-bar" style="transform:scaleX(%.2f)"></span></div></div>
              <div class="ap-m"><div class="k">Tension</div><div class="v" id="ap-tension">%d</div><div class="ap-track"><span class="ap-fill" id="ap-tension-bar" style="transform:scaleX(%.2f)"></span></div></div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="ck-fine">
      <span id="data-stamp">Snapshot %s &middot; data through %s</span>
      <span>Deterministic proxies from public prices, not positioning. <a href="/regime-dial/">See Regime Dial</a> &middot; <a href="/regime/">Regime Ledger</a></span>
    </div>
    <p class="ck-error" id="cockpit-error" hidden>Could not refresh live controls; showing the latest published snapshot.</p>
  </section>

  <!-- priced-in-map-summary -->
  <section class="tool-summary" aria-label="Current tension snapshot">
    <h2>Current Tension Snapshot</h2>
    <p class="summary-meta">Snapshot: %s (data through %s) &middot; Backdrop: %s</p>
    <p>Highest tension signals: %s.</p>
    <p>%s</p>
    <p>Current macro backdrop on the <a href="/regime-dial/">Regime Dial</a>: %s (rates %s, liquidity %s).</p>
  </section>
  <!-- /priced-in-map-summary -->

  <article class="tool-prose">
    <h2>What the Priced-In Bubble Map reads</h2>
    <p>The RYZM Priced-In Bubble Map shows where market pricing sits near its recent range extreme, which way 20-session momentum is moving, and where stress is building across linked macro assets. Every bubble is computed deterministically from public price, yield, spread, or funding-rate history.</p>
    <p>The chart plots up to seven bubbles from a 12-series pool spanning four groups: Rates and funding (US 2Y, US 10Y, DXY), Credit and macro (US high-yield OAS, US investment-grade OAS), Asia early signal (USD/KRW, KOSPI, Korean memory chips, USD/JPY yen carry, US semiconductors SOX), and Crypto leverage (BTC and ETH perpetual funding). Three Korea transmission series are always pinned: Korean won (USD/KRW), KOSPI, and an equal-weight memory index of Samsung Electronics and SK hynix. The remaining slots fill automatically by highest tension, choosing the highest-tension asset from each other group first to preserve cross-market coverage.</p>
    <p>Each bubble encodes three readings:</p>
    <ul>
      <li><strong>Priced-in</strong> (horizontal axis, 0 to 100): Position inside the trailing one-year range (or available span when shorter). Scores of 75 or higher sit in the shaded Crowded Zone.</li>
      <li><strong>Flow momentum</strong> (vertical axis, -50 to +50): Direction and speed of the 20-session move. Readings above +12 render as solid inflow, below -12 as hatched outflow, and -12 to +12 as neutral.</li>
      <li><strong>Tension</strong> (bubble size, 0 to 100): Larger circles mark sharper recent speed or wider divergence between a crowded range position and recent direction.</li>
    </ul>

    <h2>Methodology</h2>
    <p>Scores are calculated from up to 250 trailing observations per series (minimum 45). Public inputs come from the US Treasury par yield curve, FRED ICE BofA spreads, Yahoo Finance closes, and Binance USD-M perpetual funding history. Verified news claims may attach to matching bubbles as notes, while unmapped themes stay separate as editorial items so plotted bubbles stay strictly price-based.</p>
    <p>Each series carries an orientation (<code>+1</code> or <code>-1</code>) so higher values represent inflow as labeled. KOSPI, memory chips, US semiconductors, DXY, USD/JPY, and crypto funding use <code>+1</code>. USD/KRW, US 2Y, US 10Y, and credit spreads use <code>-1</code>, flipping the horizontal scale to <code>100 - range position</code> so lower yields, tighter spreads, or a firmer won read higher. Series covering fewer than 330 calendar days show their exact span, such as 167 days.</p>
    <p>Flow momentum scales the 20-session z-score (<code>z20</code>) via <code>50 * tanh(orientation * z20 / 2)</code>. Tension combines 60%% move speed from the larger of the 5-session and 20-session z-scores (<code>100 * (1 - exp(-max(|z5|, |z20|) / 1.5))</code>) with 40%% divergence (<code>2 * |priced_in - 50|</code>) when a stretched level moves against its range extreme. A pulsing ring activates when <code>priced_in &gt;= 80</code> (crowded) or <code>tension &gt;= 75</code> (stretched).</p>

    <h2>How to read alongside the Regime Dial</h2>
    <p>Check the <a href="/regime-dial/">RYZM Regime Dial</a> first for the US rates and dollar liquidity backdrop, then read the Priced-In Bubble Map to see which markets have absorbed that regime and which diverge. In Safe-Haven Bond Crowding or Stagflation Defense, comparing USD/KRW, US 10Y, high-yield credit, and US semiconductors shows whether currency strain or credit widening is leading Korean equities. Past readings sit in the <a href="/regime/">Regime Ledger</a>.</p>

    <h2>Frequently Asked Questions</h2>
    %s
  </article>

  %s
</div>
<script type="application/ld+json">%s</script>
<script src="/assets/js/dashboard.js" defer></script>
</main>""" % (
        _mode(cp),
        _sgn(cp.get("y", 0)),
        _whole(cp.get("y", 0)),
        _sgn(cp.get("x", 0)),
        _whole(cp.get("x", 0)),
        bubble_svg,
        "".join(tt_items),
        sel_nk,
        "" if sel_b else " hidden",
        html.escape(sel_b.get("label", "")),
        html.escape(sel_b.get("group", "")),
        sel_metric,
        html.escape(sel_b.get("read") or sel_b.get("claim") or ""),
        sel_heat,
        sel_heat / 100.0,
        _sgn(sel_flow, 0),
        "neg" if sel_flow < 0 else "pos",
        min(1.0, abs(sel_flow) / 60.0),
        sel_tens,
        sel_tens / 100.0,
        html.escape(stamp),
        html.escape(as_of_data),
        html.escape(stamp),
        html.escape(as_of_data),
        html.escape(rg.get("label", "")),
        html.escape(top3_str or "no fresh reading right now"),
        html.escape(crowded_str),
        html.escape(rg.get("label", "")),
        _sgn(cp.get("y", 0)),
        _sgn(cp.get("x", 0)),
        faq_html,
        _subscribe_block("sub-email-map"),
        json.dumps(ld, ensure_ascii=False).replace("</", "<\\/"),
    )

    out_dir = os.path.join(ROOT, "priced-in-map")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "index.html")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(_finish(head + main + tail, url))
    return out_path


def render_og_card_html(state, kind):
    """Build a self-contained 1200x630 HTML card with Hanji/Celadon styling and bottom-right ryzm.app watermark."""
    dash_css = open(os.path.join(ROOT, "assets", "css", "dashboard.css"), encoding="utf-8").read()
    pal_css = open(os.path.join(ROOT, "assets", "css", "palette.css"), encoding="utf-8").read()
    cp = state.get("compass") or {}
    rg = state.get("regime") or {}
    stamp = cp.get("snapshot_stamp") or state.get("as_of") or ""

    if kind == "regime-dial":
        kicker = "RYZM REGIME DIAL"
        heading = rg.get("label") or "RYZM Regime Dial"
        sub = "Rate pressure %s  |  Liquidity flow %s  |  %s" % (
            _sgn(cp.get("y", 0)),
            _sgn(cp.get("x", 0)),
            stamp,
        )
        visual = '<div style="width:450px;height:450px;">%s</div>' % render_compass_svg(state, "og-compass")
        drivers = "".join("<li>%s</li>" % html.escape(d.get("text", "")) for d in (rg.get("drivers") or [])[:3])
        right_extra = '<ul class="og-list">%s</ul>' % drivers
    else:
        kicker = "RYZM PRICED-IN BUBBLE MAP"
        heading = "Cross-Market Crowding & Tension"
        bubbles = sorted((b for b in (state.get("bubble_map") or {}).get("bubbles") or [] if not b.get("stale")), key=lambda b: -float(b.get("tension", 0)))
        top = ", ".join("%s %d" % (_short(b), _whole(b.get("tension", 0))) for b in bubbles[:3])
        sub = "Top tension: %s  |  %s" % (top, stamp)
        visual = '<div style="width:650px;">%s</div>' % render_bubble_svg(state, "og-bubble", width=520, height=300)
        right_extra = '<p class="og-note">1-year priced-in range vs. 20-session flow momentum. Korea transmission pinned alongside global rates, credit, and crypto leverage.</p>'

    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<style>
%s
%s
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 100vw; height: 100vh; overflow: hidden; background: #f3f0e8; color: #1c1f1d; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
.og-card { position: relative; width: 100vw; height: 100vh; padding: 44px 52px; display: flex; align-items: center; justify-content: space-between; gap: 32px; background: #f3f0e8 !important; background-image: none !important; border: 0 !important; border-radius: 0 !important; margin: 0 !important; max-width: none !important; }
.og-left { flex: 1; min-width: 0; }
.og-brand { display: inline-flex; align-items: center; gap: 10px; font-size: 14px; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase; color: #245a4f; margin-bottom: 18px; }
.og-dot { width: 9px; height: 9px; border-radius: 50%%; background: #b84b3a; display: inline-block; }
.og-h1 { font-family: Georgia, "Times New Roman", serif; font-size: 44px; font-weight: 500; line-height: 1.12; letter-spacing: -0.02em; color: #1c1f1d; margin-bottom: 16px; }
.og-sub { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 15px; color: #3c423e; margin-bottom: 20px; }
.og-list { list-style: none; display: flex; flex-direction: column; gap: 10px; font-size: 17px; line-height: 1.45; color: #3c423e; }
.og-list li { padding-left: 14px; border-left: 3px solid #2f6f62; }
.og-note { font-size: 18px; line-height: 1.5; color: #3c423e; max-width: 38ch; }
.og-vis { flex: none; display: flex; align-items: center; justify-content: center; }
.og-vis svg { width: 100%%; height: auto; display: block; }
.og-wm { position: absolute; right: 44px; bottom: 26px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 18px; font-weight: 700; letter-spacing: 0.05em; color: #245a4f; }
.og-foot { position: absolute; left: 52px; bottom: 26px; font-size: 14px; color: #686d67; }
</style>
</head>
<body>
<div class="og-card ryzm-dash is-ready" data-theme="paper">
  <div class="og-left">
    <div class="og-brand"><span class="og-dot"></span>%s</div>
    <h1 class="og-h1">%s</h1>
    <div class="og-sub">%s</div>
    %s
  </div>
  <div class="og-vis">%s</div>
  <div class="og-foot">Frameworks, not forecasts &middot; Sourced public data</div>
  <div class="og-wm">ryzm.app</div>
</div>
</body>
</html>""" % (dash_css, pal_css, kicker, html.escape(heading), html.escape(sub), right_extra, visual)


def build_all(state=None):
    state = state or c.read_json(os.path.join(c.DATA, "dashboard_state.json"))
    if not state or not state.get("compass"):
        raise RuntimeError("dashboard_state.json missing compass data")
    p1 = build_regime_dial(state)
    p2 = build_priced_in_map(state)
    return p1, p2


if __name__ == "__main__":
    p1, p2 = build_all()
    print("TOOLS built:", p1, p2)
