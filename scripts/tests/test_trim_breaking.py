from pathlib import Path
import unittest

from trim_breaking import DEFAULT_LIMIT, trim_breaking_list


def _page(items, feed="keep-me"):
    lis = "\n      ".join(
        '<li data-src="https://example.com/%s"><span class="b-time">t%s</span>'
        '<details class="b-more"><summary>Item %s</summary><p>body %s</p></details></li>'
        % (i, i, i, i)
        for i in items
    )
    return (
        "<!DOCTYPE html><html><body>\n"
        '<div id="breaking"><ul class="breaking-list">\n      %s\n    </ul></div>\n'
        '<div class="feed">%s</div>\n'
        "</body></html>\n"
    ) % (lis, feed)


class TrimBreakingTests(unittest.TestCase):
    def test_default_limit_is_20(self):
        self.assertEqual(DEFAULT_LIMIT, 20)

    def test_trims_to_first_n_newest_items(self):
        html = _page(range(1, 26))
        out = trim_breaking_list(html, limit=20)
        self.assertEqual(out.count("<li"), 20)
        self.assertIn("Item 1", out)
        self.assertIn("Item 20", out)
        self.assertNotIn("Item 21", out)
        self.assertNotIn("Item 25", out)
        # first item is still first (prepended/newest)
        first = out[out.find("<li"): out.find("</li>")]
        self.assertIn("Item 1", first)

    def test_leaves_short_list_unchanged(self):
        html = _page(range(1, 11))
        self.assertIs(trim_breaking_list(html, limit=20), html)
        self.assertEqual(trim_breaking_list(html, limit=20), html)

    def test_does_not_touch_feed_or_item_markup(self):
        html = _page(range(1, 23), feed='<article class="card">secret</article>')
        out = trim_breaking_list(html, limit=20)
        self.assertIn('<div class="feed"><article class="card">secret</article></div>', out)
        # kept item inner HTML, including nested details, is byte-identical
        self.assertIn(
            '<li data-src="https://example.com/3"><span class="b-time">t3</span>'
            '<details class="b-more"><summary>Item 3</summary><p>body 3</p></details></li>',
            out,
        )

    def test_missing_list_is_a_no_op(self):
        html = "<html><body><div class='feed'>x</div></body></html>"
        self.assertEqual(trim_breaking_list(html), html)

    def test_limit_zero_clears_items_only(self):
        html = _page([1, 2])
        out = trim_breaking_list(html, limit=0)
        self.assertNotIn("<li", out)
        self.assertIn('<ul class="breaking-list">', out)
        self.assertIn("</ul>", out)


class BuildTrimTests(unittest.TestCase):
    def test_vercel_build_trims_breaking_to_20(self):
        root = Path(__file__).resolve().parents[2]
        script = (root / "scripts/decode_assets.sh").read_text(encoding="utf-8")
        self.assertIn("python3 scripts/trim_breaking.py index.html --limit 20", script)


if __name__ == "__main__":
    unittest.main()
