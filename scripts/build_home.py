"""Split the deploy copy only. Publishers keep all cards in the source index.

The Feed tab is hidden on the landing page. Serve its contents as a linked,
crawlable HTML page, also used by the tab. No second feed format or data file.
"""
from pathlib import Path
import re


FEED = '<div class="feed">'
END = '<p id="feed-status"'
CSS = '<link rel="stylesheet" href="/assets/css/home.css">'
UPDATES = "/updates/"


def build(root):
    page = root / "index.html"
    archive = root / "updates/index.html"
    sheet = root / "assets/css/home.css"
    home = page.read_text(encoding="utf-8")
    if CSS in home:
        if not (archive.is_file() and sheet.is_file()):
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
    updates = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Market updates | RYZM</title>
<meta name="description" content="Market headlines, sources and RYZM analysis on rates, funding, FX and Korea.">
<link rel="canonical" href="https://ryzm.app{UPDATES}">
{styles}
<script src="/assets/js/refresh.js" defer></script>
<noscript><style>.feed-filters {{ display: none; }}</style></noscript>
</head>
<body class="tab-mode">
<main id="main">
<div id="feed" class="tab-section tab-active">
<a href="/">RYZM home</a>
<h1>Market updates</h1>
{filters}{feed}
</div>
</main>
</body>
</html>
"""
    archive.parent.mkdir(exist_ok=True)
    sheet.write_text(css, encoding="utf-8")
    archive.write_text(updates, encoding="utf-8")
    page.write_text(home, encoding="utf-8")


if __name__ == "__main__":
    build(Path.cwd())
