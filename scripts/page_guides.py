"""Deploy-time guides on long pages. The committed pages stay as the publisher wrote them.

1. Korea Bridge briefs and long articles: "On this page" links to every section.
2. Korea Bridge briefs: the claims listed in data/brief_cites.json get the number of their source entry.
   Each claim is [exact words from the brief, entry number, ...]. Words that are not found once are skipped.
3. Closes: the lines under THE CLOSE as a table. The sentences stay, folded, with their sources and times.

    python3 scripts/page_guides.py    # lists claims in data/brief_cites.json that match nothing
"""
import html
import json
from pathlib import Path
import re

BODY = '<div class="brief-body">'
PROSE = '<div class="prose">'
LONG = 700          # words from which an article gets the list
# Open on a wide screen and one closed line on a phone, set before the first paint. Without a script it is open.
TOC = """<div class="toc%s" role="navigation" aria-label="On this page">
<details open><summary>On this page <span>%d sections</span></summary>
<ol>
%s
</ol></details></div>
<script>matchMedia("(max-width: 720px)").matches && document.querySelector(".toc details").removeAttribute("open")</script>
<script src="/assets/js/toc.js" defer></script>
"""
AFTER = ('<section class="close-next"', '<aside class="subscribe"')  # blocks close_ending.py puts into the text
ID = re.compile(r"""\sid=(["'])([^"']+)\1""")
H2 = re.compile(r"<h2\b([^>]*)>(.*?)</h2>", re.S)
TAG = re.compile(r"<[^>]+>")
CLOSE_HEAD = re.compile(r"<h2>THE CLOSE</h2>", re.I)

V = r"(?:about |near )?\$?\d[\d,]*(?:\.\d+)?"
MOVE = r"(?P<dir>up|down) (?P<near>about |roughly )?"
PCT = r"(?:,? or (?P<pct>\d+(?:\.\d+)?) percent)?"
MONTH = r"(?: \((?:January|February|March|April|May|June|July|August|September|October|November|December)\))"
# One sentence of THE CLOSE per pattern. A sentence that fits none of them is not in the table.
LINES = [re.compile(p) for p in (
    r"(?P<name>(?:KTB|Treasury) \d+-year) (?P<value>%s) percent, (?:%s(?P<move>[\d.]+) basis points?|(?P<flat>unchanged))(?=[ ,.]|$)" % (V, MOVE),
    r"(?P<name>USD/KRW)(?: closed at)? (?P<value>%s) at (?:the 15:30 Seoul close|3:30 p\.m\. Seoul time on \w+ \d+), %s(?P<move>[\d.]+) won(?=[ ,.]|$)" % (V, MOVE),
    r"(?P<name>KOSPI|KOSDAQ|S&P 500|Nasdaq Composite|Dow Jones Industrial Average|PHLX Semiconductor Index|Russell 2000|VIX) (?P<value>%s), %s(?P<move>[\d,.]*\d) points?%s(?=[ ,.]|$)" % (V, MOVE, PCT),
    r"(?P<name>Dollar index|PHLX Semiconductor Index|Russell 2000|VIX) (?P<value>%s), %s(?P<pct>\d+(?:\.\d+)?) percent(?=[ ,.]|$)" % (V, MOVE),
    r"(?P<name>(?:Brent|WTI)%s) settled at (?P<value>%s)(?: a barrel)?, %s(?P<move>\$[\d.]*\d|[\d.]+ cents?)%s(?=[ ,.]|$)" % (MONTH, V, MOVE, PCT),
)]
# What the Close says about a level that is not a settled, checked value.
CAVEATS = ((re.compile(r"(?:not|neither is) independently verified", re.I), "not verified"),
           (re.compile(r"3 p\.m\. ET values", re.I), "3 p.m. ET quote"),
           (re.compile(r"not a settlement value|late-session|late New York quote|late quotes?\b|delayed Yahoo Finance quote", re.I), "late quote"))
UNIT = {"KTB": " bp", "Treasury": " bp", "USD/KRW": " won"}


def plain(text):
    return re.sub(r"\s+", " ", html.unescape(TAG.sub("", text))).strip()


def slug(title, used):
    base = re.sub(r"[^a-z0-9]+", "-", plain(title).lower()).strip("-")[:60].strip("-") or "section"
    name, n = base, 2
    while name in used:
        name, n = "%s-%d" % (base, n), n + 1
    used.add(name)
    return name


def contents(page, body=BODY, words=0):
    """The page with an id on every section and the list of sections above the text, or None for a short page."""
    start = page.find(body)
    end = page.find("</article>", start)
    if page.count(body) != 1 or end < 0 or 'class="toc' in page:
        return None
    end = min(i for i in (end, *(page.find(after, start) for after in AFTER)) if i > 0)
    text, used = page[start + len(body):end], {name for _, name in ID.findall(page)}
    if words and len(TAG.sub(" ", text).split()) < words:
        return None
    heads = []

    def mark(m):
        title, own = TAG.sub("", m[2]).strip(), ID.search(m[1])
        if not title:
            return m[0]
        name = own[2] if own else slug(m[2], used)
        heads.append('<li><a href="#%s">%s</a></li>' % (name, title))
        return m[0] if own else '<h2 id="%s"%s>%s</h2>' % (name, m[1], m[2])
    text = H2.sub(mark, text)
    if len(heads) < 4:
        return None
    shape = (" is-long" if len(heads) > 5 else "") + (" is-numbered" if re.search(r">\d+\. ", "".join(heads)) else "")
    nav = TOC % (shape, len(heads), "\n".join(heads))
    return page[:start] + nav + body + text + page[end:]


def mark_claims(page, claims):
    """(page, claims that match nothing). The number goes right after the words it supports."""
    start = page.find(BODY)
    end = page.find('<ol class="src-list">', start)
    if start < 0 or end < 0:
        return page, list(claims)
    text, missed = page[start:end], []
    for words, *numbers in claims:
        want = re.escape(html.escape(words, quote=False)).replace("'", "(?:'|&#x27;|&#39;)")
        found = list(re.finditer(want, text))
        if len(found) != 1 or not numbers or not all('id="source-%d"' % n in page for n in numbers):
            missed.append([words, *numbers])
            continue
        at = found[0].end()
        text = text[:at] + "".join('<sup class="cite"><a href="#source-%d" aria-label="Source %d">%d</a></sup>' % (n, n, n) for n in numbers) + text[at:]
    return page[:start] + text + page[end:], missed


def close_rows(text):
    """(name, level, change, percent, caveat) for every sentence of THE CLOSE that states a level and a move."""
    rows = []

    def warn(sentence):
        """The note goes to the level in the sentence, the levels it names, all of "both", or the last one."""
        label = next((w for caveat, w in CAVEATS if caveat.search(sentence)), "")
        if not label or not rows:
            return
        named = [i for i, r in enumerate(rows) if r[0].replace("Treasury ", "") in sentence]
        if "size of the" in sentence:
            label = "move not verified"
        at = named or (range(len(rows)) if re.search(r"\b(?:both|these|neither)\b", sentence, re.I) else [len(rows) - 1])
        for i in at:
            if not rows[i][4] or "not verified" in label:
                rows[i] = rows[i][:4] + (label,)
    for sentence in re.split(r"(?<=[a-z\d)])(?<![ap]\.m)\. (?=[A-Z])", plain(text)):
        for pattern in LINES:
            m = pattern.match(sentence)
            if not m:
                continue
            g = m.groupdict()
            sign = {"up": "+", "down": "-"}.get(g.get("dir"), "")
            unit = next((u for k, u in UNIT.items() if g["name"].startswith(k)), "")
            near = "about " if g.get("near") else ""
            move = "unchanged" if g.get("flat") else near + sign + g["move"] + unit if g.get("move") else ""
            level = g["value"][0].upper() + g["value"][1:]
            rows.append((g["name"], level + ("%" if unit == " bp" else ""), move, ("" if move else near) + sign + g["pct"] + "%" if g.get("pct") else "", "Seoul 15:30" if g["name"] == "USD/KRW" else ""))
            break
        warn(sentence)
    return rows


def close_table(page):
    """The Close with its numbers as a table, or None when fewer than three lines can be read."""
    heads = list(CLOSE_HEAD.finditer(page))
    if len(heads) != 1:
        return None
    at = heads[0].end()
    end = min((i for i in (page.find("<h2", at), page.find('<aside class="close-link"', at)) if i > 0), default=-1)
    block = page[at:end] if end > 0 else ""
    if not re.fullmatch(r"\s*(?:<p>(?:(?!</?p>).)*</p>\s*)+", block, re.S) or "close-table" in page:
        return None
    rows, folded, kept = [], [], []
    for p in re.findall(r"<p>.*?</p>", block, re.S):
        found = close_rows(p)
        rows += found
        (folded if found else kept).append(p)
    if len(rows) < 3 or len({r[0] for r in rows}) != len(rows):
        return None
    e = lambda v: html.escape(v, quote=False)
    body = "\n".join('<tr><th scope="row">%s%s</th><td data-label="Level">%s</td><td data-label="Change">%s</td><td data-label="Percent">%s</td></tr>' % (
        e(n), (" <small>%s</small>" % w if w else "") + (' <a class="fx-why" href="/tools/#usd-krw">Other USD/KRW prices</a>' if n == "USD/KRW" else ""), e(v), e(c), e(q)) for n, v, c, q, w in rows)
    table = """
<div class="tbl close-table"><table>
<thead><tr><th scope="col">Market</th><th scope="col">Level</th><th scope="col">Change</th><th scope="col">Percent</th></tr></thead>
<tbody>
%s
</tbody></table></div>
<details class="close-notes"><summary>Sources and quote times for these numbers</summary>
%s
<p>The price row on the news page rounds changes to one decimal, so +0.97%% here is +1.0%% there. Its USD/KRW can be from a later moment.</p>
</details>
%s
""" % (body, "\n".join(folded), "\n\n".join(kept))
    return page[:at] + table + "\n" + page[end:]


def load_claims(root):
    try:
        data = json.loads((root / "data/brief_cites.json").read_text(encoding="utf-8"))["items"]
        return {k: [c for c in v if isinstance(c, list) and len(c) > 1 and isinstance(c[0], str) and all(isinstance(n, int) for n in c[1:])] for k, v in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def apply(root):
    """After the source lists are numbered. Returns (pages with contents, claims marked, close tables)."""
    claims, done = load_claims(root), [0, 0, 0]
    for path in sorted([*root.glob("briefs/*/index.html"), *root.glob("articles/*/index.html")]):
        try:
            old = path.read_text(encoding="utf-8")
            if path.parent.parent.name == "briefs":
                new = contents(old) or old
                done[0] += new != old
                mine = claims.get(path.parent.name, [])
                if mine and 'class="cite"' not in new:
                    new, missed = mark_claims(new, mine)
                    done[1] += len(mine) - len(missed)
            elif "-close-" in path.parent.name:  # a Close opens with its numbers, so it gets no list
                new = close_table(old) or old
                done[2] += new != old
            else:
                new = contents(old, PROSE, LONG) or old
                done[0] += new != old
            data = new.encode("utf-8") if new != old else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # one odd page never stops a news deploy
            continue
        if data:
            path.write_bytes(data)
    return done


if __name__ == "__main__":
    import reading_aids
    ROOT = Path(__file__).resolve().parents[1]
    bad = 0
    for name, mine in load_claims(ROOT).items():
        path = ROOT / "briefs" / name / "index.html"
        made = reading_aids.sources(path.read_text(encoding="utf-8"), auto=False) if path.is_file() else None
        missed = mark_claims(made, mine)[1] if made else mine
        bad += len(missed)
        print(name, "%d of %d claims" % (len(mine) - len(missed), len(mine)), *("\n  NOT FOUND ONCE: %s" % m for m in missed))
    raise SystemExit(bool(bad))
