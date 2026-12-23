import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import update_ticker as ut  # noqa: E402


OLD = ("<!-- ticker -->" + ut.render(
    [("US2Y", "4.84%", "Dec 1"), ("USD/KRW", "1,326.2", "Dec 2", "delayed"),
     ("KOSPI", "5,348.86 +1.2%", "Dec 2", "close"), ("DXY", "99.10", "Dec 2", "delayed")], "\n")
    + "\n<!-- /ticker -->")


class CarryOver(unittest.TestCase):
    def setUp(self):   # the labels have no year, so the run date is fixed
        now = datetime(2026, 12, 9, 22, 40, tzinfo=ut.KST)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz)
        for p in (patch.object(ut, "datetime", Clock), patch.object(ut.common, "now_kst", return_value=now)):
            p.start()
            self.addCleanup(p.stop)

    def test_failed_source_keeps_previous_item_in_place(self):
        fresh = [("US2Y", "4.90%", "Dec 9"), ("KOSPI", "5,400.00 +0.5%", "Dec 9", "close"),
                 ("DXY", "98.80", "Dec 9", "delayed")]
        merged, kept = ut.carry_over(fresh, OLD)
        self.assertEqual([i[0] for i in merged], ["US2Y", "USD/KRW", "KOSPI", "DXY"])
        self.assertEqual(merged[1], ("USD/KRW", "1,326.2", "Dec 2", "delayed"))
        self.assertEqual(kept, ["USD/KRW"])

    def test_all_fresh_replaces_everything(self):
        fresh = [("US2Y", "4.90%", "Dec 9"), ("USD/KRW", "1,400.0", "Dec 9", "delayed"),
                 ("KOSPI", "5,400.00 +0.5%", "Dec 9", "close"), ("DXY", "98.80", "Dec 9", "delayed")]
        merged, kept = ut.carry_over(fresh, OLD)
        self.assertEqual(merged, fresh)
        self.assertEqual(kept, [])

    def test_new_label_is_appended(self):
        fresh = [("US2Y", "4.90%", "Dec 9"), ("SOFR", "4.00%", "Dec 8")]
        merged, _ = ut.carry_over(fresh, OLD)
        self.assertEqual(merged[-1], ("SOFR", "4.00%", "Dec 8"))

    def test_merged_block_parses_back(self):
        fresh = [("US2Y", "4.90%", "Dec 9")]
        merged, _ = ut.carry_over(fresh, OLD)
        text = "<!-- ticker -->" + ut.render(merged, "\n") + "\n<!-- /ticker -->"
        again, kept = ut.carry_over([], text)
        self.assertEqual(again, merged)
        self.assertEqual(len(kept), 4)


if __name__ == "__main__":
    unittest.main()
