"""Contents and claim numbers on briefs, the number table on Closes. Fixed text only: publishing never changes these."""
from pathlib import Path
import tempfile
import unittest

import page_guides as g

BRIEF = ('<article><div class="brief-body"><h2>Summary</h2><p>Won is firm. Won\'s rate is 5%.</p><h2>Data &amp; flows</h2><p>A</p><h2>Data &amp; flows</h2><h2>Sources</h2>'
         '<ol class="src-list"><li id="source-1">A</li><li id="source-2">B</li></ol></div></article>')
CLOSE = """<h2>THE CLOSE</h2>
<p>Treasury 10-year 4.98 percent, down 1 basis point. Treasury 2-year 4.81 percent, unchanged. Source: US Treasury.</p>
<p>USD/KRW 1,338.1 at 3:30 p.m. Seoul time on December 18, down 6.7 won. Brent (February) settled at $90.02 a barrel, up $0.36, or 0.40 percent.</p>
<p>S&amp;P 500 7,301.33, up 104.73 points, or 1.46 percent. Dollar index about 105.67, up 0.97 percent. These are late-session marks.</p>
<p>No number here.</p>
<h2>NEXT</h2>"""


class Briefs(unittest.TestCase):
    def test_contents_link_to_every_section(self):
        made = g.contents(BRIEF)
        for name in ("summary", "data-flows", "data-flows-2", "sources"):
            self.assertIn('<a href="#%s">' % name, made)
            self.assertEqual(made.count('<h2 id="%s">' % name), 1)
        self.assertIsNone(g.contents(made))
        self.assertIsNone(g.contents("<p>No brief</p>"))

    def test_only_a_long_article_gets_the_list_and_only_from_its_own_text(self):
        text = "".join("<h2>Part %d</h2><p>%s</p>" % (i, "word " * 200) for i in range(4))
        page = '<article><h1>T</h1><div class="prose">%s</div>\n<section class="close-next"><h2>Read next</h2></section></article><h2>Get RYZM by email</h2>'
        made = g.contents(page % text, g.PROSE, g.LONG)
        self.assertEqual(made.count("<li>"), 4)
        self.assertIn("<h2>Read next</h2>", made)
        self.assertLess(made.index('class="toc"'), made.index(g.PROSE))
        self.assertNotIn("is-numbered", made)
        kept = g.contents(page % text.replace("<h2>Part 1", '<h2 class="x" id="mine">Part 1').replace("<h2>Part 2", '<h2 class="y">Part 2'), g.PROSE, g.LONG)
        self.assertIn('<a href="#mine">Part 1', kept)
        self.assertIn('<h2 id="part-2" class="y">', kept)
        odd = g.contents(page % text.replace("<h2>Part 1", '<h2 data-id="mine">Part 1').replace("<h2>Part 2", "<h2 id='own'>Part 2"), g.PROSE, g.LONG)
        self.assertIn('<h2 id="part-1" data-id="mine">', odd)
        self.assertIn('<a href="#own">Part 2', odd)
        self.assertIn("is-numbered", g.contents(page % text.replace("Part ", "1. Part "), g.PROSE, g.LONG))
        self.assertIsNone(g.contents(page % text.replace("word ", ""), g.PROSE, g.LONG))
        self.assertIsNone(g.contents(page % (g.PROSE + text), g.PROSE, g.LONG))

    def test_a_claim_is_numbered_only_when_it_is_certain(self):
        made, missed = g.mark_claims(BRIEF, [["Won's rate is 5%", 2, 1], ["Won", 1], ["not there", 1], ["Won is firm", 9]])
        self.assertIn('Won\'s rate is 5%<sup class="cite"><a href="#source-2" aria-label="Source 2">2</a></sup><sup', made)
        self.assertEqual([m[0] for m in missed], ["Won", "not there", "Won is firm"])
        self.assertEqual(made.count('class="cite"'), 2)


class Closes(unittest.TestCase):
    def test_the_close_becomes_a_table_and_keeps_its_sentences(self):
        self.assertEqual(g.close_rows(CLOSE.split("</h2>")[1]), [
            ("Treasury 10-year", "4.98%", "-1 bp", "", "late quote"), ("Treasury 2-year", "4.81%", "unchanged", "", "late quote"),
            ("USD/KRW", "1,338.1", "-6.7 won", "", "Seoul 15:30"), ("Brent (February)", "$90.02", "+$0.36", "+0.40%", "late quote"),
            ("S&P 500", "7,301.33", "+104.73", "+1.46%", "late quote"), ("Dollar index", "About 105.67", "", "+0.97%", "late quote")])
        made = g.close_table(CLOSE)
        self.assertEqual(made.count('<th scope="row">'), 6)
        for p in CLOSE.split("\n")[1:5]:
            self.assertEqual(made.count(p), 1)
        self.assertLess(made.index("</details>"), made.index("No number here"))
        self.assertIn("Dollar index <small>late quote</small>", made)
        self.assertIsNone(g.close_table(made))

    def test_a_note_covers_only_its_own_paragraph(self):
        made = g.close_table(CLOSE)
        self.assertIn('<th scope="row">USD/KRW <small>Seoul 15:30</small> <a class="fx-why" href="/tools/#usd-krw">', made)
        self.assertIn('<th scope="row">Treasury 10-year</th>', made)

    def test_other_formats_stay_as_they_are(self):
        self.assertIsNone(g.close_table("<h2>THE CLOSE</h2><ul><li>KOSPI 1, up 1 point</li></ul><h2>N</h2>"))
        self.assertIsNone(g.close_table("<h2>THE CLOSE</h2><p>KOSPI 5,150.48, up 1.2 points.</p><h2>N</h2>"))


    def test_a_warning_goes_to_the_level_it_is_about(self):
        two = "Treasury 10-year 4.90 percent, up 1 basis point. Treasury 2-year 4.80 percent, up 2 basis points. "
        notes = lambda text: [r[4] for r in g.close_rows("<p>%s</p>" % text)]  # noqa: E731
        self.assertEqual(notes(two + "Both are Tradeweb 3 p.m. ET values reported by Dow Jones."), ["3 p.m. ET quote"] * 2)
        self.assertEqual(notes(two + "Both are late-session quotes. No official row, so neither is independently verified at the close."), ["not verified"] * 2)
        self.assertEqual(notes(two + "Another quote was lower, so the size of the 10-year move is not independently verified."), ["move not verified", ""])
        self.assertEqual(notes(two + "VIX 20.10, up 3.00 percent, and the level is not independently verified."), ["", "", "not verified"])
        self.assertEqual(notes(two + "VIX 20.10, up 3.00 percent, per Cboe. Not independently verified."), ["", "", "not verified"])


class OddFiles(unittest.TestCase):
    def test_broken_input_never_stops_a_deploy(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for path, data in (("data/brief_cites.json", b'{"items": {"a": [1, ["x"], ["Won is firm", 1]]}}'), ("briefs/a/index.html", BRIEF.encode()),
                               ("briefs/b/index.html", b"\xff\xfe"), ("articles/us-close-x/index.html", CLOSE.encode())):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(data)
            self.assertEqual(g.apply(root), [1, 1, 1])
            self.assertEqual(g.apply(root), [0, 0, 0])
            (root / "data/brief_cites.json").write_text("{", encoding="utf-8")
            self.assertEqual(g.load_claims(root), {})


if __name__ == "__main__":
    unittest.main()
