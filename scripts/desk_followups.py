"""Dated, source-linked updates for the deployment copy. Run after build_home.py.

python3 scripts/desk_followups.py          # dry run, no writes
python3 scripts/desk_followups.py --write  # deployment working copy only
"""
import argparse
from html import escape
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
EXPIRY = "/briefs/nps-swap-line-expiry-won-dollar-demand-2026-12-21/"
STOCK = "/briefs/nps-stock-ceiling-won-channel-2026-12-25/"
HEDGE = "/briefs/hedged-korea-bond-yield-dollar-investors-2026-12-28/"
REGIME = "/regime/"
EMAIL = "/subscribe/"
BOK = ("https://www.bok.or.kr/portal/bbs/B0000502/view.do?depth=201263&depth2=200038"
       "&depth3=201263&menuNo=201265&nttId=11068208&oldMenuNo=201263&pageIndex=1"
       "&pageUnit=10&programType=newsData&searchCnd=1&searchKwd=")
STORY = "https://ryzm6121.substack.com/p/the-king-who-fell-off-his-horse-and"
CSS = '<link rel="stylesheet" href="/assets/css/desk-followups.css">'
JS = '<script defer src="/assets/js/desk-followups.js"></script>'
ANCHOR = "nps-2026-12-28"
URLS = (EXPIRY, STOCK, REGIME, HEDGE, EMAIL)


def update(url):
    links = [(EXPIRY, "Dec 21 · Expiry"), (STOCK, "Dec 25 · The portfolio"),
             (REGIME, "Dec 28 · Ledger")]
    nav = "".join('<a href="%s#%s">%s</a>' % (target, ANCHOR, name)
                  for target, name in links if target != url)
    return f"""<aside class="ry-desk ry-update" id="{ANCHOR}" aria-label="NPS swap update">
<div class="ry-tag">FX update · <time datetime="2026-12-28">Dec 28, 2026</time></div>
<strong class="ry-head">Korea extends the pension FX swap through 2027</strong>
<p>Korea’s FX authorities and the National Pension Service agreed to keep the line open at $65 billion. That ceiling tells us how much the fund can draw. The announcement gives no draw amount.</p>
<div class="ry-links"><a href="{escape(BOK)}" hreflang="ko">Bank of Korea · KR</a>{nav}</div>
</aside>"""


HEDGE_BOX = """<section class="ry-desk ry-hedge" id="hedge-sensitivity" aria-label="Hedged yield sensitivity">
<div class="ry-tag">Dec 24, 2026 · 10Y bonds · 1Y FX hedge</div>
<strong class="ry-head">The quote is wider than the yield gap.</strong>
<div class="ry-flex"><span>Hedged Korea minus US<br>Annual effective yield estimate</span>
<output id="ry-gap" for="ry-points" aria-live="polite">−8.4 bp</output></div>
<div hidden data-ry-controls>
<label class="ry-flex" for="ry-points">1Y USD/KRW swap points <span id="ry-quote">−17.10 won</span></label>
<input type="range" id="ry-points" min="-1960" max="-1460" step="1" value="-1710" aria-valuetext="−17.10 won">
<div class="ry-buttons"><button type="button" data-ry-price="-1960">Bid<br>−19.60</button>
<button type="button" data-ry-price="-1710" aria-pressed="true">Mid<br>−17.10</button>
<button type="button" data-ry-price="-1460">Offer<br>−14.60</button></div>
</div>
<p>At the midpoint, Korea trails by 8.4 bp. The two quote edges give +11.6 and −28.2 bp. Trade direction determines the side available. The midpoint is illustrative.</p>
<details><summary>Check the calculation and its limits</summary>
<p>South Korea 3.642%, US 5.04%, spot 1,335.4 won per dollar. Quote points in won. Both rates assume semiannual compounding.</p>
<p class="ry-equation">Gap in bp = 10,000 × [(1 + 0.03642 / 2)² × 1,335.4 / (1,335.4 + points) − (1 + 0.0504 / 2)²]</p>
<p>The gap crosses zero near −18.15 won. One basis point equals 0.01 percentage point. Bond price changes, future hedge rolls, fees and taxes fall outside this estimate. Realized returns can differ.</p>
<a href="https://www.kmbco.com/kor/rate/swap_rate.do" hreflang="ko">Korea Money Brokerage · 1Y, Dec 24 · KR</a>
</details></section>"""

SAMPLES = f"""<section class="ry-desk ry-samples" aria-label="Choose an example to read" id="read-first">
<div class="ry-tag">One free subscription · Both editions</div>
<p>Mondays cover US and Korean markets, with charts and the calendar ahead. On other days, we trace a story from history or science back to its sources.</p>
<div class="ry-options">
<a data-ry-kind="markets" href="{HEDGE}#hedge-sensitivity"><span>Markets · Web brief</span>What does a Korean bond yield in dollars?</a>
<a data-ry-kind="stories" href="{STORY}" rel="noopener"><span>History · Substack</span>The King Who Fell Off His Horse and Asked Nobody to Write It Down</a>
</div><p class="ry-foot">The market link opens a web brief. Monday’s email is a separate weekly note.</p>
</section>"""


def replace_once(page, token, value):
    if page.count(token) != 1:
        raise ValueError("missing or ambiguous marker " + token[:60])
    return page.replace(token, value, 1)


def transform(url, page):
    """Only touch known pages. Do not modify prices, issue text, forms or structured data."""
    if url not in URLS or CSS in page:
        return page
    if 'rel="canonical" href="https://ryzm.app' + url + '"' not in page:
        raise ValueError("canonical mismatch")
    if url == HEDGE and any(field not in page for field in ("3.642", "5.04", "17.10", "1,335.4")):
        raise ValueError("review updated bond inputs")
    if url in (EXPIRY, STOCK, HEDGE):
        tag = '<header class="brief-head">'
        if page.count(tag) != 1:
            raise ValueError("brief header changed")
        before, header = page.split(tag)
        rest = header.split("</header>", 1)
        if len(rest) != 2:
            raise ValueError("brief header not closed")
        snippet = HEDGE_BOX if url == HEDGE else update(url)
        page = before + tag + rest[0] + "</header>\n" + snippet + rest[1]
    elif url == REGIME:
        # Match the first dated observation that actually contains this decision.
        pattern = r'<tr><td class="lg-when">Dec 28 15:40 KST</td>[^\n]*?</tr>'
        rows = [r for r in re.findall(pattern, page) if "AEN20261228005600320" in r]
        if len(rows) != 1:
            raise ValueError("Dec 28 15:40 KST source row unavailable")
        row = rows[0]
        # The anchor and backlinks remain visible even with Drivers collapsed.
        link = ('<div class="ry-back" id="' + ANCHOR + '"><b>NPS FX line · extended through 2027</b>'
                '<div class="ry-links"><a href="' + EXPIRY + '#' + ANCHOR + '">Dec 21</a>'
                '<a href="' + STOCK + '#' + ANCHOR + '">Dec 25</a>'
                '<a href="' + escape(BOK) + '" hreflang="ko">BOK · KR</a></div></div>')
        page = replace_once(page, row, replace_once(row, "</details>", "</details>" + link))
    else:
        old = re.findall(r'  <h2>What you get by email</h2>\s*<p>[^\n]*?</p>', page)
        if len(old) != 1 or STORY not in old[0]:
            raise ValueError("the publisher changed the examples")
        page = replace_once(page, old[0], "")
        start = '<img class="ryzm-art ryzm-art-wide"'
        page = replace_once(page, start, SAMPLES + "\n  " + start)
    return replace_once(page, "</head>", CSS + ("\n" + JS if url in (HEDGE, EMAIL) else "") + "\n</head>")


def apply(root, write=False):
    """Treat the three cross-links as a unit. Skip a group if an input has changed."""
    failures = []
    for group in ((EXPIRY, STOCK, REGIME), (HEDGE,), (EMAIL,)):
        planned = {}
        try:
            for url in group:
                if url == EMAIL and not (root / HEDGE.strip("/") / "index.html").is_file():
                    raise ValueError("web example unavailable")
                path = root / url.strip("/") / "index.html"
                old = path.read_text(encoding="utf-8")
                new = transform(url, old)
                if new != old:
                    planned[path] = new
            for path, page in planned.items():
                if write:
                    path.write_text(page, encoding="utf-8")
                print(("updated " if write else "would update ") + str(path.relative_to(root)))
        except (OSError, ValueError) as error:
            failures.append(str(error))
            print("desk follow-up skipped:", error, file=sys.stderr)
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="update this deployment copy")
    args = parser.parse_args()
    raise SystemExit(int(bool(apply(ROOT, args.write))))
