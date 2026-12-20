"""Four menu items on every page, tabs that keep every old URL reachable, one X link."""
import re
import unittest
from pathlib import Path

import site_chrome

ROOT = Path(__file__).resolve().parents[2]
MENU = ["Feed", "Briefs", "Frameworks", "Tools"]


def nav(page):
    return re.search(r"<nav aria-label=\"Main\">(.*?)</nav>", page, re.S).group(1)


class SiteChrome(unittest.TestCase):
    def test_every_committed_page_has_the_current_menu(self):
        self.assertEqual(site_chrome.sync(str(ROOT), write=False), [], "run python3 scripts/site_chrome.py")
        count = 0
        for path, url in site_chrome.pages(str(ROOT)):
            page = Path(path).read_text(encoding="utf-8")
            count += 1
            with self.subTest(url=url):
                self.assertEqual(re.findall(r"<span>([^<]+)</span></a>", nav(page)), MENU)
                header = page[page.index("<header>"):page.index("</header>")]
                self.assertEqual(header.count('href="https://x.com/ryzm6121" target="_blank" rel="noopener"'), 1)
                self.assertEqual(header.count('class="header-cta"'), 1)
                self.assertNotIn("Goeun_6121", page)
        self.assertGreater(count, 120)

    def test_pages_light_up_the_right_menu_item(self):
        for url, section in {
            "/": None, "/about/": None, "/updates/": "feed", "/briefs/": "briefs", "/closes/": "briefs", "/notes/": "frameworks",
            "/articles/": "frameworks", "/articles/frameworks/": "frameworks", "/articles/rates/": "frameworks",
            "/articles/korea-close-december-18-2026/": "briefs", "/articles/sofr-vs-iorb-dollar-funding/": "frameworks",
            "/regime/": "tools", "https://ryzm.app/regime-dial/": "tools", "/tools/#calendar": "tools",
        }.items():
            with self.subTest(url=url):
                self.assertEqual(site_chrome.section_for(url), section)

    def test_a_tab_never_switches_to_another_menu_item(self):
        for section, rows in site_chrome.TABS.items():
            for label, href in rows:
                if href != "/":  # the home page marks Feed itself
                    with self.subTest(label=label):
                        self.assertEqual(site_chrome.section_for(href), section)

    def test_every_old_menu_page_is_still_one_click_from_its_section(self):
        tabs = {href for rows in site_chrome.TABS.values() for _, href in rows}
        for old in ("/", "/updates/", "/articles/", "/articles/frameworks/", "/briefs/", "/notes/"):
            self.assertIn(old, tabs)
        self.assertIn("/tools/#calendar", tabs)
        for href in tabs:
            path = href.split("#")[0]
            if path not in ("/", "/tools/", "/updates/"):  # /tools/ and /updates/ are written at deploy time by build_home.py
                self.assertTrue((ROOT / path.strip("/") / "index.html").is_file(), href)

    def test_list_pages_show_their_tabs_once(self):
        for path in ("briefs", "closes", "notes", "articles", "articles/frameworks", "articles/rates", "regime",
                     "regime-dial", "priced-in-map"):
            page = (ROOT / path / "index.html").read_text(encoding="utf-8")
            with self.subTest(path=path):
                self.assertEqual(page.count('class="sec-tabs"'), 1)
                self.assertEqual(len(re.findall(r'class="active" aria-current="page"', page)), 1)

    def test_home_hashes_still_open_their_views(self):
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        for view in ("feed", "breaking", "calendar"):
            self.assertRegex(home, r'id="%s" class="tab-section"' % view)
        self.assertIn('data-views="feed breaking"', nav(home))
        self.assertIn('data-views="calendar"', nav(home))

    def test_set_header_is_idempotent_and_touches_only_the_header(self):
        page = (ROOT / "about/index.html").read_text(encoding="utf-8")
        self.assertEqual(site_chrome.set_header(page, "/about/"), page)
        other = site_chrome.set_header(page, "/tools/")
        self.assertEqual(site_chrome.set_header(other, "/about/"), page)


if __name__ == "__main__":
    unittest.main()
