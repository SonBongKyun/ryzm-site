"""Writes start/index.html, the page for first-time readers (the X profile link lands here).

The shell (head, header, footer) is copied from about/index.html, like the tool pages, so the
page follows site-wide changes when this script runs again:  python3 scripts/start_page.py
"""
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glossary  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://ryzm.app"
URL = SITE + "/start/"
TITLE = "Start here · RYZM"
DESC = ("New to RYZM? Meet the character behind it, read five frameworks on rates, dollar funding and FX, "
        "and learn the terms in the market snapshot.")

FRAMEWORKS = (
    ("Dollar liquidity and the won", "How the price of borrowing dollars reaches USD/KRW.",
     "/articles/how-us-dollar-liquidity-sofr-reverse-repo-moves-usd-krw/"),
    ("US yields and Korean stocks", "Why 2-year and 10-year Treasury yields move the KOSPI.",
     "/articles/how-us-treasury-yields-affect-korean-equities/"),
    ("Why USD/KRW matters", "The won as a gauge of dollar funding and the chip trade.",
     "/articles/why-does-usd-krw-matter-for-global-investors/"),
    ("Foreign investor flows", "How foreign money shapes KOSPI leadership and the won.",
     "/articles/understanding-koreas-foreign-investor-flows/"),
    ("FX hedging costs", "Why a 5% dollar yield is not a 5% return for a won-based investor.",
     "/articles/fx-hedging-costs-korea/"),
)

READ = (
    ("Breaking", "/updates/", "Short, neutral news items with the source named. The RYZM view under each one says why it matters and what to watch."),
    ("Briefs", "/briefs/", "Longer pieces that follow one move from US funding to Korean markets."),
    ("Market closes", "/closes/", "What happened in Seoul and New York after each session."),
    ("Tools", "/tools/", "The Regime Dial and the Priced-In Map read public market data with published formulas."),
    ("Updates", "/updates/", "When a story changes, a dated Update line is added to it. The first version stays readable."),
)


def meet_ryzm():
    """The character paragraph and who says "I" and "we", taken from the About page so the two never drift apart."""
    about = open(os.path.join(ROOT, "about", "index.html"), encoding="utf-8").read()
    m = re.search(r'<section class="about-ryzm" id="meet-ryzm">\s*<h2>Meet RYZM</h2>\s*(<p>.*?</p>(?:\s*<p><strong>.*?</p>)?)', about, re.S)
    if not m:
        raise SystemExit("about/index.html has no Meet RYZM section")
    return m[1]


def body(form):
    frames = "\n".join(
        '    <li><h3>%s</h3><p>%s</p><a href="%s">Read the framework</a></li>' % (html.escape(t), html.escape(d), u)
        for t, d, u in FRAMEWORKS)
    read = "\n".join(
        '    <li><a href="%s"><strong>%s</strong></a> %s</li>' % (u, html.escape(t), html.escape(d)) for t, u, d in READ)
    terms = "\n".join(
        '    <div><dt>%s</dt><dd>%s</dd></div>' % (html.escape(t), html.escape(d)) for t, d in glossary.TERMS)
    return """<main>
<link rel="stylesheet" href="/assets/css/dispatch.css">
<div class="dispatch about-guide start-guide">
  <div class="dispatch-head">
    <div>
      <p class="dispatch-kicker">START HERE</p>
      <h1 class="title">New to RYZM? <em>Start here.</em></h1>
      <p class="dispatch-lead">Frameworks, not forecasts. Korea as the early signal. RYZM explains how US rates, dollar funding and FX move through global markets. This page shows where to begin and how to read what you see.</p>
    </div>
    <section class="dispatch-box">
      <h2>Get RYZM's stories by email</h2>
      %s
    </section>
  </div>
  <section class="about-ryzm" id="meet-ryzm">
    <h2>Meet RYZM</h2>
    %s
    <p><a href="/about/">More about RYZM</a></p>
    <img class="ryzm-art" src="/assets/img/brand/ryzm-cafe.webp" width="1200" height="675" loading="lazy" decoding="async" alt="RYZM, an illustrated character, at a cafe table by a window on a winter afternoon">
  </section>
  <h2 id="frameworks">Five frameworks to start with</h2>
  <ol class="dispatch-cards start-frames">
%s
  </ol>
  <h2 id="read">How to read the site</h2>
  <ul class="start-read">
%s
  </ul>
  <h2 id="terms">Glossary: terms in the market snapshot</h2>
  <dl class="start-terms">
%s
  </dl>
  <p class="start-fine">Frameworks, not forecasts. Nothing on RYZM is investment advice.</p>
</div>
</main>""" % (form, meet_ryzm(), frames, read, terms)


def build():
    shell = open(os.path.join(ROOT, "about", "index.html"), encoding="utf-8").read()
    form = re.search(r'<section class="dispatch-box">\s*<h2>[^<]*</h2>\s*(.*?)\s*</section>', shell, re.S)[1]
    form = form.replace('id="sub-email"', 'id="sub-email-start"').replace('for="sub-email"', 'for="sub-email-start"')
    page = re.sub(r"<main>.*?</main>", lambda _m: body(form), shell, count=1, flags=re.S)
    page = page.replace("https://ryzm.app/about/", URL)
    page = re.sub(r"<title>[^<]*</title>", "<title>%s</title>" % TITLE, page, count=1)
    for attr in ('name="description"', 'property="og:description"', 'name="twitter:description"'):
        page = re.sub(r'(<meta %s content=")[^"]*(")' % attr, lambda m: m[1] + html.escape(DESC) + m[2], page, count=1)
    for attr in ('property="og:title"', 'name="twitter:title"'):
        page = re.sub(r'(<meta %s content=")[^"]*(")' % attr, lambda m: m[1] + TITLE + m[2], page, count=1)
    ld = {"@context": "https://schema.org", "@type": "WebPage", "@id": URL, "url": URL, "name": "Start here",
          "description": DESC, "inLanguage": "en-US", "isPartOf": {"@id": SITE + "/#website"},
          "publisher": {"@id": SITE + "/#org"}}
    page = re.sub(r'<script type="application/ld\+json">\n.*?\n</script>',
                  lambda _m: '<script type="application/ld+json">\n%s\n</script>' % json.dumps(ld, ensure_ascii=False, indent=1),
                  page, count=1, flags=re.S)
    out = os.path.join(ROOT, "start")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    return page


if __name__ == "__main__":
    build()
    print("wrote start/index.html")
