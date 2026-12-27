"""The Feed split by month. Fixed text only: publishing never changes these."""
from datetime import date, datetime
import unittest
from unittest import mock

import updates_pages as u

NOW = datetime(2027, 1, 2, 9)


def card(stamp, head, extra=""):
    return '<article class="card" data-cat="FX" data-src="x"><span class="time">%s</span><h3>%s</h3>%s</article>' % (stamp, head, extra)


def feed(*cards):
    return '<div class="feed">\n' + "\n<!-- a note -->\n".join(cards) + "\n</div>"


class Split(unittest.TestCase):
    def test_the_year_turns_with_the_months(self):
        cards, whole = u.read(feed(card("Jan 2, 08:00 KST", "A"), card("Dec 31, 23:59 KST", "B"), card("Jul 1, 10:00 KST", "C"), card("Feb 3, 10:00 KST", "D"), card("Dec 30, 10:00 KST", "E")), NOW)
        self.assertTrue(whole)
        self.assertEqual([d for d, _ in cards], [date(2027, 1, 2), date(2026, 12, 31), date(2026, 7, 1), date(2026, 2, 3), date(2025, 12, 30)])
        self.assertEqual(list(u.months(cards)), ["2027-01", "2026-12", "2026-07", "2026-02", "2025-12"])

    def test_a_card_out_of_order_goes_to_its_own_day_and_none_is_lost(self):
        made = [card("Jan 1, 08:00 KST", "A"), card("Dec 31, 08:00 KST", "B"), card("Jan 1, 07:00 KST", "C"), card("", "No date"), card("Feb 30, 08:00 KST", "Odd date")]
        cards, _ = u.read(feed(*made), NOW)
        self.assertEqual([u.news_home.one("<h3>(.*?)</h3>", c) for _, c in cards], ["A", "C", "No date", "Odd date", "B"])
        text = u.feed(cards)
        self.assertEqual(text.count('class="feed-day"'), 2)
        self.assertIn('<h2 class="feed-day" id="d-2027-01-01">Friday, January 1, 2027</h2>', text)

    def test_the_date_is_enough_and_a_card_inside_a_note_is_not_published(self):
        cards, whole = u.read(feed(card("Jan 1, 0:01 KST", "A"), "<!-- %s -->" % card("Jan 1, 08:00 KST", "Hidden"), card("Dec 31, 23:59 KST", "B")), NOW)
        self.assertTrue(whole)
        self.assertEqual([d for d, _ in cards], [date(2027, 1, 1), date(2026, 12, 31)])

    def test_a_list_that_cannot_be_read_stays_whole(self):
        for odd in ('<div class="feed"></div>', feed(card("", "No date at all")), feed(card("Jan 1, 08:00 KST", "A"), "<p>Loose text</p>"),
                    feed(card("Jan 1, 08:00 KST", "A"), '<article class="other">B</article>'), feed(card("Jan 1, 08:00 KST", "A"))[:-20]):
            self.assertEqual(u.read(odd, NOW), ([], False))

    def test_addresses_stay_the_same_when_news_is_added_or_a_summary_changes(self):
        old = [card("Jan 1, 08:00 KST", "A"), card("Jan 1, 08:00 KST", "A"), card("Dec 31, 08:00 KST", "B")]
        ids = lambda made: [u.news_home.one(r'id="(u-\w+)"', c) for _, c in u.read(feed(*made), NOW)[0]]  # noqa: E731
        first = ids(old)
        self.assertEqual(len(set(first)), 3)
        self.assertEqual(ids([card("Jan 2, 08:00 KST", "New"), old[0], *old[:2], card("Dec 31, 08:00 KST", "B", "<p>Update</p>")])[2:], first)

    def test_a_card_that_had_an_address_before_keeps_it(self):
        with mock.patch.object(u, "given", lambda: {"x": "u-0123456789"}):
            ids = [u.news_home.one(r'id="(u-\w+)"', c) for _, c in u.read(feed(card("Jan 1, 08:00 KST", "A"), card("Jan 1, 07:00 KST", "B").replace('"x"', '"y"')), NOW)[0]]
        self.assertEqual(ids[0], "u-0123456789")
        self.assertRegex(ids[1], r"^u-[0-9a-f]{10}$")

    def test_the_latest_page_ends_with_a_whole_day(self):
        cards, _ = u.read(feed(*[card("Jan 2, 08:00 KST", "n%d" % i) for i in range(u.LATEST - 1)], *[card("Jan 1, 08:00 KST", "o%d" % i) for i in range(5)], card("Dec 31, 08:00 KST", "x")), NOW)
        shown = u.latest(cards)
        self.assertEqual(len(shown), u.LATEST + 4)
        self.assertIn('href="/updates/2026-12/#d-2026-12-31">Older updates, from December 31', u.onward(u.months(cards), shown))
        self.assertEqual(u.onward(u.months(cards), cards), "")

    def test_menus_and_sitemap_name_every_month_once(self):
        groups = u.months(u.read(feed(card("Jan 2, 08:00 KST", "A"), card("Dec 31, 08:00 KST", "B"), card("Nov 3, 08:00 KST", "C")), NOW)[0])
        menu = u.month_menu(groups, "2026-12")
        self.assertIn('data-month="2026-12" class="active" aria-current="page">December 2026 <span>1</span>', menu)
        self.assertEqual(menu.count("aria-current"), 1)
        self.assertEqual(u.month_menu(groups, None, groups["2027-01"]).count(" data-here"), 1)  # a new month that /updates/ shows in full
        ends = u.onward(groups, groups["2026-12"], "2026-12")
        self.assertIn("/updates/2026-11/", ends)
        self.assertIn("/updates/2027-01/", ends)
        self.assertIn('href="/updates/">Latest days', u.onward(groups, groups["2027-01"], "2027-01"))
        text = "<urlset>\n  <url>\n    <loc>https://ryzm.app/updates/</loc>\n  </url>\n</urlset>"
        made = u.sitemap(text, groups)
        self.assertEqual(made.count("<loc>"), 4)
        self.assertEqual(u.sitemap(made, groups), made)
        self.assertEqual(u.sitemap(made, {"2026-12": groups["2026-12"]}).count("<loc>"), 2)
        self.assertEqual(u.sitemap("<urlset></urlset>", groups), "<urlset></urlset>")


if __name__ == "__main__":
    unittest.main()
