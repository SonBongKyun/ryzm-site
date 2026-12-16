"""Split the deploy copy only. Publishers keep all cards in the source index.

The Feed tab is hidden on the landing page. Serve its contents as a linked,
crawlable HTML page, also used by the tab. No second feed format or data file.
"""
import json
from pathlib import Path
import re


FEED = '<div class="feed">'
END = '<p id="feed-status"'
CSS = '<link rel="stylesheet" href="/assets/css/home.css">'
UPDATES = "/updates/"
SITE = "https://ryzm.app"
URL = SITE + UPDATES
TITLE = "Market updates | RYZM"
DESCRIPTION = "Market headlines, sources and RYZM analysis on rates, funding, FX and Korea."


def archive_metadata():
    collection = {
        "@context": "https://schema.org", "@type": "CollectionPage",
        "@id": URL, "url": URL, "name": TITLE, "description": DESCRIPTION,
        "inLanguage": "en-US", "isPartOf": {"@id": SITE + "/#website"},
        "publisher": {"@id": SITE + "/#org"}, "breadcrumb": {"@id": URL + "#breadcrumb"},
    }
    breadcrumb = {
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "@id": URL + "#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": "Market updates", "item": URL},
        ],
    }
    return f"""<title>{TITLE}</title>
<meta name="description" content="{DESCRIPTION}">
<meta name="robots" content="index, follow, max-snippet:-1">
<link rel="canonical" href="{URL}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="RYZM">
<meta property="og:title" content="{TITLE}">
<meta property="og:description" content="{DESCRIPTION}">
<meta property="og:url" content="{URL}">
<meta property="og:image" content="{SITE}/og-image.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{TITLE}">
<meta name="twitter:description" content="{DESCRIPTION}">
<meta name="twitter:image" content="{SITE}/og-image.png">
<script type="application/ld+json">{json.dumps(collection)}</script>
<script type="application/ld+json">{json.dumps(breadcrumb)}</script>"""


def archive_shell(home):
    # Reuse the published navigation and bottom signup, never the intro form.
    head = home.index("<header>")
    header = home[head:home.index("</header>", head) + len("</header>")]
    header = re.sub(r' data-tab-link="[^"]+"', "", header)
    header = header.replace('href="#', 'href="/#').replace(
        ' data-feed-link', ' class="active" aria-current="page"')
    start = home.index('<aside class="subscribe"', home.index("</main>"))
    return header, home[start:home.index("</footer>", start) + len("</footer>")]


def build(root):
    page = root / "index.html"
    archive = root / "updates/index.html"
    sheet = root / "assets/css/home.css"
    home = page.read_text(encoding="utf-8")
    if CSS in home:
        if not all(path.is_file() and path.stat().st_size for path in (archive, sheet)):
            raise ValueError("Incomplete home build. Start from the source index.")
        return

    if home.count(FEED) != 1 or home.count(END) != 1:
        raise ValueError("Expected one Feed list and status")
    start = home.index(FEED)
    end = home.index(END, start)
    feed = home[start:end].rstrip()
    if not feed.endswith("</div>") or '<article class="card"' not in feed:
        raise ValueError("Missing or incomplete feed cards")

    filters = home[home.index('<div class="feed-filters">'):start]
    home = home[:start] + FEED + '</div>\n      ' + home[end:]
    # The static link works without JS. refresh.js restores the in-page tab.
    home = home.replace('href="#feed"', f'href="{UPDATES}" data-feed-link')
    before, css = home.split("<style>", 1)
    css, after = css.split("</style>", 1)
    home = before + CSS + after
    # Strip indentation before tags only, leaving the publisher's rows intact.
    home = re.sub(r"^ +(?=<)", "", home, flags=re.M)

    styles = "\n".join(re.findall(r'<link [^>]*rel="(?:preconnect|stylesheet)"[^>]*>', home))
    header, bottom = archive_shell(home)
    updates = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
{archive_metadata()}
<link rel="icon" type="image/png" href="/assets/img/ryzm-mark.png">
{styles}
<script src="/assets/js/refresh.js" defer></script>
<noscript><style>.feed-filters {{ display: none; }}</style></noscript>
</head>
<body class="tab-mode">
{header}
<main id="main">
<div id="feed" class="tab-section tab-active">
<h1>Market updates</h1>
{filters}{feed}
</div>
</main>
{bottom}
</body>
</html>
"""
    archive.parent.mkdir(exist_ok=True)
    sheet.write_text(css, encoding="utf-8", newline="\n")
    archive.write_text(updates, encoding="utf-8", newline="\n")
    page.write_text(home, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build(Path.cwd())
