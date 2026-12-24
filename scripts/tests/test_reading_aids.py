"""Summaries, source lists, footnotes, the map table, Korea topics and the source table."""
import json
from pathlib import Path
import re
import unittest

import build_home
import news_home
import reading_aids as aids
import topics
import update_ticker

ROOT = Path(__file__).resolve().parents[2]


def page(items, text="<p>Yields rose (US Treasury).</p>"):
    return '<article><div class="prose">%s<h2>Sources</h2>\n<ul>%s</ul></div></article>' % (text, "".join("<li>%s</li>" % i for i in items))


class Summaries(unittest.TestCase):
    AIDS = json.loads((ROOT / "data/framework_aids.json").read_text(encoding="utf-8"))["items"]

    # A framework without a summary is fine: the hourly news deploy runs these tests too.
    def test_every_summary_belongs_to_a_page(self):
        for slug in self.AIDS:
            self.assertTrue((ROOT / "articles" / slug / "index.html").is_file(), slug)

    def test_every_number_is_in_the_article(self):
        for slug, aid in self.AIDS.items():
            text = aids.words((ROOT / "articles" / slug / "index.html").read_text(encoding="utf-8"))
            for number in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", " ".join(aid["points"])):
                self.assertIn(number, text, slug)

    def test_shape_and_plain_punctuation(self):
        for slug, aid in self.AIDS.items():
            self.assertEqual((len(aid["points"]), len(aid["path"])), (3, 4), slug)
            self.assertNotRegex(json.dumps(aid, ensure_ascii=False), "[\u2013\u2014]")


class Sources(unittest.TestCase):
    def test_the_name_becomes_the_link(self):
        for item, want in (
                ('FRED, HY OAS: https://fred.org/a?b=1&amp;c=2', '<a href="https://fred.org/a?b=1&amp;c=2" target="_blank" rel="noopener">FRED, HY OAS</a>'),
                ('AP, close: <a href="https://ap.com/x">https://ap.com/x</a>.', '<a href="https://ap.com/x" target="_blank" rel="noopener">AP, close</a>.'),
                ('Fed, statement (https://fed.gov/a; https://fed.gov/b)', 'Fed, statement: <a href="https://fed.gov/a" target="_blank" rel="noopener">fed.gov</a>; '
                 '<a href="https://fed.gov/b" target="_blank" rel="noopener">fed.gov, page 2</a>'),
                ('Close 3:32 p.m.: https://yna.co.kr/1 | Open 9 a.m.: https://yna.co.kr/2', '<a href="https://yna.co.kr/1" target="_blank" rel="noopener">Close 3:32 p.m.</a>; '
                 '<a href="https://yna.co.kr/2" target="_blank" rel="noopener">Open 9 a.m.</a>'),
                ('Naver, closes: https://n.com/q=&lt;KRX code&gt;', 'Naver, closes (n.com, one page for each KRX code)'),
                ('RYZM, Korea Close. <a href="/articles/k/">https://ryzm.app/articles/k/</a>', '<a href="/articles/k/">RYZM, Korea Close</a>'),
                ('Fed, <a href="https://fed.gov/a">FOMC calendars</a>', 'Fed, <a href="https://fed.gov/a">FOMC calendars</a>')):
            self.assertEqual(aids.entry(item), want)

    def test_every_published_list_keeps_its_links_and_shows_no_address(self):
        done = 0
        for path in [*ROOT.glob("articles/*/index.html"), *ROOT.glob("briefs/*/index.html"), *ROOT.glob("notes/*/index.html")]:
            old = path.read_text(encoding="utf-8")
            new = aids.sources(old)
            if not new:
                continue
            done += 1
            listed = new[new.index('<ol class="src-list">'):].split("</ol>")[0]
            self.assertNotIn("://", aids.words(listed), path)
            before = LIST_LINKS(old)
            self.assertEqual([u for u in before if u not in listed], [], path)
            self.assertIn("<h2>Sources</h2>", new) if "<h2>Sources</h2>" in old else None
            for n in re.findall(r'href="#source-(\d+)"', new):
                self.assertIn('id="source-%s"' % n, new)
        self.assertGreater(done, 50)

    def test_a_claim_gets_a_number_only_when_one_entry_fits(self):
        one = aids.sources(page(["US Treasury, yields: https://t.gov/a", "FRED: https://f.org/a"]))
        self.assertIn('(US Treasury)<sup class="cite"><a href="#source-1"', one)
        two = aids.sources(page(["US Treasury, yields: https://t.gov/a", "US Treasury, TGA: https://t.gov/b"]))
        self.assertNotIn("<sup", two)
        self.assertNotIn("<sup", aids.sources(page(["BIS, survey: https://b.org/a"], "<p>The Bank for International Settlements (BIS) said so.</p>")))

    def test_an_odd_list_is_left_alone(self):
        self.assertIsNone(aids.sources("<p>No list</p>"))
        self.assertIsNone(aids.sources(page(["a<ul><li>b</li></ul>"])))


def LIST_LINKS(old):
    start = list(aids.HEAD.finditer(old))[0].end()
    return [m[1] or m[3].rstrip(".,)") for m in aids.LINK.finditer(aids.LIST.match(old, start)[1]) if not m[4]]


class MapTable(unittest.TestCase):
    def test_rows_follow_tension_and_skip_stale(self):
        row = lambda **k: {"label": "A", "priced_in": 85.5, "flow": -1.8, "tension": 10, "published_at": "2026-12-19", "source": "S", **k}  # noqa: E731
        html = aids.map_table({"bubble_map": {"bubbles": [row(), row(label="B <x>", tension=60, flow=33), row(label="Old", stale=True)]}})
        self.assertLess(html.index("B &lt;x&gt;"), html.index(">A<"))
        self.assertNotIn("Old", html)
        self.assertIn("+33, inflow", html)
        self.assertIn("Dec 19, 1-year range", re.sub("<[^>]+>", "", html))
        self.assertEqual(aids.map_table({}), "")


class KoreaTopic(unittest.TestCase):
    def test_subject_decides(self):
        for head in ("Lee urges Xi to help secure peace", "SK chair says AI agents could drive demand", "Kospi drops 3.3%", "Foreign investors sell 19.92 trillion won of shares"):
            self.assertEqual(topics.check("Korea", head), "Korea", head)
        for head, tag in (("Texas grants Tesla $40 million to build a semiconductor facility", "Policy"), ("US adds Megaspeed International Indonesia to its export control list", "Policy"),
                          ("OpenAI unveils GPT-6.3 Astra", "Tech"), ("Anthropic reportedly seeks $17 billion in financing", "Credit"),
                          ("Team that won a chip award, Yonhap reports", "Tech")):
            self.assertEqual(topics.check("Korea", head), tag, head)
        self.assertEqual(topics.check("Rates", "Tesla"), "Rates")
        self.assertEqual(topics.check("Korea", "Solidigm drops a plant", "The SK hynix unit said so."), "Korea")

    def test_a_view_alone_is_not_enough(self):
        row = ('<ul class="breaking-list"><li data-src="x"><span class="b-time">Dec 19, 05:23 KST</span><span class="tag green">Korea</span><details class="b-more"><summary>Texas grants Tesla $40 million</summary>'
               '<p class="b-sum">Texas said so.</p><p class="b-view">Samsung has a plant in Texas.</p></details></li></ul>')
        card = '<article class="card" data-cat="Korea"><span class="tag green">Korea</span><h3>OpenAI cuts prices</h3><p class="summary">x</p><p class="ryzm-view">Korean startups</p></article>'
        new = topics.retag(row + card)
        self.assertIn('<span class="tag ink">Policy</span>', new)
        self.assertIn('data-cat="Tech"><span class="tag plum">Tech</span>', new)

    def test_every_korea_item_on_the_deploy_copy_names_korea(self):
        home = topics.retag((ROOT / "index.html").read_text(encoding="utf-8"))
        for card in topics.CARD.findall(home):
            self.assertTrue(topics.is_korea(topics.part(r"<h3>(.*?)</h3>", card), topics.part(r'<p class="summary">(.*?)</p>', card)))


class NumbersWithSources(unittest.TestCase):
    HOME = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_table_matches_the_ticker(self):
        table = build_home.sources_table(self.HOME, ROOT)
        items = update_ticker.ITEM_RE.findall(news_home.between(self.HOME, "<!-- ticker -->", "<!-- /ticker -->"))
        self.assertEqual(table.split('<h3')[0].count('<th scope="row">'), len(items))
        for label, value, day, _ in items:
            self.assertIn('<th scope="row">%s</th><td data-label="Latest">%s</td><td data-label="As of">%s (%s)</td>' % (label, value, day, build_home.ZONE[label]), table)

    def test_a_missing_snapshot_leaves_the_table_out(self):
        self.assertEqual(build_home.sources_table(self.HOME, ROOT / "nowhere"), "")

    def test_every_ticker_number_has_a_basis(self):
        ticker = news_home.quote_basis(news_home.between(self.HOME, "<!-- ticker -->", "<!-- /ticker -->"))
        self.assertEqual(ticker.count("tk-basis"), len(update_ticker.ITEM_RE.findall(ticker)))
        self.assertNotIn("<a ", ticker)  # a link inside the scrolling row covered the numbers behind it
        self.assertIn('href="/tools/#sources"', news_home.PRICE_LINKS)

    def test_time_of_the_last_check_moves_to_the_note(self):
        row = '<span class="ticker-item"><strong>DXY</strong> 1 <em>Dec 2</em></span>\n      <span class="ticker-item ticker-stamp">Prices updated Dec 2 16:51 KST</span>'
        self.assertNotIn("Prices updated", news_home.quote_basis(row))
        self.assertIn("<p>Prices updated Dec 2 16:51 KST</p>", news_home.price_links(row))
        self.assertNotRegex(news_home.price_links(""), "@|<p></p>|USD/KRW")

    def test_the_note_names_the_kind_of_won_price_on_the_row(self):
        for basis, words in (("delayed", "delayed quote"), ("weekend", "before the weekend"), ("Seoul close", "This is the 15:30 Seoul price")):
            row = '<span class="ticker-item"><strong>USD/KRW</strong> 1,337.1 <em>Dec 23</em> <small class="tk-basis">%s</small></span>' % basis
            self.assertIn(words, news_home.price_links(row))
        stamp = 1766534400  # a Wednesday
        self.assertLessEqual({update_ticker.yahoo_basis("USD/KRW", stamp + h * 3600, 0) for h in range(24 * 7)}, set(news_home.WON))

    def test_no_prices_leave_no_empty_row(self):
        for left in ("", '<span class="ticker-label">Market</span><span class="ticker-item ticker-stamp">Prices updated Dec 2 16:51 KST</span>'):
            page = re.sub(r"<!-- ticker -->.*?<!-- /ticker -->", "<!-- ticker -->%s<!-- /ticker -->" % left, self.HOME, flags=re.S)
            html = news_home.render(page, {}, [], 1)
            self.assertNotIn("n-ticker", html)
            self.assertIn('id="n-q"', html)

    def test_a_card_shows_whole_sentences(self):
        cut = news_home.whole_sentences
        self.assertEqual(cut("Nvidia rose 4.36 percent. The U.S. Treasury sold bonds vs. Japan. " + "Oil fell by a lot today " * 8 + "."), "Nvidia rose 4.36 percent. The U.S. Treasury sold bonds vs. Japan.")
        self.assertEqual(cut("The S&amp;P 500 rose. It ended Dec. 23 higher."), "The S&amp;P 500 rose. It ended Dec. 23 higher.")
        long = "One long sentence " * 20 + "ends here."
        self.assertEqual(cut(long + " Then more."), long)
        self.assertEqual(cut(""), "")

    def test_framework_cards_lead_to_pages_that_exist(self):
        notes = news_home.framework_notes(self.HOME)
        self.assertIn("mv-go", notes)
        for href in re.findall(r'href="(/[^"]+)"', notes):
            self.assertTrue((ROOT / href.strip("/") / "index.html").is_file(), href)


if __name__ == "__main__":
    unittest.main()
