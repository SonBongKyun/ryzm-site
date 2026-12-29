"""The one place for the site menu, the section tabs and the follow links.

Every page shows the same four menu items: Feed, Briefs, Frameworks, Tools.
Each item groups older pages with a row of tabs, so no old URL changes:

    Feed        / (headlines), /updates/ (every update; both built at deploy time)
    Briefs      /briefs/, /closes/, /notes/ (Daily Briefs archive, Nov 1 to Nov 27, 2026)
    Frameworks  /articles/frameworks/, /articles/ and its topic pages
    Tools       /tools/ (built at deploy time), /regime-dial/, /priced-in-map/, calendar, /regime/

The page builders import this module. To push a menu change to the pages that are
already committed (no other byte changes):

    python3 scripts/site_chrome.py          # rewrite every committed header
    python3 scripts/site_chrome.py --check  # fail if one is stale
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://ryzm.app"
X_URL = "https://x.com/ryzm6121"
# The one wording of every subscribe button and link on the site.
SUBSCRIBE = "Subscribe free on Substack"
SUBSCRIBE_RE = re.compile(r'((?:<button type="submit">|<a class="(?:hh|tier)-cta" href="/subscribe/">))'
                          r'(?:Get the free (?:market )?brief|Subscribe free(?: (?:via|on) Substack)?)(?=</)')

# (section, label, href)
MENU = (
    ("feed", "Feed", "/"),
    ("briefs", "Briefs", "/briefs/"),
    ("frameworks", "Frameworks", "/articles/frameworks/"),
    ("tools", "Tools", "/tools/"),
)
# Home sections that light up a menu item (read by the tab script in index.html).
HOME_VIEWS = {"feed": "feed breaking", "frameworks": "frameworks", "tools": "calendar"}

TABS = {
    "feed": (("Latest", "/"), ("All updates", "/updates/")),
    "briefs": (("Korea Bridge", "/briefs/"), ("Market Closes", "/closes/"), ("Daily Briefs archive", "/notes/")),
    "frameworks": (("Frameworks", "/articles/frameworks/"), ("Articles", "/articles/")),
    "tools": (("Overview", "/tools/"), ("Regime Dial", "/regime-dial/"), ("Priced-In Map", "/priced-in-map/"),
              ("Calendar", "/tools/#calendar"), ("Ledger", "/regime/")),
}

# Words dropped from a tab on phones, so the five Tools tabs fit a 390px screen.
SHORT = {"Regime Dial": '<span class="st-wide">Regime </span>Dial',
         "Daily Briefs archive": 'Daily Briefs<span class="st-wide"> archive</span>',
         "Priced-In Map": 'Priced-In<span class="st-wide"> Map</span>'}

ICONS = {
    "feed": '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    "briefs": '<path d="M6 3h9l4 4v14H6zM9 11h7M9 15h7"/>',
    "frameworks": '<path d="M4 5h7v14H4zM13 5h7v14h-7z"/>',
    "tools": '<path d="M4 18a8 8 0 1 1 16 0M12 18l4-6"/>',
}
ICON = ('<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" '
        'stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">%s</svg>')

X_ICON = ('<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">'
          '<path d="M18.9 2H22l-6.8 7.8L23.2 22h-6.3l-4.9-6.4L6.4 22H3.3l7.3-8.3L1 2h6.4l4.4 5.9L18.9 2Zm-1.1 18.1h1.7'
          'L6.6 3.8H4.8l13 16.3Z"/></svg>')

CLOSE_SLUG = re.compile(r"^(?:korea|us)-(?:market-)?close")
TABS_RE = re.compile(r'<div class="sec-tabs"[^>]*>.*?</div>', re.S)
HEADER_RE = re.compile(r"<header>\s*<div class=\"header-top\">.*?</header>", re.S)


def path_of(url):
    """'/briefs/' from a site URL or path, without query, hash or index.html."""
    path = re.sub(r"^https?://[^/]+", "", url or "").split("#")[0].split("?")[0] or "/"
    path = re.sub(r"index\.html$", "", path)
    return path if path.endswith("/") else path + "/"


def section_for(url):
    """Menu item for a page, or None (About, Archive, Search and similar)."""
    parts = [p for p in path_of(url).split("/") if p]
    if not parts:
        return None
    if parts[0] == "updates":
        return "feed"
    if parts[0] in ("briefs", "closes", "notes"):
        return "briefs"
    if parts[0] == "articles":
        return "briefs" if len(parts) > 1 and CLOSE_SLUG.match(parts[1]) else "frameworks"
    if parts[0] in ("tools", "regime-dial", "priced-in-map", "regime"):
        return "tools"
    return None


def header(section=None, home=False):
    rows = []
    for key, label, href in MENU:
        attrs = ""
        if home:
            href = "#feed" if key == "feed" else href
            attrs = ' data-tab-link="feed"' if key == "feed" else ""
            if key in HOME_VIEWS:
                attrs += ' data-views="%s"' % HOME_VIEWS[key]
        elif key == section:
            attrs = ' class="active"'
        rows.append('      <a href="%s"%s>%s<span>%s</span></a>' % (href, attrs, ICON % ICONS[key], label))
    return """<header>
  <div class="header-top">
    <a class="logo" href="/"%s>RY<span>ZM</span></a>
    <p class="header-tag">US rates, dollar funding, FX and Korea</p>
    <nav aria-label="Main">
%s
    </nav>
    <div class="header-foot">
      <a class="header-cta" href="/subscribe/">Subscribe<span class="hc-free"> free</span><span class="hc-on"> on Substack</span></a>
      <a class="header-x" href="%s" target="_blank" rel="noopener" aria-label="RYZM on X (opens in a new tab)">%s</a>
    </div>
  </div>
</header>""" % (' data-tab-link="home"' if home else "", "\n".join(rows), X_URL, X_ICON)


def tabs(section, current=None, home=False):
    """The row of tabs that joins the pages of one menu item. A div, because the old
    inline page styles restyle every nav element."""
    label = dict((k, l) for k, l, _ in MENU)[section]
    links = []
    for name, href in TABS[section]:
        if home and "#" in href:
            href = href[href.index("#"):]
        on = ' class="active" aria-current="page"' if name == current else ""
        links.append('<a href="%s"%s>%s</a>' % (href, on, SHORT.get(name, name)))
    return '<div class="sec-tabs" role="navigation" aria-label="%s sections">%s</div>' % (label, "".join(links))


def tabs_for(url):
    """Tabs for a list or tool page. Empty for reading pages, which have a back link."""
    path = path_of(url)
    section = section_for(path)
    if section in (None, "feed"):
        return ""
    for name, href in TABS[section]:
        if "#" not in href and href == path:
            return tabs(section, name)
    if path.startswith("/tools/") and path != "/tools/":  # a worked example under Tools: the row, no tab lit
        return tabs(section)
    return tabs(section, "Articles") if re.match(r"^/articles/[a-z]+/$", path) else ""


def set_header(page, url):
    """Put the current header, the tabs of a list or tool page and the one subscribe wording on a page; every other byte stays."""
    new = header(section_for(url), home=path_of(url) == "/")
    page = SUBSCRIBE_RE.sub(lambda m: m[1] + SUBSCRIBE, HEADER_RE.sub(lambda _m: new, page, count=1))
    row = tabs_for(url)
    return TABS_RE.sub(lambda _m: row, page, count=1) if row else page


def pages(root=ROOT):
    skip = {".git", "scripts", "node_modules", ".vercel", "assets", "sources", "content", "data"}
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        if "index.html" in files:
            rel = os.path.relpath(folder, root).replace(os.sep, "/")
            yield os.path.join(folder, "index.html"), "/" if rel == "." else "/%s/" % rel


def sync(root=ROOT, write=True):
    """Return the pages whose header was out of date."""
    stale = []
    for path, url in pages(root):
        with open(path, encoding="utf-8", newline="") as f:
            old = f.read()
        new = set_header(old, url)
        if new != old:
            stale.append(url)
            if write:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(new)
    return stale


if __name__ == "__main__":
    check = "--check" in sys.argv
    changed = sync(write=not check)
    if check and changed:
        sys.exit("stale menu on %d page(s): %s" % (len(changed), ", ".join(changed[:5])))
    print("menu %s: %d page(s)" % ("up to date" if check else "updated", len(changed)))
