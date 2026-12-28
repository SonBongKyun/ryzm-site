#!/usr/bin/env python3
"""Build lightweight Markdown briefs for ryzm.app/briefs/.

Reads content/briefs/<slug>.md (YAML front matter + Markdown body) and writes:
  - /briefs/<slug>/index.html  (SSG Article page + live chart embeds + Substack form)
  - /briefs/index.html         (CollectionPage index listing newest-first)
  - /briefs/manifest.json      (consumed by build_articles.py for sitemap, RSS, llms.txt)

Inline embed shortcodes supported on their own line in Markdown:
  {{regime-dial}}
  {{priced-in-map}}

Python 3 standard library only. Fails closed on em dashes (U+2014) or en dashes (U+2013).
"""
import email.utils
import html
import json
import math
import os
import re
import shutil
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from pipeline import common as c  # noqa: E402
from pipeline import tools_pages  # noqa: E402
import brief_snapshots  # noqa: E402
import reading_aids  # noqa: E402
import site_chrome  # noqa: E402

CONTENT_DIR = os.path.join(ROOT, "content", "briefs")
OUT_DIR = os.path.join(ROOT, "briefs")
MANIFEST = os.path.join(OUT_DIR, "manifest.json")
SHELL = os.path.join(ROOT, "about", "index.html")
SITE = "https://ryzm.app"

ORG_LD = {
    "@type": "Organization",
    "@id": SITE + "/#org",
    "name": "RYZM",
    "url": SITE + "/",
    "logo": {"@type": "ImageObject", "url": SITE + "/apple-touch-icon.png"},
    "sameAs": ["https://bsky.app/profile/ryzm.app", "https://ryzm6121.substack.com/", "https://www.youtube.com/@ryzm_6121", "https://www.instagram.com/ryzm_6121/"],
}

TOOLS_RELATED = (
    '<section class="brief-related"><h2>Read it on the live tools</h2><ul>'
    '<li><a href="/regime-dial/">RYZM Regime Dial</a><span>Rates vs dollar liquidity</span></li>'
    '<li><a href="/priced-in-map/">RYZM Priced-In Bubble Map</a><span>Crowding and tension</span></li>'
    '<li><a href="/regime/">Regime Ledger</a><span>Every past reading</span></li>'
    '</ul></section>'
)

# Keeps the current page's link in view in the horizontally scrolling mobile header.
NAV_SCRIPT = (
    '<script data-ryzm-nav>(function(){var a=document.querySelector("header nav a.active");'
    'if(!a)return;var n=a.parentNode;if(n.scrollWidth<=n.clientWidth)return;'
    'n.scrollLeft=a.offsetLeft-(n.clientWidth-a.offsetWidth)/2;})();</script>'
)
SUBSTACK_ACTION = "https://ryzm6121.substack.com/subscribe"

BRIEF_CSS = """<link rel="stylesheet" href="/assets/css/dashboard.css">
<link rel="stylesheet" href="/assets/css/palette.css">
<link rel="stylesheet" href="/assets/css/thumbs.css">
<style>
  .briefs-wrap { max-width: 960px; margin: 0 auto; padding: 12px 28px 64px; }
  .brief-head { max-width: 70ch; margin-bottom: 24px; }
  .brief-crumb { font-family: var(--mono); font-size: 11.5px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--accent-ink); font-weight: 600; display: flex; gap: 8px; align-items: center; }
  .brief-crumb a { color: var(--accent-ink); text-decoration: none; }
  .brief-crumb a:hover { text-decoration: underline; }
  .brief-title { font-family: var(--serif); font-size: clamp(28px, 4.2vw, 40px); font-weight: 500; line-height: 1.15; letter-spacing: -0.02em; margin: 10px 0 12px; color: var(--text); }
  .brief-desc { font-size: 17.5px; line-height: 1.55; color: var(--text-2); margin: 0 0 14px; }
  .brief-meta { font-family: var(--mono); font-size: 12px; color: var(--text-muted); display: flex; flex-wrap: wrap; gap: 6px 14px; padding-bottom: 18px; border-bottom: 1px solid var(--border); }
  .brief-meta a { color: inherit; text-decoration: underline; text-underline-offset: 3px; }
  .brief-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
  .brief-tag { font-family: var(--mono); font-size: 11px; color: var(--text-muted); background: var(--surface-2); padding: 3px 9px; border-radius: 999px; }
  .brief-body { max-width: 68ch; font-size: 16.5px; line-height: 1.75; color: var(--text-2); }
  .brief-body h2 { font-family: var(--serif); font-size: 24px; font-weight: 500; letter-spacing: -0.015em; color: var(--text); margin: 34px 0 12px; line-height: 1.25; }
  .brief-body h3 { font-family: var(--sans); font-size: 17.5px; font-weight: 600; color: var(--text); margin: 24px 0 8px; }
  .brief-body p { margin: 0 0 16px; }
  .brief-body ul, .brief-body ol { margin: 0 0 18px 22px; }
  .brief-body li { margin-bottom: 7px; }
  .brief-body blockquote { margin: 20px 0; padding: 12px 18px; border-left: 3px solid var(--accent); background: var(--surface); color: var(--text-2); font-size: 15.5px; }
  .brief-body blockquote p:last-child { margin-bottom: 0; }
  .brief-body a { color: var(--accent-ink); text-decoration: underline; text-underline-offset: 2px; }
  .brief-body code { font-family: var(--mono); font-size: 13.5px; background: var(--surface-2); padding: 1px 5px; border-radius: 4px; }
  .brief-body hr { border: 0; border-top: 1px solid var(--border); margin: 28px 0; }
  .brief-body table { width: 100%; border-collapse: collapse; margin: 20px 0; font-size: 14.5px; }
  .brief-body th { text-align: left; font-family: var(--mono); font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-muted); border-bottom: 1px solid var(--text); padding: 8px 10px 8px 0; }
  .brief-body td { padding: 9px 10px 9px 0; border-bottom: 1px solid var(--border); vertical-align: top; }
  .brief-embed { margin: 26px 0; padding: 20px 22px; background: var(--surface); border: 1px solid var(--border-strong); border-radius: 12px; }
  .brief-embed.ryzm-dash { background-image: none !important; margin: 26px 0; padding: 20px 22px; }
  .be-head { display: flex; justify-content: space-between; align-items: baseline; gap: 10px 16px; flex-wrap: wrap; margin-bottom: 14px; }
  .be-kicker { font-family: var(--mono); font-size: 10.5px; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: var(--accent-ink); }
  .be-title { font-family: var(--serif); font-size: 20px; font-weight: 500; color: var(--text); margin: 2px 0 0; }
  .be-links { font-size: 12.5px; display: flex; gap: 12px; }
  .be-links a { color: var(--accent-ink); text-decoration: underline; text-underline-offset: 2px; }
  .be-grid { display: grid; grid-template-columns: 324px minmax(0, 1fr); gap: 18px; align-items: center; }
  .be-grid svg { width: 100%; height: auto; display: block; }
  .be-map-svg svg { width: 100%; height: auto; display: block; }
  .be-stats { font-size: 14px; line-height: 1.55; color: var(--text-2); }
  .be-regime { font-family: var(--serif); font-size: 20px; color: var(--text); margin-bottom: 6px; }
  .be-nums { font-family: var(--mono); font-size: 13px; color: var(--text); margin-bottom: 10px; }
  .be-drivers { margin: 0 0 8px 16px; font-size: 13.5px; color: var(--text-2); }
  .be-map-svg + .be-nums { margin-top: 14px; }
  .be-basis { margin: 0; font-size: 14px; line-height: 1.5; color: var(--text-2); }
  .be-narrow { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%%); }
  .be-now { margin: 14px 0 0 !important; padding: 12px 16px; border-left: 3px solid var(--accent); background: var(--surface-2); font-size: 15px !important; line-height: 1.6 !important; color: var(--text-2); }
  .be-now a { white-space: nowrap; }
  .be-foot { margin: 12px 0 0 !important; font-size: 13px !important; line-height: 1.5 !important; color: var(--text-muted); }
  .brief-list { list-style: none; margin: 24px 0 40px; padding: 0; border-top: 1px solid var(--border); }
  .brief-card { padding: 22px 0; border-bottom: 1px solid var(--border); }
  .brief-card-meta { font-family: var(--mono); font-size: 11.5px; color: var(--text-muted); display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }
  .brief-card-cat { color: var(--accent-ink); font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; }
  .brief-card h2 { font-family: var(--serif); font-size: 24px; font-weight: 500; line-height: 1.25; margin: 0 0 8px; }
  .brief-card h2 a { color: var(--text); text-decoration: none; }
  .brief-card h2 a:hover { color: var(--accent-ink); }
  .brief-card p { font-size: 15.5px; line-height: 1.6; color: var(--text-2); margin: 0; max-width: 66ch; }
  .brief-related { margin: 40px 0 28px; padding-top: 22px; border-top: 1px solid var(--border); max-width: 68ch; }
  .brief-related h2 { font-family: var(--mono); font-size: 11.5px; letter-spacing: 0.12em; text-transform: uppercase; color: var(--text-muted); margin: 0 0 12px; }
  .brief-related ul { list-style: none; padding: 0; margin: 0; }
  .brief-related li { padding: 8px 0; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  .brief-related a { color: var(--text); text-decoration: none; font-family: var(--serif); font-size: 17px; }
  .brief-related a:hover { color: var(--accent-ink); }
  .brief-related span { font-family: var(--mono); font-size: 12px; color: var(--text-muted); }
  @media (max-width: 720px) {
    .briefs-wrap { padding: 8px 16px 48px; }
    .be-grid { grid-template-columns: minmax(0, 1fr); }
    .be-grid svg { max-width: 348px; margin: 0 auto; }
  }
</style>"""


def _parse_front_matter(text, path):
    if "\u2014" in text or "\u2013" in text:
        raise ValueError("%s contains forbidden em dash or en dash" % path)
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
    if not m:
        raise ValueError("%s missing YAML front matter (--- ... ---)" % path)
    raw_meta, body = m.group(1), m.group(2).strip()
    meta = {}
    for line in raw_meta.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip().lower()
        v = v.strip()
        if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
            v = v[1:-1]
        meta[k] = v
    for req in ("title", "date", "description"):
        if not meta.get(req):
            raise ValueError("%s missing required front matter field: %s" % (path, req))
    tags = [t.strip() for t in (meta.get("tags") or "").split(",") if t.strip()]
    return {
        "title": meta["title"],
        "date": meta["date"],
        "modified": meta.get("updated") or meta["date"],
        "description": meta["description"],
        "category": meta.get("category") or "Korea Bridge",
        "tags": tags,
        "og": meta.get("og") or "/og-image.png",
        "card": meta.get("card") or "",
        "body": body,
    }


def _inline_md(text):
    out = html.escape(text)
    out = re.sub(r"`([^`]+)`", lambda m: "<code>%s</code>" % m.group(1), out)
    out = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: '<a href="%s"%s>%s</a>'
        % (
            m.group(2),
            ' rel="noopener" target="_blank"' if m.group(2).startswith(("http://", "https://")) else "",
            m.group(1),
        ),
        out,
    )
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", out)
    return out


def _stamp(state):
    return (state.get("compass") or {}).get("snapshot_stamp") or state.get("as_of") or ""


def _fresh(state):
    """The bubbles with a current value. The pipeline keeps an old one, marked stale, when a source fails."""
    return [b for b in (state.get("bubble_map") or {}).get("bubbles") or [] if not b.get("stale")]


def _top_tension(state, name=tools_pages._short):
    bubbles = sorted(_fresh(state), key=lambda b: -float(b.get("tension", 0)))
    return ", ".join("%s (%d)" % (name(b), reading_aids.whole(b.get("tension"))) for b in bubbles[:3])


def _won(state):
    """'USD/KRW 1,339.50 (Dec 17)' from a map reading, or ''."""
    for b in _fresh(state):
        if b.get("id") == "krw" and b.get("metric_value"):
            return "USD/KRW %s (%s)" % (b["metric_value"], reading_aids.reading_day(b).replace(" (weekend quote)", ", weekend quote"))
    return ""


def _live_now(kind, live):
    """The line under a kept picture that follows the dashboard. assets/js/brief-embeds.js writes the same words."""
    cp, rg = live.get("compass") or {}, live.get("regime") or {}
    if kind == "regime-dial":
        text = "%s, rate pressure %s, liquidity flow %s." % (rg.get("label") or "", tools_pages._sgn(cp.get("y", 0)), tools_pages._sgn(cp.get("x", 0))) if rg.get("label") else ""
        if text and cp.get("stale"):
            text = "waiting for new data. Last complete reading: " + text
        link = '<a href="/regime-dial/">Open the live dial</a>'
    else:
        top, won = _top_tension(live, lambda b: b.get("short") or b.get("label") or ""), _won(live)
        text = "%sHighest tension: %s." % (won + ". " if won else "", top) if top else ""
        link = '<a href="/priced-in-map/">Open the live map</a>'
    text = text or "waiting for new data."
    if not _stamp(live):
        return '<p class="be-now">%s</p>' % link
    return '<p class="be-now"><strong>Live now, <span data-be-now="stamp">%s</span></strong> <span data-be-now="%s">%s</span> %s</p>' % (
        html.escape(_stamp(live)), kind, html.escape(text), link)


def _render_embed(kind, state, idx, kept=None):
    """The dial or the map. With the reading the brief was written from, the picture is that reading and stays so."""
    if kept and kind == "priced-in-map" and not kept["bubble_map"]["bubbles"]:
        kept = None  # the reading had a dial and no map
    shown = kept or state
    cp, rg, stamp = shown.get("compass") or {}, shown.get("regime") or {}, html.escape(_stamp(shown))
    if kind not in ("regime-dial", "priced-in-map"):
        raise ValueError("Unknown brief embed shortcode: %s" % kind)
    dial = kind == "regime-dial"
    kicker = "Reading used in this brief" if kept else "Live RYZM tool"
    basis = "%s. This picture stays as it was." % stamp if kept else "%s. Changes with each dashboard update." % stamp
    if dial and not kept and cp.get("stale"):
        basis = "%s. Waiting for new data, this is the last complete reading." % stamp
    if not dial:  # an old value kept after a failed source is not drawn
        shown = dict(shown, bubble_map=dict(shown.get("bubble_map") or {}, bubbles=_fresh(shown)))
    if dial:
        body = """<div class="be-grid">
    <div>%s</div>
    <div class="be-stats">
      <div class="be-regime">%s</div>
      <div class="be-nums"><span class="nowrap">Rate pressure %s &middot;</span> <span class="nowrap">Liquidity flow %s</span></div>
      <ul class="be-drivers">%s</ul>
    </div>
  </div>""" % (tools_pages.render_compass_svg(shown, svg_id="embed-compass-%d" % idx), html.escape(rg.get("label") or ""),
               tools_pages._sgn(cp.get("y", 0)), tools_pages._sgn(cp.get("x", 0)),
               "".join("<li>%s</li>" % html.escape(d.get("text", "")) for d in (rg.get("drivers") or [])[:3]))
    else:
        still = lambda svg: svg.replace('role="group"', 'role="img"', 1).replace(" Select a bubble for details.", "", 1)  # noqa: E731
        rows = reading_aids.map_rows((shown.get("bubble_map") or {}).get("bubbles") or [])
        body = """<div class="be-map-svg">%s</div>
  <div class="be-map-svg be-narrow" aria-hidden="true">%s</div>
  <p class="be-nums">%s%s</p>%s""" % (
            still(tools_pages.render_bubble_svg(shown, svg_id="embed-bubble-%d" % idx, width=520, height=300)),
            still(tools_pages.render_bubble_svg(shown, svg_id="embed-bubble-%d-narrow" % idx, width=330, height=330)),
            html.escape(_won(shown)) + " &middot; " if _won(shown) else "", html.escape("Highest tension: " + _top_tension(shown) if _top_tension(shown) else "No current readings."),
            '\n  <details class="map-table"><summary>View this map as a table</summary>\n%s</details>' % rows if rows else "")
    return """<figure class="brief-embed ryzm-dash is-ready" data-theme="paper" data-embed="%s">
  <div class="be-head">
    <div>
      <div class="be-kicker">%s</div>
      <div class="be-title">%s</div>
    </div>
    <p class="be-basis">%s</p>
  </div>
  %s
  %s
  <p class="be-foot"><span>Sourced public data &middot; not a forecast</span></p>
</figure>""" % (kind, kicker, "RYZM Regime Dial" if dial else "RYZM Priced-In Bubble Map", basis, body,
                _live_now(kind, state) if kept else _live_now(kind, {}))



def render_markdown(md_text, state, kept=None):
    lines = md_text.splitlines()
    out = []
    i = 0
    embed_idx = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        em = re.fullmatch(r"\{\{\s*(regime-dial|priced-in-map)\s*\}\}", stripped)
        if em:
            embed_idx += 1
            out.append(_render_embed(em.group(1), state, embed_idx, kept))
            i += 1
            continue

        if re.fullmatch(r"-{3,}", stripped):
            out.append("<hr>")
            i += 1
            continue

        hm = re.match(r"^(#{2,3})\s+(.+)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            out.append("<h%d>%s</h%d>" % (lvl, _inline_md(hm.group(2).strip()), lvl))
            i += 1
            continue

        if stripped.startswith("> "):
            q_lines = []
            while i < n and lines[i].strip().startswith("> "):
                q_lines.append(lines[i].strip()[2:])
                i += 1
            out.append("<blockquote><p>%s</p></blockquote>" % " ".join(_inline_md(x) for x in q_lines))
            continue

        if stripped.startswith("|") and i + 1 < n and re.match(r"^\|[\s:|-]+\|?$", lines[i + 1].strip()):
            headers = [cell.strip() for cell in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append([cell.strip() for cell in lines[i].strip().strip("|").split("|")])
                i += 1
            ths = "".join("<th>%s</th>" % _inline_md(h) for h in headers)
            trs = "".join(
                "<tr>%s</tr>" % "".join("<td>%s</td>" % _inline_md(cell) for cell in row)
                for row in rows
            )
            out.append("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (ths, trs))
            continue

        if re.match(r"^[-*]\s+", stripped):
            items = []
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            out.append("<ul>%s</ul>" % "".join("<li>%s</li>" % _inline_md(x) for x in items))
            continue

        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            out.append("<ol>%s</ol>" % "".join("<li>%s</li>" % _inline_md(x) for x in items))
            continue

        para = []
        while i < n:
            cur = lines[i].strip()
            if (
                not cur
                or re.match(r"^(#{2,3}\s+|[-*]\s+|\d+\.\s+|>\s+|\||-{3,}$|\{\{)", cur)
            ):
                break
            para.append(cur)
            i += 1
        out.append("<p>%s</p>" % _inline_md(" ".join(para)))

    return "\n".join(out), embed_idx > 0


def _fmt_date(iso):
    try:
        dt = datetime.strptime(iso[:10], "%Y-%m-%d")
        return dt.strftime("%b %d, %Y").replace(" 0", " ")
    except ValueError:
        return iso


def _iso_dt(iso):
    if "T" in iso:
        return iso
    return iso[:10] + "T09:00:00+09:00"


def _clip_desc(text, limit=155):
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(",;:.") + "…"


def _prepare_shell(url, title, desc, og_image, og_type="article", published=None):
    desc = _clip_desc(desc, 155)
    shell = open(SHELL, encoding="utf-8").read()
    head, rest = shell.split("<main>", 1)
    _old_main, tail = rest.split("</main>", 1)
    old_title = re.search(r"<title>(.*?)</title>", head).group(1)
    old_desc = re.search(r'<meta name="description" content="([^"]*)"', head).group(1)
    head = head.replace(old_title, html.escape(title)).replace(old_desc, html.escape(desc))
    head = head.replace("https://ryzm.app/about/", url)
    head = re.sub(r'(<meta\s+property="og:type"\s+content=")[^"]+(")', r"\g<1>%s\g<2>" % og_type, head)
    og_full = og_image if og_image.startswith("http") else (SITE + (og_image if og_image.startswith("/") else "/" + og_image))
    head = re.sub(
        r'(<meta\s+(?:property="og:image"|name="twitter:image")\s+content=")[^"]+(")',
        r"\g<1>%s\g<2>" % og_full,
        head,
    )
    alt = html.escape(title)
    if 'property="og:image:alt"' not in head:
        head = head.replace(
            '<meta property="og:image:height" content="630">',
            '<meta property="og:image:height" content="630">\n'
            '<meta property="og:image:alt" content="%s">' % alt,
            1,
        )
    if 'name="twitter:description"' not in head:
        head = head.replace(
            '<meta name="twitter:title" content="%s">' % html.escape(title),
            '<meta name="twitter:title" content="%s">\n'
            '<meta name="twitter:description" content="%s">' % (html.escape(title), html.escape(desc)),
            1,
        )
    if published and 'property="article:published_time"' not in head:
        head = head.replace(
            '<meta property="og:type" content="%s">' % og_type,
            '<meta property="og:type" content="%s">\n'
            '<meta property="article:published_time" content="%s">' % (og_type, html.escape(published)),
            1,
        )
    head = re.sub(r'<script type="application/ld\+json"[^>]*>.*?</script>', "", head, flags=re.S)
    head = c.inject_head(head, BRIEF_CSS)
    return head, tail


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


def load_briefs():
    if not os.path.isdir(CONTENT_DIR):
        return []
    briefs = []
    for name in sorted(os.listdir(CONTENT_DIR)):
        if not name.endswith(".md") or name.lower() == "readme.md":
            continue
        slug = name[:-3]
        path = os.path.join(CONTENT_DIR, name)
        item = _parse_front_matter(open(path, encoding="utf-8").read(), path)
        item["slug"] = slug
        item["path"] = "/briefs/%s/" % slug
        words = len(re.findall(r"[A-Za-z0-9]+", re.sub(r"\{\{[^}]+\}\}", " ", item["body"])))
        item["word_count"] = words
        item["read_min"] = max(1, math.ceil(words / 220))
        briefs.append(item)
    briefs.sort(key=lambda b: (b["date"], b["slug"]), reverse=True)
    return briefs


def _require_og_asset(og):
    """A brief that points at /assets/...png must have the committed base64."""
    if not og.startswith("/assets/") or not og.endswith(".png"):
        return
    rel = og.lstrip("/") + ".b64"
    path = os.path.join(ROOT, rel)
    if not os.path.isfile(path):
        raise ValueError(
            "missing share card %s. Run: uv run --with pillow python3 scripts/render_share_card.py" % rel
        )


def patch_chrome(root=None):
    """Add the Briefs link to existing static pages. Idempotent. Does not touch Breaking or Feed."""
    root = root or ROOT
    header_plain = '      <a href="/notes/">Notes</a>'
    header_active = '      <a href="/notes/" class="active">Notes</a>'
    footer = '      <a href="/notes/">Daily Briefs</a>'
    home_old = (
        '      <a class="panel-more" href="/notes/">All briefs</a>\n'
        '    </article>\n'
        '    <!-- /home-latest-brief -->'
    )
    home_new = (
        '      <a class="panel-more" href="/notes/">All daily briefs</a>\n'
        '      <a class="panel-more" href="/briefs/">Korea Bridge briefs</a>\n'
        '    </article>\n'
        '    <!-- /home-latest-brief -->'
    )
    arch_old = '      <a class="panel-more" href="/notes/">All briefs</a>\n    </section>'
    arch_new = (
        '      <a class="panel-more" href="/notes/">All daily briefs</a>\n'
        '      <a class="panel-more" href="/briefs/">Korea Bridge briefs</a>\n'
        '    </section>'
    )
    sub_old = 'You can also read the <a href="/notes/">Daily Briefs</a>'
    sub_new = 'You can also read the <a href="/briefs/">Korea Bridge briefs</a>, the <a href="/notes/">Daily Briefs</a>'
    changed = 0
    skip = {".git", "scripts", "node_modules", ".vercel", "sources"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for name in filenames:
            if not name.endswith(".html"):
                continue
            path = os.path.join(dirpath, name)
            text = open(path, encoding="utf-8").read()
            orig = text
            if 'href="/briefs/"' not in text:
                if header_active in text:
                    text = text.replace(header_active, '      <a href="/briefs/">Briefs</a>\n' + header_active, 1)
                elif header_plain in text:
                    text = text.replace(header_plain, '      <a href="/briefs/">Briefs</a>\n' + header_plain, 1)
                if footer in text:
                    text = text.replace(footer, '      <a href="/briefs/">Briefs</a>\n' + footer, 1)
            if home_old in text:
                text = text.replace(home_old, home_new, 1)
            if arch_old in text and "Korea Bridge briefs" not in text:
                text = text.replace(arch_old, arch_new, 1)
            if sub_old in text and "Korea Bridge briefs" not in text:
                text = text.replace(sub_old, sub_new, 1)
            if "data-ryzm-nav" not in text and "<header>" in text and "</body>" in text:
                text = text.replace("</body>", NAV_SCRIPT + "\n</body>", 1)
            if text != orig:
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
                changed += 1
    return changed


def _rfc822(iso):
    d = datetime.fromisoformat(iso)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return email.utils.format_datetime(d)


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _url_block(loc, lastmod, freq):
    freq_xml = ("\n    <changefreq>%s</changefreq>" % freq) if freq else ""
    return "  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>%s\n  </url>\n" % (loc, lastmod, freq_xml)


_BRIEF_URL_RE = re.compile(r"  <url>\n    <loc>https://ryzm\.app/briefs/[^<]*</loc>\n.*?</url>\n", re.S)


def sync_sitemap(briefs):
    """Idempotent: if the /briefs/ blocks are already current, sitemap.xml is left byte-identical."""
    path = os.path.join(ROOT, "sitemap.xml")
    text = _read_text(path)
    blocks = []
    if briefs:
        last = max(b["modified"][:10] for b in briefs)
        blocks.append(_url_block(SITE + "/briefs/", last, "daily"))
        for b in briefs:
            blocks.append(_url_block(SITE + b["path"], b["modified"][:10], None))
    if sorted(_BRIEF_URL_RE.findall(text)) == sorted(blocks):
        return False
    text = _BRIEF_URL_RE.sub("", text)
    text = text.replace("</urlset>", "".join(blocks) + "</urlset>", 1)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def _strip_brief_rss_items(text):
    out = []
    pos = 0
    for m in re.finditer(r"<item>.*?</item>\n?", text, re.S):
        out.append(text[pos:m.start()])
        if "/briefs/" not in m.group(0):
            out.append(m.group(0))
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def _pub_ts(block):
    m = re.search(r"<pubDate>(.*?)</pubDate>", block)
    try:
        return email.utils.parsedate_to_datetime(m.group(1)).timestamp() if m else 0.0
    except (TypeError, ValueError):
        return 0.0


def sync_rss(briefs):
    """Idempotent: brief items are merged into the existing newest-first item list (stable
    order), and lastBuildDate is the later of the current value and the newest brief."""
    chunks = []
    for b in briefs:
        link = SITE + b["path"]
        desc = (b["description"] or "").replace("]]>", "]]]]><![CDATA[>")
        chunks.append(
            "<item>\n<title>%s</title>\n<link>%s</link>\n"
            '<guid isPermaLink="true">%s</guid>\n<pubDate>%s</pubDate>\n'
            "<description><![CDATA[%s]]></description>\n</item>\n"
            % (html.escape(b["title"]), link, link, _rfc822(_iso_dt(b["date"])), desc)
        )
    stamp = _rfc822(_iso_dt(max(b["date"] for b in briefs))) if briefs else None
    for name in ("rss.xml", "feed.xml"):
        path = os.path.join(ROOT, name)
        orig = _read_text(path)
        text = _strip_brief_rss_items(orig)
        others = [m.group(0) for m in re.finditer(r"<item>.*?</item>\n?", text, re.S)]
        others = [o if o.endswith("\n") else o + "\n" for o in others]
        merged = sorted(others + chunks, key=_pub_ts, reverse=True)  # sorted() is stable
        text = re.sub(r"<item>.*?</item>\n?", "", text, flags=re.S)
        cur = re.search(r"<lastBuildDate>(.*?)</lastBuildDate>", text)
        if stamp and (not cur or _pub_ts("<pubDate>%s</pubDate>" % cur.group(1)) < _pub_ts("<pubDate>%s</pubDate>" % stamp)):
            if cur:
                text = text.replace(cur.group(0), "<lastBuildDate>%s</lastBuildDate>" % stamp, 1)
            # no lastBuildDate yet: the anchor branch below adds the items; header stays as is
        blob = "".join(merged)
        marker = re.search(r"<lastBuildDate>.*?</lastBuildDate>\n", text)
        if marker:
            text = text[:marker.end()] + blob + text[marker.end():]
        else:
            anchor = "<language>en-us</language>\n"
            if anchor not in text:
                raise SystemExit("%s is missing the channel header" % name)
            text = text.replace(anchor, anchor + blob, 1)
        if text != orig:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)


def sync_llms(briefs):
    path = os.path.join(ROOT, "llms.txt")
    s = open(path, encoding="utf-8").read()
    bullet = "- Korea Bridge briefs (full text on this site): %s/briefs/" % SITE
    anchor = "- Daily briefs (full text on this site): %s/notes/" % SITE
    if bullet not in s and anchor in s:
        s = s.replace(anchor, anchor + "\n" + bullet, 1)
    full = "- Full text of reference pages for AI assistants: %s/llms-full.txt" % SITE
    if full not in s and bullet in s:
        s = s.replace(bullet, bullet + "\n" + full, 1)
    lines = ["## Briefs", "", "Korea Bridge briefs on ryzm.app. Index: %s/briefs/" % SITE, ""]
    for b in briefs:
        lines.append("- [%s](%s%s) (%s): %s" % (
            b["title"], SITE, b["path"], _fmt_date(b["date"]), b["description"]))
    block = "\n".join(lines) + "\n\n"
    if re.search(r"^## Briefs\b", s, re.M):
        s = re.sub(r"^## Briefs\b.*?(?=^## |\Z)", lambda m: block, s, count=1, flags=re.M | re.S)
    else:
        m = re.search(r"^## Reference\b", s, re.M)
        if m:
            s = s[:m.start()] + block + s[m.start():]
        else:
            s = s.rstrip("\n") + "\n\n" + block
    if not s.endswith("\n"):
        s += "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def sync_search(briefs):
    path = os.path.join(ROOT, "search-index.json")
    data = json.load(open(path, encoding="utf-8"))
    items = [it for it in data.get("items") or [] if not str(it.get("url") or "").startswith("/briefs/")]
    fresh = [{
        "kind": "Brief",
        "title": b["title"],
        "url": b["path"],
        "date": _iso_dt(b["date"]),
        "date_label": _fmt_date(b["date"]),
        "summary": b["description"],
        "tags": b["tags"],
        "categories": [b["category"]],
    } for b in briefs]
    data["items"] = sorted(fresh + items, key=lambda it: str(it.get("date") or ""), reverse=True)  # stable
    data["count"] = len(data["items"])
    out = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    if out != _read_text(path):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(out)


HOME_LATEST_RE = re.compile(r"    <!-- home-latest-brief -->.*?    <!-- /home-latest-brief -->", re.S)


def update_home_latest(briefs, path=None):
    """Point the home page Latest Brief panel at the newest Korea Bridge brief."""
    if not briefs:
        return False
    path = path or os.path.join(ROOT, "index.html")
    if not os.path.exists(path):
        return False
    b = sorted(briefs, key=lambda x: x["date"], reverse=True)[0]
    block = (
        "    <!-- home-latest-brief -->\n"
        '    <article class="home-panel" aria-labelledby="latest-brief-title">\n'
        '      <div class="section-title" id="latest-brief-title">Latest Brief</div>\n'
        '      <a class="panel-feature" href="%s">\n'
        '        <div class="meta"><time datetime="%s">%s</time><span class="cat-label">%s</span></div>\n'
        "        <h2>%s</h2>\n"
        "        <p>%s</p>\n"
        "      </a>\n"
        '      <a class="panel-more" href="/briefs/">All briefs</a>\n'
        '      <a class="panel-more" href="/notes/">Daily briefs archive</a>\n'
        "    </article>\n"
        "    <!-- /home-latest-brief -->"
    ) % (
        b["path"],
        html.escape(_iso_dt(b["date"])),
        html.escape(_fmt_date(b["date"])),
        html.escape(b.get("category") or "Korea Bridge"),
        html.escape(b["title"]),
        html.escape(b.get("description") or b.get("desc") or ""),
    )
    text = open(path, encoding="utf-8").read()
    new, n = HOME_LATEST_RE.subn(lambda _m: block, text, count=1)
    if not n or new == text:
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    return True


def build_all(state=None, embeds_only=False):
    """Build the Korea Bridge briefs.

    embeds_only=True is what the dashboard render (scripts/pipeline/render.py) uses:
    it rewrites only /briefs/<slug>/index.html so the live-tool embeds follow the
    new snapshot. It never touches /briefs/index.html, the manifest, sitemap.xml,
    rss.xml, feed.xml, llms.txt, llms-full.txt, search-index.json, the home page
    Latest Brief panel, or any page outside /briefs/<slug>/. Run build_briefs.py
    without the flag (full build) only when a brief itself changes.
    """
    state = state or c.read_json(os.path.join(c.DATA, "dashboard_state.json")) or {}
    briefs = load_briefs()
    for b in briefs:
        _require_og_asset(b["og"])
    os.makedirs(OUT_DIR, exist_ok=True)
    if not embeds_only:
        for slug in brief_snapshots.keep(briefs):
            print("WARNING no saved dashboard reading for %s: its tools show the live one" % slug)
        patch_chrome()
        update_home_latest(briefs)

        # Prune deleted slugs cleanly while keeping index.html and manifest.json
        keep = {b["slug"] for b in briefs}
        if os.path.exists(MANIFEST):
            old = json.load(open(MANIFEST, encoding="utf-8")).get("slugs", [])
            for slug in set(old) - keep:
                d = os.path.join(OUT_DIR, slug)
                if os.path.isdir(d):
                    shutil.rmtree(d)

    readings = brief_snapshots.load()
    for b in briefs:
        url = SITE + b["path"]
        title = "%s · RYZM Briefs" % b["title"]
        head, tail = _prepare_shell(
            url, title, b["description"], b["og"], og_type="article", published=_iso_dt(b["date"]),
        )
        body_html, has_embeds = render_markdown(b["body"], state, readings.get(b["slug"]))
        og_full = b["og"] if b["og"].startswith("http") else (SITE + (b["og"] if b["og"].startswith("/") else "/" + b["og"]))
        ld = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": b["title"],
            "description": b["description"],
            "url": url,
            "mainEntityOfPage": {"@type": "WebPage", "@id": url},
            "image": og_full,
            "datePublished": _iso_dt(b["date"]),
            "dateModified": _iso_dt(b["modified"]),
            "articleSection": b["category"],
            "keywords": b["tags"],
            "inLanguage": "en-US",
            "author": ORG_LD,
            "publisher": ORG_LD,
        }
        tags_html = (
            '<div class="brief-tags">%s</div>'
            % "".join('<span class="brief-tag">%s</span>' % html.escape(t) for t in b["tags"])
            if b["tags"]
            else ""
        )
        others = []
        idx = next((i for i, x in enumerate(briefs) if x["slug"] == b["slug"]), None)
        if idx is not None and len(briefs) >= 2:
            for cand in (briefs[(idx + 1) % len(briefs)], briefs[(idx - 1) % len(briefs)]):
                if cand["slug"] != b["slug"] and all(o["slug"] != cand["slug"] for o in others):
                    others.append(cand)
        for cand in briefs:
            if len(others) >= 3:
                break
            if cand["slug"] != b["slug"] and all(o["slug"] != cand["slug"] for o in others):
                others.append(cand)
        rel_html = ""
        if others:
            rel_items = "".join(
                '<li><a href="%s">%s</a><span>%s</span></li>'
                % (x["path"], html.escape(x["title"]), html.escape(_fmt_date(x["date"])))
                for x in others
            )
            rel_html = '<section class="brief-related"><h2>More RYZM Briefs</h2><ul>%s</ul></section>' % rel_items
        rel_html += TOOLS_RELATED

        bc_ld = {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": "Briefs", "item": SITE + "/briefs/"},
                {"@type": "ListItem", "position": 3, "name": b["title"], "item": url},
            ],
        }
        embed_js = '<script src="/assets/js/brief-embeds.js" defer></script>' if has_embeds else ""
        main = """<main>
<div class="briefs-wrap">
  <article>
    <header class="brief-head">
      <div class="brief-crumb"><a href="/briefs/">Briefs</a> <span>/</span> <span>%s</span></div>
      <h1 class="brief-title">%s</h1>
      <p class="brief-desc">%s</p>
      <div class="brief-meta">
        <span>By <a href="/about/">RYZM</a></span>
        <span>Published %s</span>
        <span>%d min read</span>
        <span>Not a forecast or investment advice</span>
      </div>
      %s
    </header>
    <div class="brief-body">
%s
    </div>
  </article>
  %s
  %s
</div>
<script type="application/ld+json">%s</script>
<script type="application/ld+json">%s</script>
%s
</main>""" % (
            html.escape(b["category"]),
            html.escape(b["title"]),
            html.escape(b["description"]),
            html.escape(_fmt_date(b["date"])),
            b["read_min"],
            tags_html,
            body_html,
            rel_html,
            _subscribe_block("sub-email-brief"),
            json.dumps(ld, ensure_ascii=False).replace("</", "<\\/"),
            json.dumps(bc_ld, ensure_ascii=False).replace("</", "<\\/"),
            embed_js,
        )
        d = os.path.join(OUT_DIR, b["slug"])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8", newline="\n") as f:
            f.write(site_chrome.set_header(head + main + tail, url))

    if embeds_only:
        return len(briefs)

    write_index(briefs)

    manifest = {
        "slugs": [b["slug"] for b in briefs],
        "items": [
            {
                "slug": b["slug"],
                "path": b["path"],
                "title": b["title"],
                "date": _iso_dt(b["date"]),
                "modified": _iso_dt(b["modified"]),
                "desc": b["description"],
                "type": b["category"],
                "tags": b["tags"],
                "og": b["og"],
            }
            for b in briefs
        ],
    }
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=1, ensure_ascii=False)
        f.write("\n")
    sync_sitemap(briefs)
    sync_rss(briefs)
    sync_llms(briefs)
    sync_search(briefs)
    import build_llms_full  # noqa: E402  (same scripts/ folder)
    build_llms_full.build()
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeline"))
    import thumbs  # noqa: E402  (photo thumbnails follow the brief list)
    thumbs.write()
    return len(briefs)


def write_index(briefs):
    """Render the archive without changing article pages, feeds or the homepage."""
    from build_articles import subscribe_form

    idx_url = SITE + "/briefs/"
    idx_title = "Briefs · RYZM"
    idx_desc = (
        "Korea Bridge briefs connect US rates, dollar liquidity and FX flows to Korean markets, "
        "policy and corporate earnings. New briefs run here and in RSS."
    )
    head, tail = _prepare_shell(idx_url, idx_title, idx_desc, "/og-image.png", og_type="website")
    cards = []
    ld_items = []
    for pos, b in enumerate(briefs, 1):
        cards.append(
            '<li class="brief-card">'
            '<div class="brief-card-meta"><span class="brief-card-cat">%s</span>'
            '<span>%s</span><span>%d min read</span></div>'
            '<h2><a href="%s">%s</a></h2>'
            '<p>%s</p>'
            "</li>"
            % (
                html.escape(b["category"]),
                html.escape(_fmt_date(b["date"])),
                b["read_min"],
                b["path"],
                html.escape(b["title"]),
                html.escape(b["description"]),
            )
        )
        ld_items.append(
            {
                "@type": "ListItem",
                "position": pos,
                "url": SITE + b["path"],
                "name": b["title"],
            }
        )
    idx_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": idx_url,
        "url": idx_url,
        "name": "RYZM Briefs",
        "description": idx_desc,
        "inLanguage": "en-US",
        "isPartOf": {"@id": SITE + "/#website"},
        "mainEntity": {"@type": "ItemList", "itemListElement": ld_items},
    }
    list_html = (
        '<ul class="brief-list">%s</ul>' % "".join(cards)
        if cards
        else '<p class="brief-desc">New Korea Bridge briefs appear here.</p>'
    )
    idx_bc_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": "Briefs", "item": idx_url},
        ],
    }
    idx_main = """<main>
<link rel="stylesheet" href="/assets/css/dispatch.css">
<div class="briefs-wrap dispatch">
  %s
  <header class="dispatch-head">
    <div>
      <p class="dispatch-kicker">FLAGSHIP SERIES · KOREA BRIDGE</p>
      <h1 class="brief-title">Macro briefs linking US funding to Korea.</h1>
      <p class="dispatch-lead">RYZM connects US rates, dollar liquidity and FX flows to Korean markets, policy and corporate earnings. Each brief examines a market assumption and what could overturn it.</p>
    </div>
    <section class="dispatch-box">
      <h2>Get RYZM by email</h2>
      %s
    </section>
  </header>
  <div class="dispatch-links">
    <a href="/notes/">Daily Briefs archive</a><a href="/regime-dial/">Regime Dial</a><a href="/priced-in-map/">Priced-In Map</a><a href="/rss.xml">RSS</a>
  </div>
  %s
  %s
</div>
<script type="application/ld+json">%s</script>
<script type="application/ld+json">%s</script>
</main>""" % (
        site_chrome.tabs_for(idx_url),
        subscribe_form("sub-email-briefs-top", placeholder="you@example.com", button=site_chrome.SUBSCRIBE,
                       note="A Monday note on US and Korean markets, plus true stories from history and science, free via Substack. Full briefs are published on this page and in the RSS feed, not by email."),
        list_html,
        _subscribe_block("sub-email-briefs-idx"),
        json.dumps(idx_ld, ensure_ascii=False).replace("</", "<\\/"),
        json.dumps(idx_bc_ld, ensure_ascii=False).replace("</", "<\\/"),
    )
    with open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(site_chrome.set_header(head + idx_main + tail, idx_url))


if __name__ == "__main__":
    n = build_all()
    print("BRIEFS built=%d" % n)
