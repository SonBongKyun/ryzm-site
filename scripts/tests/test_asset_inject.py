"""Head assets must be injected once, even when the page reuses the /about/ header.

PR #79 put thumbs.css and rail.js (and palette.css) on /about/. The tool and
brief renderers copy that header and used to append the same tags again, so a
dashboard render left /regime-dial/, /priced-in-map/ and the briefs loading
thumbs.css / rail.js twice.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from pipeline import common as c  # noqa: E402
from pipeline import tools_pages  # noqa: E402
import build_briefs  # noqa: E402

THUMBS = '<link rel="stylesheet" href="/assets/css/thumbs.css">'
RAIL = '<script defer src="/assets/js/rail.js"></script>'
PALETTE = '<link rel="stylesheet" href="/assets/css/palette.css">'
DASH = '<link rel="stylesheet" href="/assets/css/dashboard.css">'
ASSETS = (THUMBS, RAIL, PALETTE, DASH)

TOOL_PAGES = (
    ROOT / "regime-dial" / "index.html",
    ROOT / "priced-in-map" / "index.html",
)
BRIEF_PAGES = tuple(sorted((ROOT / "briefs").glob("**/index.html")))


def _head(page):
    return page.split("</head>", 1)[0] + "</head>"


class InjectHead(unittest.TestCase):
    def test_skips_a_tag_whose_href_or_src_is_already_in_the_header(self):
        head = "<head>\n%s\n%s\n</head>" % (PALETTE, RAIL)
        snippet = "\n".join([DASH, PALETTE, THUMBS, RAIL, "<style>.x{color:red}</style>\n"])
        out = c.inject_head(head, snippet)
        self.assertEqual(out.count(PALETTE), 1)
        self.assertEqual(out.count(RAIL), 1)
        self.assertEqual(out.count(THUMBS), 1)
        self.assertEqual(out.count(DASH), 1)
        self.assertIn("<style>.x{color:red}</style>", out)
        # Applying the same snippet again does not add a second copy of any asset.
        again = c.inject_head(out, snippet)
        for tag in ASSETS:
            self.assertEqual(again.count(tag), 1, tag)

    def test_keeps_tags_that_have_no_href_or_src(self):
        head = "<head></head>"
        out = c.inject_head(head, '<script>window.flag=1</script>\n<style>p{margin:0}</style>\n')
        self.assertIn("<script>window.flag=1</script>", out)
        self.assertIn("<style>p{margin:0}</style>", out)


class RenderersSkipDuplicates(unittest.TestCase):
    def _assert_once(self, html, label):
        for tag in ASSETS:
            self.assertEqual(html.count(tag), 1, "%s: %s" % (label, tag))

    def test_tool_and_brief_shells_keep_each_asset_once(self):
        head, _tail = tools_pages._prepare_shell(
            "https://ryzm.app/regime-dial/", "Dial", "desc", "https://ryzm.app/og-image.png",
        )
        self._assert_once(head, "tools_pages._prepare_shell")
        self.assertIn(".tool-wrap", head)
        head, _tail = build_briefs._prepare_shell(
            "https://ryzm.app/briefs/example/", "Brief", "desc", "/og-image.png",
        )
        self._assert_once(head, "build_briefs._prepare_shell")
        self.assertIn(".briefs-wrap", head)

    def test_committed_tool_pages_and_briefs_load_each_asset_once(self):
        self.assertEqual(len(TOOL_PAGES), 2)
        self.assertGreaterEqual(len(BRIEF_PAGES), 4)  # index + the three published briefs
        for path in TOOL_PAGES + BRIEF_PAGES:
            self.assertTrue(path.is_file(), path)
            page = path.read_text(encoding="utf-8")
            self._assert_once(page, str(path.relative_to(ROOT)))
            # Assets live in the header, not copied into the body.
            for tag in (THUMBS, RAIL, DASH):
                self.assertEqual(_head(page).count(tag), 1, str(path.relative_to(ROOT)))


if __name__ == "__main__":
    unittest.main()
