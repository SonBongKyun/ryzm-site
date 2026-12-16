#!/usr/bin/env python3
"""Write /llms-full.txt: the full text of RYZM's evergreen pages in one Markdown file.

AI search crawlers and agents read llms.txt for the map and llms-full.txt for the
content. This file carries the pages an answer engine should quote: About, the two
tool pages (method, current reading, FAQ), every Korea Bridge brief, and every
Frameworks article. Market closes and Breaking rows are left out on purpose: they
are dated news, not reference material.

Run from the repo root:  python3 scripts/build_llms_full.py
The full build_briefs.py run (not the dashboard render) also calls build().
"""
import html
import json
import os
import re
from html.parser import HTMLParser

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SITE = "https://ryzm.app"
OUT = os.path.join(ROOT, "llms-full.txt")

SKIP_TAGS = {"script", "style", "svg", "nav", "form", "button", "noscript", "figure", "template", "select", "input"}
BLOCK_PREFIX = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "li": "- "}
BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "dt", "dd", "blockquote", "tr", "summary", "div", "section", "br"}


class _Text(HTMLParser):
    """Turn an HTML fragment into plain Markdown-ish lines. Keeps headings, lists and links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.buf, self.skip, self.prefix, self.href = [], [], 0, "", None

    def _flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if text:
            self.out.append(self.prefix + text)
        self.buf, self.prefix = [], ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip or tag in SKIP_TAGS or "hidden" in a or a.get("aria-hidden") == "true":
            if tag not in ("br", "input", "img"):
                self.skip += 1
            return
        if tag in BLOCKS:
            self._flush()
            self.prefix = BLOCK_PREFIX.get(tag, "")
        if tag == "a":
            href = a.get("href") or ""
            self.href = (SITE + href) if href.startswith("/") else (href if href.startswith("http") else None)
            self.buf.append("[")

    def handle_endtag(self, tag):
        if self.skip:
            if tag not in ("br", "input", "img"):
                self.skip -= 1
            return
        if tag == "a":
            self.buf.append("](%s)" % self.href if self.href else "]")
            if not self.href:
                # drop the bracket pair for in-page anchors
                joined = "".join(self.buf)
                i = joined.rfind("[")
                self.buf = [joined[:i] + joined[i + 1:-1]]
            self.href = None
        if tag in BLOCKS:
            self._flush()

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)

    def text(self):
        self._flush()
        lines, prev = [], None
        for line in self.out:
            if line != prev:
                lines.append(line)
            prev = line
        return "\n\n".join(lines)


def html_to_text(fragment):
    p = _Text()
    p.feed(fragment)
    return p.text()


def _read(rel):
    path = os.path.join(ROOT, rel)
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def _slice(page, start_pat, end_pat):
    m = re.search(start_pat, page, re.S)
    if not m:
        return ""
    rest = page[m.start():]
    e = re.search(end_pat, rest, re.S)
    return rest[: e.start()] if e else rest


def _meta(page, prop):
    m = re.search(r'<meta (?:property|name)="%s" content="([^"]*)"' % re.escape(prop), page)
    return html.unescape(m.group(1)) if m else ""


def _ld_dates(page):
    pub = re.search(r'"datePublished":\s*"([^"]+)"', page)
    mod = re.search(r'"dateModified":\s*"([^"]+)"', page)
    return (pub.group(1)[:10] if pub else ""), (mod.group(1)[:10] if mod else "")


def _doc(title, url, body, published="", updated="", kind=""):
    head = ["## %s" % title, "", "URL: %s" % url]
    if kind:
        head.append("Type: %s" % kind)
    if published:
        head.append("Published: %s" % published)
    if updated and updated != published:
        head.append("Updated: %s" % updated)
    body = re.sub(r"(?m)^# ", "### ", body)  # keep one H2 per document
    body = re.sub(r"(?m)^## ", "### ", body)
    return "\n".join(head) + "\n\n" + body.strip() + "\n"


def about_doc():
    page = _read("about/index.html")
    if not page:
        return None
    frag = _slice(page, r'<div class="prose">', r"</article>")
    pub, mod = _ld_dates(page)
    return _doc("About RYZM", SITE + "/about/", html_to_text(frag), pub, mod, "About")


def tool_doc(rel, url):
    page = _read(rel)
    if not page:
        return None
    title = html.unescape(re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S).group(1))
    title = re.sub(r"<[^>]+>", "", title).strip()
    summary = _slice(page, r'<section class="tool-summary"', r"</section>")
    prose = _slice(page, r'<article class="tool-prose">', r"</article>")
    body = (html_to_text(summary) + "\n\n" + html_to_text(prose)).strip()
    pub, mod = _ld_dates(page)
    return _doc(title, url, body, pub, mod, "Tool")


SHORTCODES = {
    "{{regime-dial}}": "(Live chart: RYZM Regime Dial, %s/regime-dial/)" % SITE,
    "{{priced-in-map}}": "(Live chart: RYZM Priced-In Bubble Map, %s/priced-in-map/)" % SITE,
}


def brief_docs():
    out = []
    manifest = json.loads(_read("briefs/manifest.json") or "{}")
    for it in sorted(manifest.get("items") or [], key=lambda x: x["date"], reverse=True):
        src = _read(os.path.join("content", "briefs", it["slug"] + ".md"))
        body = re.sub(r"\A---\n.*?\n---\n", "", src, flags=re.S)
        for code, text in SHORTCODES.items():
            body = body.replace(code, text)
        body = re.sub(r"\]\((/[^)]*)\)", lambda m: "](%s%s)" % (SITE, m.group(1)), body)
        body = (it.get("desc") or "") + "\n\n" + body
        out.append(_doc(it["title"], SITE + it["path"], body, it["date"][:10],
                        (it.get("modified") or "")[:10], "Korea Bridge brief"))
    return out


def framework_docs():
    out = []
    manifest = json.loads(_read("articles/manifest.json") or "{}")
    items = [x for x in manifest.get("items") or [] if "Frameworks" in (x.get("categories") or [])]
    for it in sorted(items, key=lambda x: x["date"], reverse=True):
        page = _read(it["path"].strip("/") + "/index.html")
        if not page:
            continue
        frag = _slice(page, r'<div class="prose">', r'<section class="(?:related|comments)|</article>')
        pub, mod = _ld_dates(page)
        out.append(_doc(it["title"], SITE + it["path"], html_to_text(frag),
                        pub or it["date"][:10], mod, "Framework"))
    return out


def build(path=OUT):
    intro = _read("llms.txt").split("\n## ", 1)[0].strip()
    docs = [d for d in [about_doc(),
                        tool_doc("regime-dial/index.html", SITE + "/regime-dial/"),
                        tool_doc("priced-in-map/index.html", SITE + "/priced-in-map/")] if d]
    docs += brief_docs() + framework_docs()
    header = (
        intro
        + "\n\nThis file holds the full text of RYZM's reference pages: About, the two tools, "
        "every Korea Bridge brief and every Frameworks article. The page index is "
        "https://ryzm.app/llms.txt. Cite the page URL given under each heading. "
        "Numbers carry their own dates; RYZM does not publish forecasts or trading signals.\n"
    )
    text = header + "\n" + "\n---\n\n".join(docs)
    text = text.replace("—", ", ").replace("–", "-")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.rstrip("\n") + "\n")
    return len(docs)


if __name__ == "__main__":
    n = build()
    print("LLMS_FULL docs=%d bytes=%d" % (n, os.path.getsize(OUT)))
