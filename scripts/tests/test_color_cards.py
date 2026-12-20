"""Color cards: escaping, missing data and the drawings."""
import json
from pathlib import Path
import tempfile
import unittest

import color_cards


class ColorCards(unittest.TestCase):
    def test_first_sentence_keeps_decimals_and_abbreviations(self):
        for text, want in (("Up 1.46 percent to 7,301.33. Next.", "Up 1.46 percent to 7,301.33"),
                           ("Cooled a U.S. chip rally. Then.", "Cooled a U.S. chip rally"),
                           ("One sentence only.", "One sentence only"), ("No stop", "No stop")):
            self.assertEqual(color_cards.first_sentence(text), want)

    def test_drawings_need_real_numbers(self):
        for compass in ({}, {"x": None, "y": 2}, {"x": "1", "y": 2}, {"x": float("nan"), "y": 2}):
            self.assertEqual(color_cards.dial(compass), "")
        self.assertIn('cx="20.0" cy="10.0"', color_cards.dial({"x": -500, "y": 500}))
        self.assertEqual(color_cards.tension([]), "")
        self.assertEqual(color_cards.tension([{"tension": 100}] * 9).count("<circle"), 2)

    def test_a_broken_history_or_close_leaves_the_page_without_the_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(color_cards.history(root), "")
            source = [{"href": "/articles/us-close-december-18-2026/", "label": "US Close, Dec 18"}]
            self.assertEqual(color_cards.close_cards(root, source), [])
            (root / "data").mkdir()
            (root / "articles/us-close-december-18-2026").mkdir(parents=True)
            for text in ("", "[]", '{"entries": [1, 2, 3, 4, 5, 6]}'):
                (root / "data/compass_history.json").write_text(text, encoding="utf-8")
                self.assertEqual(color_cards.history(root), "")
            (root / "data/compass_history.json").write_text(json.dumps({"entries": [{"y": 3}] * 8}), encoding="utf-8")
            self.assertIn("<path", color_cards.history(root))
            page = root / "articles/us-close-december-18-2026/index.html"
            page.write_text("<title>No summary</title>", encoding="utf-8")
            self.assertEqual(color_cards.close_cards(root, source), [])
            page.write_text('<meta name="description" content="S&amp;P 500 &lt;up&gt; 1.5 percent on December 18, 2026, after a loss on December 17, 2026. More.">', encoding="utf-8")
            card = color_cards.close_cards(root, source)[0]
            self.assertIn("<strong>S&amp;P 500 &lt;up&gt; 1.5 percent, after a loss on December 17, 2026</strong>", card)
            self.assertIn('<time datetime="12-18">Dec 18</time>', card)


if __name__ == "__main__":
    unittest.main()
