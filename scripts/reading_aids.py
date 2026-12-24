"""Deploy-time reading aids on finished pages. The committed pages stay as the publisher wrote them.

1. Frameworks: three short points and a four-step path above the text (data/framework_aids.json).
2. Source lists: the name of each source is the link. No web address is printed. Sources are numbered.
3. Claims: where the text names a source in brackets, such as "(US Treasury)", and exactly one entry in the
   list is from that source, a small number links the claim to the entry.
4. Priced-In Map: what the axes mean, and the same readings as a table.
5. Footers: the /notes/ link is called "Daily Briefs archive" everywhere.
"""
from datetime import date
import html
import json
import math
import re
from urllib.parse import urlsplit

import page_guides

PROSE = '<div class="prose">'
HEAD = re.compile(r"<h2>Sources(?: and scope)?</h2>")
LIST = re.compile(r"\s*<ul>(.*?)</ul>", re.S)
ITEM = re.compile(r"<li>(.*?)</li>", re.S)
LINK = re.compile(r'<a href="((?:https?:/)?/[^"]+)"[^>]*>(.*?)</a>|(https?://(?:&(?!lt;|gt;|quot;)(?:amp;)?|[^\s<;|&"])+)(?:&lt;([\w ]+)&gt;)?', re.S)
# A link text that is only an address, a file name or a story number tells the reader nothing.
BARE = re.compile(r"(?:https?://\S+|(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?|[\w-]+\.(?:html?|pdf|csv|json)|AKR\d+|AEN\d+|(?-i:[a-z0-9]+(?:-[a-z0-9]+)*))", re.I)
TAG = re.compile(r"<[^>]+>")
EDGE = " \t\r\n:;,|("

# How the text names a source, and how the same source starts an entry in the list.
NAMES = {
    "treasury": (r"\bU\.?S\.? Treasury\b", r"^(?:U\.?S\.? (?:Department of the )?Treasury)\b"),
    "nyfed": (r"\b(?:NY|New York) Fed\b|\bFederal Reserve Bank of New York\b", r"^(?:(?:NY|New York) Fed|Federal Reserve Bank of New York)\b"),
    "fed": (r"\bFed H\.\d|\bFederal Reserve\b(?! Bank of)|\bFed (?:implementation note|calendar)\b", r"^Federal Reserve\b(?! Bank of)"),
    "fred": (r"\bFRED\b", r"^(?:FRED|Federal Reserve Economic Data)\b"),
    "bok": (r"\bBank of Korea\b|\bBOK\b", r"^Bank of Korea\b"),
    "boj": (r"\bBank of Japan\b|\bBOJ\b", r"^Bank of Japan\b"),
    "bis": (r"\bBIS\b", r"^(?:BIS|Bank for International Settlements)\b"),
    "fss": (r"\bFSS\b|\bFinancial Supervisory Service\b", r"^(?:FSS|Financial Supervisory Service)\b"),
    "customs": (r"\bKorea Customs Service\b", r"^Korea Customs Service\b"),
    "motir": (r"\bMOTIR\b", r"^(?:MOTIR|Ministry of Trade)"),
    "mof": (r"\bJapan MOF\b", r"^(?:Ministry of Finance Japan|Japan Ministry of Finance|Japan MOF)\b"),
    "hkma": (r"\bHKMA\b", r"^(?:HKMA|Hong Kong Monetary Authority)\b"),
    "cbc": (r"\bCBC\b", r"^(?:CBC|Central Bank of the Republic of China)"),
    "yahoo": (r"\bYahoo Finance\b", r"^Yahoo Finance\b"),
    "yonhap": (r"\bYonhap\b(?! Infomax)", r"^Yonhap\b(?! Infomax)"),
    "ryzm": (r"\bRYZM snapshot\b", r"^RYZM (?:dashboard_state|Market Structure Data|snapshot)"),
}
NAMES = {k: (re.compile(a), re.compile(b)) for k, (a, b) in NAMES.items()}


def words(text):
    return re.sub(r"\s+", " ", html.unescape(TAG.sub("", text))).strip()


def host(url):
    name = urlsplit(html.unescape(url)).hostname or "ryzm.app"
    return re.sub(r"^(?:www|m|en|home|news)\.", "", name)


def anchor(url, label):
    new_tab = "" if url.startswith("/") else ' target="_blank" rel="noopener"'
    return '<a href="%s"%s>%s</a>' % (url, new_tab, label)


def balanced(text):
    """The label with every tag and bracket closed inside it, or None."""
    if text.count("(") != text.count(")") or "<a" in text:
        return None
    return text if all(text.count("<%s>" % t) == text.count("</%s>" % t) for t in ("em", "strong")) else None


def entry(body):
    """One source entry with the address moved behind the name in front of it."""
    out, at, seen = [], 0, {}
    for m in LINK.finditer(body):
        url, shown = (m[1], m[2]) if m[1] else (m[3], m[3])
        stop = m.end()
        if not m[1]:
            cut = url.rstrip(".,")                      # end of the sentence, not of the address
            tail = len(m[0]) - len(url)                 # "<stock code>" after a pattern address
            while cut.endswith(")") and cut.count(")") > cut.count("("):
                cut = cut[:-1]
            stop -= len(url) - len(cut) if not tail else 0
            url = shown = cut
        before = body[at:m.start()]
        at = stop
        if m[1] and not BARE.fullmatch(words(shown)):   # already a named link
            out.append(before + m[0])
            continue
        opened = before.rstrip().endswith("(")
        core = (before.rstrip()[:-1] if opened else before).rstrip(EDGE)
        core = core if re.search(r"\b[ap]\.m\.$", core) else core.rstrip("." + EDGE)
        lead = re.match(r"(?:[\s;,|)]|\band\b|&amp;(?= ))*", core)[0] if out else re.match(r"\s*", core)[0]
        cut = core.rfind("; ", len(lead))               # "Korea.net; MOTIR, Exports: address" names MOTIR
        if cut > 0 and balanced(core[len(lead):cut]) and balanced(core[cut + 2:]):
            lead = core[:cut + 2] if not out else lead + core[len(lead):cut + 2]
        label = balanced(core[len(lead):])
        after = LINK.search(body, at)
        shared = after and not re.search(r"\w", re.sub(r"\band\b|&amp;", "", words(body[at:after.start()]))) and not (after[1] and not BARE.fullmatch(words(after[2])))
        if label and words(label) and m[4]:             # an address with a gap to fill in opens nothing
            out.append("%s%s (%s, one page for each %s)" % ("; " if out else lead, label, host(url), m[4]))
        elif label and words(label) and shared:         # two addresses for one name: name first, then both
            name = host(url)
            seen[name] = 1
            out.append("%s%s: %s" % ("; " if out and not re.search(r"\w", lead) else lead, label, anchor(url, name)))
        elif label and " and <em>" in label and after:  # two titles, and the next link opens the second
            first, rest = label.split(" and <em>", 1)
            first, rest = (first, " and <em>" + rest) if balanced(first) else (label, "")
            out.append((lead if not out or re.search(r"\w", lead) else "; ") + anchor(url, first) + rest)
        elif label and words(label):
            plain = out and not re.search(r"\w", lead)
            out.append(("; " if plain else lead) + anchor(url, label))
        else:                                           # a second address for the same name
            name = host(url)
            seen[name] = seen.get(name, 0) + 1
            out.append((before if not opened else core + " (") + anchor(url, name if seen[name] == 1 else "%s, page %d" % (name, seen[name])))
            opened = False
        if opened and body[at:at + 1] == ")":
            at += 1
    out.append(body[at:])
    text = re.sub(r"\s*\|\s*(?=<a )", "; ", "".join(out))
    text = re.sub(r"(?:\s*;)+\s*;", ";", text)
    return text.replace("</a>)", "</a>", 1) if text.count(")") > text.count("(") else text


def keys_of(item):
    text = words(item)
    return {k for k, (_, start) in NAMES.items() if start.search(text)}


def cite(prose, items):
    """Number the claims whose named source is exactly one entry."""
    owners = {}
    for n, item in enumerate(items, 1):
        for key in keys_of(item):
            owners.setdefault(key, []).append(n)
    single = {k: v[0] for k, v in owners.items() if len(v) == 1}

    def block(m):
        done = set()

        def group(g):
            if re.fullmatch(r"\([A-Z]{2,6}\)", words(g[0])):  # "(HKMA)" after the full name explains the short form
                return g[0]
            found = sorted({single[k] for k, (name, _) in NAMES.items() if k in single and name.search(words(g[0]))} - done)
            done.update(found)
            return g[0] + "".join('<sup class="cite"><a href="#source-%d" aria-label="Source %d">%d</a></sup>' % (n, n, n) for n in found)
        return m[1] + re.sub(r"\((?:[^()<>]|<(?!/?a\b)[^>]*>)*\)", group, m[2]) + m[3]
    return re.sub(r"(<(?:p|li)>)(.*?)(</(?:p|li)>)", block, prose, flags=re.S)


def sources(page, auto=True):
    """The page with named, numbered sources, or None when it has no plain source list."""
    heads = list(HEAD.finditer(page))
    found = LIST.match(page, heads[0].end()) if len(heads) == 1 else None
    if not found or 'id="source-1"' in page:
        return None
    items = ITEM.findall(found[1])
    if not items or ITEM.sub("", found[1]).strip() or "<li" in "".join(items):
        return None
    new = [entry(item) for item in items]
    for old, made in zip(items, new):                   # no source may be lost
        want = [m[1] or m[3].rstrip(".,)") for m in LINK.finditer(old) if not m[4]]
        if not all(u in made for u in want) or "://" in words(made):
            return None
    start = page.find(PROSE)
    prose = page[start:heads[0].start()] if 0 <= start < heads[0].start() else ""
    made = '\n<ol class="src-list">\n%s\n</ol>' % "\n".join('<li id="source-%d">%s</li>' % (n, t) for n, t in enumerate(new, 1))
    text = page[:heads[0].end()] + made + page[found.end():]
    return text.replace(prose, cite(prose, items), 1) if prose and auto else text


def summary(aid):
    e = html.escape
    return """<section class="in-short" aria-label="Summary">
<h2>In short</h2>
<ul>
%s
</ul>
<h3>%s</h3>
<ol class="steps">
%s
</ol>
</section>
""" % ("\n".join("<li>%s</li>" % e(p, quote=False) for p in aid["points"]), e(aid["label"]),
       "\n".join("<li>%s</li>" % e(p) for p in aid["path"]))


COMPARE = ' <a class="fx-why" href="/tools/#usd-krw">Other USD/KRW prices</a>'


def day(iso):
    """'Dec 19' from 2026-12-19."""
    m = re.match(r"\d{4}-(\d\d)-(\d\d)", iso)
    return "%s %d" % ("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[int(m[1]) - 1], int(m[2])) if m else iso


def reading_day(bubble):
    """The day of the reading. Currency markets are closed on weekends, so a price from then says so."""
    iso = bubble.get("published_at") or ""
    closed = "%3DX" in (bubble.get("source_url") or "") and re.fullmatch(r"\d{4}-\d\d-\d\d", iso) and date.fromisoformat(iso).weekday() > 4
    return day(iso) + (" (weekend quote)" if closed else "")


def whole(value):
    """The score as a whole number. A half goes away from zero as in the browser scripts (54.5 is 55, -41.5 is -42)."""
    value = float(value or 0)
    return int(math.copysign(math.floor(abs(value) + 0.5), value))


def map_rows(bubbles, compare=False, caption=""):
    """The bubbles as a table, most tension first, or "". compare adds the way to the other USD/KRW prices."""
    e = lambda v: html.escape(str(v))  # noqa: E731
    rows = []
    for b in sorted(bubbles, key=lambda b: -float(b.get("tension") or 0)):
        if b.get("stale") or b.get("example"):
            continue
        flow = whole(b["flow"])
        rows.append("<tr><th scope=\"row\">%s</th><td data-label=\"Priced in\">%d%%</td><td data-label=\"Flow\">%+d, %s</td><td data-label=\"Tension\">%d</td>"
                    "<td data-label=\"Latest\">%s%s</td><td data-label=\"As of, range\">%s</td><td data-label=\"Source\">%s</td></tr>" % (
            e(b["label"]), whole(b["priced_in"]), flow, "inflow" if b["flow"] > 12 else "outflow" if b["flow"] < -12 else "neutral",
            whole(b["tension"]), e(b.get("metric_value") or ""), COMPARE if compare and b.get("id") == "krw" else "",
            '<span>%s, <span class="nowrap">%s</span></span>' % (e(reading_day(b)), e((b.get("range_label") or "1-year") + " range")),
            '<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(b["source_url"]), e(b["source"])) if b.get("source_url") else e(b.get("source") or "")))
    if not rows:
        return ""
    return """<div class="tbl" role="region" tabindex="0" aria-label="Map readings"><table>
%s<thead><tr><th scope="col">Market</th><th scope="col">Priced in</th><th scope="col">Flow</th><th scope="col">Tension</th><th scope="col">Latest</th><th scope="col">As of, range</th><th scope="col">Source</th></tr></thead>
<tbody>
%s
</tbody></table></div>
""" % ("<caption>%s</caption>\n" % caption if caption else "", "\n".join(rows))


MAP_HELP = """<div class="map-help">
<ul>
<li><strong>Priced in (left to right):</strong> how close a market is to the top of its past range. Further right means more is already in the price.</li>
<li><strong>Flow (down to up):</strong> the direction and speed of the 20-session price move. It does not measure actual fund flows.</li>
<li><strong>Tension (size):</strong> a bigger circle means a faster move, or a stretched level that has started to turn.</li>
</ul>
<p><strong>Close together:</strong> a circle that would cover another one, or the edge of the map, is moved. A small dot then marks its exact spot.</p>
<p><strong>Turned around:</strong> for Treasury yields, credit spreads and USD/KRW both scales are reversed. Further right means low yields, tight spreads or a firm won, and higher means they are moving that way.</p>
</div>
"""


def map_table(state):
    """The current readings as a table that opens right under the map, or ""."""
    when = "Map readings as of %s. The date in each row is the day of that price at its source. " % html.escape(state["as_of"]) if state.get("as_of") else ""
    rows = map_rows((state.get("bubble_map") or {}).get("bubbles") or [], compare=True, caption=when + "Scenario buttons and sliders change the map, not this table.")
    return '<details class="map-table" id="readings"><summary>View readings as a table</summary>\n%s</details>\n' % rows if rows else ""


BAR = re.compile(rb'(<meta name="theme-color" content=")#[0-9a-fA-F]{6}"')
DARK = re.compile(rb"@media \(prefers-color-scheme: ?dark\)\{(?:[^{}]*\{[^{}]*\})*\s*\}")


def apply(root, state):
    """Returns how many pages got a summary, a source list and the map table."""
    try:
        aids = json.loads((root / "data/framework_aids.json").read_text(encoding="utf-8"))["items"]
    except (OSError, ValueError, KeyError):
        aids = {}
    listed = page_guides.load_claims(root)              # briefs whose claims are numbered by hand
    done = [0, 0, 0]
    old, new = '<a href="/notes/">Daily Briefs</a>', '<a href="/notes/">Daily Briefs archive</a>'
    for path in [root / "index.html", *root.glob("*/index.html"), *root.glob("*/*/index.html")]:
        data = path.read_bytes() if path.is_file() else b""
        page = data.replace(old.encode(), new.encode())  # the same name in every footer
        page = BAR.sub(rb'\1#f9f4ea"', page)              # the phone's address bar is cream like the page
        if page != data:
            path.write_bytes(page)
    for path in root.glob("assets/breaking/*.svg"):     # charts stay light too when a phone is in dark mode
        data = path.read_bytes()
        if DARK.search(data):
            path.write_bytes(DARK.sub(b"", data))
    for path in sorted([*root.glob("articles/*/index.html"), *root.glob("briefs/*/index.html"), *root.glob("notes/*/index.html")]):
        try:
            page = path.read_text(encoding="utf-8")
            new = sources(page, auto=path.parent.name not in listed)
            done[1] += bool(new)
            new = new or page
            aid = aids.get(path.parent.name) if path.parent.parent.name == "articles" else None
            if aid and new.count(PROSE) == 1 and 'class="in-short"' not in new:
                new = new.replace(PROSE, summary(aid) + PROSE)
                done[0] += 1
            data = new.encode("utf-8") if new != page else None
        except (OSError, ValueError, KeyError, TypeError):  # one odd page never stops a news deploy
            continue
        if data:
            path.write_bytes(data)
    path, mark, under = root / "priced-in-map/index.html", '<div class="ck-fine">', '<div class="tt-wrap">'
    try:
        page, block = path.read_text(encoding="utf-8"), map_table(state)
    except (OSError, ValueError, KeyError, TypeError):
        return done
    if block and page.count(mark) == 1 and page.count(under) == 1 and 'class="map-help"' not in page:
        path.write_text(page.replace(mark, MAP_HELP + mark).replace(under, block + under), encoding="utf-8", newline="\n")
        done[2] = 1
    return done
