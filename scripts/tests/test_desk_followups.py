"""Run from the repository root via python3 scripts/tests/test_desk_followups.py."""
from pathlib import Path
import sys
import io
import contextlib
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desk_followups as desk


class TestFollowups(unittest.TestCase):
    def page(self, url):
        return (desk.ROOT / url.strip("/") / "index.html").read_text(encoding="utf-8")

    def test_independent_passes_and_identity(self):
        for url in desk.URLS:
            raw = self.page(url)
            page = desk.transform(url, raw)
            self.assertEqual(page.count(desk.CSS), 1)
            self.assertEqual(desk.transform(url, page), page)
            self.assertEqual(raw.count("<form"), page.count("<form"))
            self.assertEqual(page.count(desk.JS), int(url in (desk.HEDGE, desk.EMAIL)))
            if url in (desk.EXPIRY, desk.STOCK, desk.REGIME):
                self.assertEqual(page.count('id="' + desk.ANCHOR + '"'), 1)
                for href in {desk.EXPIRY, desk.STOCK, desk.REGIME} - {url}:
                    self.assertIn(href + "#" + desk.ANCHOR, page)
            if url.startswith("/briefs/"):
                self.assertEqual(raw.split('class="brief-body">')[1], page.split('class="brief-body">')[1])
            if url == desk.EMAIL:
                self.assertEqual(page.count(desk.STORY), 1)
                self.assertIn('action="https://ryzm6121.substack.com/subscribe"', page)
            if url == desk.HEDGE:
                self.assertIn("−8.4 bp", page)
        self.assertEqual(desk.transform("/unrelated/", "test"), "test")

    def test_no_stale_numbers_in_a_revised_brief(self):
        with self.assertRaises(ValueError):
            desk.transform(desk.HEDGE, self.page(desk.HEDGE).replace("3.642", "3.64").replace(desk.CSS, ""))

    def test_missing_ledger_does_not_leave_dangling_links(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for url in desk.URLS:
                path = root / url.strip("/") / "index.html"
                path.parent.mkdir(parents=True)
                text = self.page(url) if url != desk.REGIME else "missing"
                path.write_text(text, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(len(desk.apply(root, write=True)), 1)
            for url in (desk.EXPIRY, desk.STOCK):
                self.assertEqual((root / url.strip("/") / "index.html").read_text(encoding="utf-8"), self.page(url))


if __name__ == "__main__":
    unittest.main()
