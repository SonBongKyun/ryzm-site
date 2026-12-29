"""Writes tools/korean-stock-weight/index.html: a worked example of a portfolio weight that moves without a trade.

The shell (head, header, footer) is copied from about/index.html, like the Start page. The numbers here and
in assets/js/weight.js come from the same formula, weight(); scripts/tests/test_weight_page.py compares them.

    python3 scripts/weight_page.py
"""
import html
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_chrome  # noqa: E402
from build_articles import subscribe_form  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://ryzm.app"
PATH = "/tools/korean-stock-weight/"
URL = SITE + PATH
TITLE = "Korean stock weight and the won: a worked example · RYZM"
NAME = "Korean stock weight and the won: a worked example"
DESC = ("Move USD/KRW and see a fund's Korean stock weight change with no shares bought. "
        "An invented 100-won fund, the formula, and what to check in a real report.")

KOREA, OTHER, US = 20, 30, 50  # won, an invented fund worth 100
CASES = (-10, -5, 0, 5, 10)
BRIEF = "/briefs/nps-stock-ceiling-won-channel-2026-12-25/"
HEDGING = "/articles/fx-hedging-costs-korea/"
SWAP = "/briefs/nps-swap-line-expiry-won-dollar-demand-2026-12-21/"


def cents(n):
    """Two decimals, halves up, the same way in weight.js. A reader who checks the shown sum gets the shown result."""
    return math.floor(n * 100 + 0.5 + 1e-7) / 100


def us_value(fx, us=0.0, hedge=0.0):
    """Won value of the US assets after moves in percent. The hedged part does not feel the exchange rate."""
    return cents(US * (1 + us / 100) * (hedge / 100 + (1 - hedge / 100) * (1 + fx / 100)))


def weight(fx, us=0.0, hedge=0.0):
    """(total in won, Korean stock weight in percent)"""
    total = KOREA + OTHER + us_value(fx, us, hedge)
    return total, cents(KOREA / total * 100)


def signed(n):
    return "0%" if n == 0 else "%s%d%%" % ("+" if n > 0 else "−", abs(n))


def cases():
    rows = []
    for fx in CASES:
        total, w = weight(fx)
        rows.append('      <tr%s><th scope="row">%s</th><td>%.2f</td><td>%.2f%%</td><td>0</td></tr>' % (
            ' class="wx-start"' if fx == 0 else "", signed(fx), total, w))
    return "\n".join(rows)


def slider(name, label, hint, low, high, step, value):
    return """      <div class="wx-ctl">
        <label for="wx-%s">%s</label><span class="wx-value" id="wx-%s-out" aria-hidden="true">%s</span>
        <input type="range" id="wx-%s" name="%s" min="%s" max="%s" step="%s" value="%s" aria-valuetext="%d percent" aria-describedby="wx-%s-hint">
        <p id="wx-%s-hint">%s</p>
      </div>""" % (name, label, name, signed(value) if name != "hedge" else "%d%%" % value,
                   name, name, low, high, step, value, value, name, name, hint)


def bar(key, label, us):
    return """      <div class="wx-row"><span class="wx-name">%s</span>
        <div class="wx-bar" id="wx-%s"><i class="wx-kr" style="width:%.3f%%"></i><i class="wx-kw" style="width:%.3f%%"></i><i class="wx-us" style="width:%.3f%%"></i></div>
      </div>""" % (label, key, *(v / SCALE * 100 for v in (KOREA, OTHER, us)))


SCALE = KOREA + OTHER + us_value(15, 10)  # the widest bar the sliders can make


def body():
    total, w = weight(-5)
    return """<main>
<link rel="stylesheet" href="/assets/css/weight.css">
<div class="tools-hub wx">
%s
  <p class="wx-kicker">Worked example</p>
  <h1 class="page-title">A fund’s Korean stock weight can rise without a single trade</h1>
  <p class="page-lead">Take an invented fund worth 100 won. It holds 20 in Korean stocks, 30 in other won assets and 50 in US assets with no currency hedge. When the won gets stronger, the US part shrinks in won, and the same 20 becomes a bigger share of the fund.</p>

  <section class="wx-card" id="wx" aria-label="Weight calculator">
    <div class="wx-controls">
%s
%s
%s
      <div class="wx-presets" role="group" aria-label="Examples">
        <button type="button" data-fx="-5" data-us="0" data-hedge="0">USD/KRW −5%%</button>
        <button type="button" data-fx="5" data-us="0" data-hedge="0">USD/KRW +5%%</button>
        <button type="button" data-fx="-5" data-us="5.5" data-hedge="0">−5%%, US assets +5.5%%</button>
        <button type="button" data-fx="0" data-us="0" data-hedge="0">No move</button>
      </div>
      <button type="button" class="wx-copy" id="wx-copy" hidden>Copy link to this scenario</button>
    </div>
    <div class="wx-result">
      <p class="wx-big"><span>Korean stock weight</span><strong id="wx-weight">%.2f%%</strong><em id="wx-change">+%.2f percentage points</em></p>
      <dl class="wx-facts">
        <div><dt>Korean shares bought</dt><dd>0</dd></div>
        <div><dt>Fund value</dt><dd><span id="wx-total">%.2f</span> won</dd></div>
      </dl>
%s
%s
      <p class="wx-key"><span class="wx-kr">Korean stocks</span><span class="wx-kw">Other won assets</span><span class="wx-us">US assets</span></p>
      <p class="wx-sum" id="wx-sum">20 ÷ (20 + 30 + %.2f) = %.2f%%</p>
      <p class="wx-live" id="wx-live" role="status"></p>
    </div>
  </section>
  <noscript><p class="wx-note">The sliders need JavaScript. The table below shows the same fund at five exchange rates.</p></noscript>

  <h2>Five exchange rates, one fund</h2>
  <div class="wx-scroll"><table class="wx-table">
    <thead><tr><th scope="col">USD/KRW</th><th scope="col">Fund value, won</th><th scope="col">Korean stock weight</th><th scope="col">Korean shares bought</th></tr></thead>
    <tbody>
%s
    </tbody>
  </table></div>
  <p class="wx-note">US and Korean prices stay flat and nothing is hedged.</p>

  <h2>Before you call a higher weight buying</h2>
  <p>A weight is Korean stocks divided by the whole fund, and the bottom number can move on its own. When a fund reports a higher Korean stock weight, look for these on both dates:</p>
  <ul>
    <li>the won value of its Korean stocks</li>
    <li>the won value of the whole fund</li>
    <li>USD/KRW, and how much of the foreign part was hedged</li>
    <li>net purchases, if the fund publishes them</li>
  </ul>
  <p>If net purchases are missing, the weight alone cannot tell you whether the fund bought.</p>

  <h2>The same effect in a real fund</h2>
  <p>Korea’s National Pension Service has more moving parts than this example. In a Dec 25, 2026 brief, RYZM estimated that a 10 percent fall in foreign currencies against the won would lift the fund’s domestic stock weight from 21.9 to 22.9 percent with everything else fixed.</p>
  <ul class="wx-more">
    <li><a href="%s">Korea’s pension fund gets a 24.8%% strategic stock ceiling</a></li>
    <li><a href="%s">What it costs to hedge dollars into won</a></li>
    <li><a href="%s">How a swap line changes where the fund finds dollars</a></li>
  </ul>

  <h2>The formula</h2>
  <p>Weight = Korean stocks ÷ total fund value. The US part is 50 × (1 + price change) × (hedged share + unhedged share × (1 + USD/KRW change)). The hedged part is treated as if the exchange rate had not moved, and the cost of the hedge is left out.</p>
  <p class="wx-note">The 20, 30 and 50 are invented and describe no real fund. This is arithmetic, not a forecast or investment advice.</p>
</div>
<aside class="subscribe" aria-label="Email subscription">
  <div class="subscribe-inner">
    <div>
      <div class="sub-kicker">RYZM on Substack</div>
      <h2>Get the free Monday note</h2>
      <p>US rates, the dollar and Korea, with charts and the week’s calendar. True stories from history and science come with the same free subscription.</p>
    </div>
    <div class="sub-box">
    %s
    </div>
  </div>
</aside>
<script src="/assets/js/weight.js" defer></script>
</main>""" % (
        site_chrome.tabs("tools"),
        slider("fx", "USD/KRW", "Below zero, a dollar buys fewer won. The won is stronger.", -15, 15, 0.5, -5),
        slider("us", "US asset prices, in dollars", "With USD/KRW at −5% and no hedge, +5.5% here nearly cancels it.", -10, 10, 0.5, 0),
        slider("hedge", "Share of US assets hedged", "At 100%, the exchange rate stops mattering.", 0, 100, 5, 0),
        w, w - KOREA, total, bar("before", "Start", US), bar("now", "Now", us_value(-5)), us_value(-5), w,
        cases(), BRIEF, HEDGING, SWAP, subscribe_form("sub-email-weight"))


def build(root=ROOT):
    with open(os.path.join(root, "about", "index.html"), encoding="utf-8") as f:
        page = f.read()
    page = re.sub(r"<main>.*?</main>", lambda _m: body(), page, count=1, flags=re.S)
    page = page.replace(SITE + "/about/", URL)
    page = re.sub(r"<title>[^<]*</title>", "<title>%s</title>" % html.escape(TITLE), page, count=1)
    for attr in ('name="description"', 'property="og:description"', 'name="twitter:description"'):
        page = re.sub(r'(<meta %s content=")[^"]*(")' % attr, lambda m: m[1] + html.escape(DESC) + m[2], page, count=1)
    for attr in ('property="og:title"', 'name="twitter:title"'):
        page = re.sub(r'(<meta %s content=")[^"]*(")' % attr, lambda m: m[1] + html.escape(TITLE) + m[2], page, count=1)
    ld = {"@context": "https://schema.org", "@type": "WebApplication", "@id": URL, "url": URL, "name": NAME,
          "description": DESC, "applicationCategory": "FinanceApplication", "operatingSystem": "Any",
          "isAccessibleForFree": True, "inLanguage": "en-US",
          "isPartOf": {"@id": SITE + "/#website"}, "publisher": {"@id": SITE + "/#org"}}
    page = re.sub(r'<script type="application/ld\+json">\n.*?\n</script>',
                  lambda _m: '<script type="application/ld+json">\n%s\n</script>' % json.dumps(ld, ensure_ascii=False, indent=1),
                  page, count=1, flags=re.S)
    page = site_chrome.set_header(page, URL)
    out = os.path.join(root, "tools", "korean-stock-weight")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    return page


if __name__ == "__main__":
    build()
    print("wrote tools/korean-stock-weight/index.html")
