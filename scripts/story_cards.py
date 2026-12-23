"""Story cards in the deploy copy: one market close told in three or four pictures.

data/story_cards/<slug>.json   {"slug", "label", "date", "href", "cards": [{"alt": ...}, ...]}
assets/img/story/<slug>/<n>.webp.b64   864x1080 pictures, decoded by decode_assets.sh

This step adds a swipe row to the page behind "href" (above its first section heading) and shows the
newest set on the home page while it is recent. The source pages and the publishers are not touched.
A set with a missing page, picture or description is skipped, so it can never stop a deploy.
Run from the site root after build_home.py: python3 scripts/story_cards.py
"""
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME_DAYS = 4                       # a Friday close stays up through Tuesday, checked at each deploy
HOME_ANCHOR = '<aside class="n-side" aria-label="RYZM">'
SHEET = '<link rel="stylesheet" href="/assets/css/story.css">'
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"


def load(root):
    """Usable sets, newest first."""
    sets = []
    for path in sorted((root / "data/story_cards").glob("*.json")):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            slug, cards = item["slug"], item["cards"]
            item["day"] = date.fromisoformat(item["date"])
            pictures = [root / "assets/img/story" / slug / ("%d.webp" % (i + 1)) for i in range(len(cards))]
            ok = (slug == path.stem and re.fullmatch(SLUG, slug) and 3 <= len(cards) <= 4 and item["label"].strip()
                  and re.fullmatch(r"/(?:%s/)+" % SLUG, item["href"]) and all(card["alt"].strip() for card in cards)
                  and (root / item["href"].strip("/") / "index.html").is_file()
                  and all(p.is_file() and p.stat().st_size for p in pictures))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            ok = False
        if ok:
            sets.append(item)
        else:
            print("warning: story cards skipped: %s" % path.name, file=sys.stderr)
    return sorted(sets, key=lambda item: (item["day"], item["slug"]), reverse=True)


def row(item, link):
    """The pictures. On the home page each one opens the article; in the article it opens the full picture."""
    cells = []
    for i, card in enumerate(item["cards"], 1):
        src = "/assets/img/story/%s/%d.webp" % (item["slug"], i)
        cells.append('<li><a href="%s"><img src="%s" width="864" height="1080" loading="lazy" decoding="async" alt="%s"></a></li>'
                     % (link or src, src, html.escape(card["alt"], quote=True)))
    return ('<div class="story-row" role="region" tabindex="0" aria-label="%s"><ul>\n%s\n</ul></div>'
            % (html.escape(item["label"], quote=True), "\n".join(cells)))


def write(path, page, i, block):
    page = page[:i] + block + page[i:]
    new = path.with_name(path.name + ".new")        # swapped in whole, so a full disk cannot cut a page short
    new.write_text(page.replace("</head>", SHEET + "\n</head>", 1), encoding="utf-8", newline="\n")
    os.replace(new, path)


def on_page(root, item):
    path = root / item["href"].strip("/") / "index.html"
    page = path.read_text(encoding="utf-8")
    start = page.find('<div class="prose">')
    i = page.find("<h2", start)
    if start < 0 or i < 0 or SHEET in page:
        return False
    write(path, page, i, '<section class="story story-page">\n<div class="story-head"><strong>This story in %d cards</strong>'
          '<span>Scroll for more</span></div>\n%s\n</section>\n\n' % (len(item["cards"]), row(item, "")))
    return True


def on_home(root, sets, today):
    item = next((s for s in sets if 0 <= (today - s["day"]).days <= HOME_DAYS), None)
    path = root / "index.html"
    if not item or not path.is_file():
        return None
    page = path.read_text(encoding="utf-8")
    if page.count(HOME_ANCHOR) != 1 or SHEET in page:
        return None
    href = html.escape(item["href"], quote=True)
    write(path, page, page.index(HOME_ANCHOR), '<section class="story story-home" aria-labelledby="story-title">\n'
          '<div class="story-head"><h2 id="story-title">%s in %d cards</h2><a href="%s">Full story</a></div>\n%s\n</section>\n'
          % (html.escape(item["label"]), len(item["cards"]), href, row(item, href)))
    return item["slug"]


def apply(root, today=None):
    sets = load(root)
    pages = sum(on_page(root, item) for item in sets)
    return pages, on_home(root, sets, today or datetime.now(KST).date())


if __name__ == "__main__":
    print("story cards: %d pages, home: %s" % apply(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()))
