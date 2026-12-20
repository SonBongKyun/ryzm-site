"""The full color cards on the home page, Briefs and Tools, and their small drawings.

Colors live in assets/css/palette.css under "color cards": one per news topic
(data-cat) and one per page card (data-fill). The drawings use published numbers
only. They are decoration, so every one is hidden from screen readers and a
missing number leaves a card without a drawing.
"""
import html
import json
import math
import re


def card(href, label, headline, *, cat="", fill="", stamp="", note="", art="", extra=""):
    """label, headline, stamp and note are already escaped HTML."""
    kind = ' data-cat="%s"' % cat if cat else ' data-fill="%s"' % fill
    return """<a class="key%s"%s href="%s">
<span class="key-top"><span class="n-tag">%s</span>%s</span>
%s<strong>%s</strong>
%s</a>""" % (extra, kind, href, label, clock(stamp), art, headline,
             '<span class="n-src">%s</span>\n' % note if note else "")


def clock(stamp):
    """Dec 18 needs a machine form. 14:05 is one already."""
    day = re.fullmatch(r"([A-Z][a-z]{2}) (\d{1,2})", stamp)
    month = "JanFebMarAprMayJunJulAugSepOctNovDec".find(day[1]) // 3 + 1 if day else 0
    return "<time%s>%s</time>" % (' datetime="%02d-%02d"' % (month, int(day[2])) if month else "", stamp) if stamp else ""


def svg(body):
    return ('<svg class="key-art" viewBox="0 0 280 110" fill="none" stroke="currentColor" stroke-width="1.5" '
            'aria-hidden="true">%s</svg>\n' % body)


def numbers(*values):
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values)


def dial(compass):
    """Where the needle points: liquidity flow across, rate pressure up, both -50 to +50."""
    x, y = compass.get("x"), compass.get("y")
    if not numbers(x, y):
        return ""
    px = 140 + max(-50, min(50, x)) * 2.4
    py = 55 - max(-50, min(50, y)) * 0.9
    rings = "".join('<ellipse cx="140" cy="55" rx="%d" ry="%d" stroke-opacity=".25"/>' % (r * 2.4, r * 0.9) for r in (18, 34, 50))
    return svg('%s<path d="M140 6v98M14 55h252" stroke-opacity=".3" stroke-dasharray="2 5"/>'
               '<path d="M140 55 %.1f %.1f" stroke-width="2"/><circle cx="%.1f" cy="%.1f" r="14" fill="currentColor" fill-opacity=".18" stroke="none"/>'
               '<circle cx="%.1f" cy="%.1f" r="6" fill="currentColor" stroke="none"/>' % (rings, px, py, px, py, px, py))


def tension(bubbles):
    """The four highest scores, 0 to 100, as circles on one line. The area follows the score."""
    out, x = [], 2.0
    for i, b in enumerate(bubbles[:4]):
        r = 5.2 * math.sqrt(max(0, min(100, b["tension"])))
        if x + 2 * r > 279:
            break
        out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="currentColor" fill-opacity="%.2f" stroke-opacity=".7"/>' % (
            x + r, 104 - r, r, 0.34 - 0.08 * i))
        x += 2 * r + 5
    return svg("".join(out)) if out else ""


def history(root):
    """Rate pressure in the published readings, oldest to newest."""
    try:
        entries = json.loads((root / "data/compass_history.json").read_text(encoding="utf-8"))["entries"][-60:]
        points = [e["y"] for e in entries if numbers(e.get("y"))]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
    if len(points) < 5:
        return ""
    low, high = min(points), max(points)
    span = (high - low) or 1
    xy = [(4 + i * 264 / (len(points) - 1), 94 - (p - low) / span * 78) for i, p in enumerate(points)]
    line = " ".join("%.1f %.1f" % p for p in xy)
    return svg('<path d="M4 104h264" stroke-opacity=".3" stroke-dasharray="2 5"/><path d="M%s L268 104 4 104Z" fill="currentColor" '
               'fill-opacity=".1" stroke="none"/><path d="M%s" stroke-width="2" stroke-linejoin="round"/>'
               '<circle cx="%.1f" cy="%.1f" r="5" fill="currentColor" stroke="none"/>' % (line, line, *xy[-1]))


def first_sentence(text):
    """Up to the first full stop that ends a sentence. Numbers and U.S. keep theirs."""
    for i, char in enumerate(text):
        if char == "." and text[i + 1:i + 2] == " " and not text[:i].endswith(("U.S", "U.K", "vs", "Inc", "Corp")):
            return text[:i]
    return text.rstrip(".")


def close_cards(root, sources):
    """One card for each Close behind the daily recap: its date and the first sentence of its summary.
    Read from the article page, because sources/ is not part of a deploy (.vercelignore)."""
    out = []
    for source in sources:
        slug = source["href"].strip("/").split("/")[-1]
        kind = "korea" if slug.startswith("korea-") else "us"
        try:
            page = (root / "articles" / slug / "index.html").read_text(encoding="utf-8")
            line = html.unescape(re.search(r'<meta name="description" content="([^"]+)"', page)[1]).strip()
        except (OSError, ValueError, TypeError):
            continue
        line = first_sentence(line)
        day = re.search(r"-close-([a-z]+)-(\d{1,2})-(\d{4})$", slug)
        if day:  # the card already shows the session date
            line = line.replace(" on %s %s, %s" % (day[1].title(), day[2], day[3]), "", 1)
        stamp = source["label"].split(", ")[-1]
        out.append(card(html.escape(source["href"]), "Korea Close" if kind == "korea" else "US Close", html.escape(line),
                        fill="close-" + kind, stamp=html.escape(stamp), note="Full market recap"))
    return out
