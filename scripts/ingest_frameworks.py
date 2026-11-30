#!/usr/bin/env python3
"""Turn content/frameworks/<slug>.md into local article records under sources/closes/.

WordPress collection is paused, so new Frameworks are written as Markdown in the repo.
Each file becomes /articles/<slug>/ in the Frameworks category through the same local
record path that Korea and US Closes use. Then render with:

  python3 scripts/ingest_frameworks.py
  python3 scripts/build_articles.py --retemplate

Front matter: title, description, slug, date (YYYY-MM-DD), optional updated, optional topics.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_articles as ba  # noqa: E402

SRC = os.path.join(ba.ROOT, "content", "frameworks")


def _front(text, path):
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise SystemExit("%s: missing front matter" % path)
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"')
    for k in ("title", "description", "slug", "date"):
        if not meta.get(k):
            raise SystemExit("%s: front matter needs %s" % (path, k))
    return meta, text[m.end():]


def ingest(path):
    text = open(path, encoding="utf-8").read()
    if "—" in text or "–" in text:
        raise SystemExit("%s: em or en dash" % path)
    meta, body = _front(text, path)
    slug = meta["slug"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or slug in ba.CATEGORY_SLUGS:
        raise SystemExit("%s: bad slug %r" % (path, slug))
    date_iso = meta["date"][:10] + "T09:00:00+09:00"
    modified = (meta.get("updated") or meta["date"])[:10] + "T09:00:00+09:00"
    topics = re.findall(r'"([^"]+)"', meta.get("topics", ""))
    html_body = ba.md_to_html(body)
    html_body = ba.sanitize(html_body, ba.url_map_from_existing())
    ba.assert_clean_html(html_body, slug)
    desc = meta["description"]
    if len(desc) > 200:
        desc = desc[:197].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
    article = {
        "slug": slug,
        "path": "/articles/%s/" % slug,
        "title": meta["title"],
        "date": date_iso,
        "modified": modified,
        "wp_url": "",
        "type": "Framework",
        "desc": desc,
        "tags": topics,
        "wp_cats": ["Framework Note"],
        "html": html_body,
        "source": "local",
    }
    ba.apply_categories(article)
    ba.write_local_record(article, markdown=body)
    return article


def main():
    if not os.path.isdir(SRC):
        print("no content/frameworks folder")
        return 0
    n = 0
    for name in sorted(os.listdir(SRC)):
        if name.endswith(".md") and not name.startswith("README"):
            a = ingest(os.path.join(SRC, name))
            print("FRAMEWORK %s -> %s (%s)" % (name, a["path"], ", ".join(a["categories"])))
            n += 1
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main())
