"""The worked example of a Korean stock weight that moves without a trade."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_home  # noqa: E402
import site_chrome  # noqa: E402
import weight_page  # noqa: E402

PAGE = ROOT / "tools/korean-stock-weight/index.html"


class WeightPage(unittest.TestCase):
    def test_arithmetic(self):
        for args, total, weight in (((0,), 100, 20), ((-5,), 97.5, 20.51), ((5,), 102.5, 19.51), ((-10,), 95, 21.05),
                                    ((-5, 5.5), 100.11, 19.98), ((-5, 0, 100), 100, 20), ((-10, 0, 50), 97.5, 20.51)):
            got = weight_page.weight(*args)
            self.assertAlmostEqual(got[0], total, places=2, msg=args)
            self.assertAlmostEqual(got[1], weight, places=2, msg=args)

    def test_committed_page_is_current(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn(weight_page.body(), page)
        self.assertIn('<link rel="canonical" href="%s">' % weight_page.URL, page)
        self.assertEqual(page.count("<main>"), 1)
        self.assertNotIn("ryzm.app/about/\"", page.split("</head>")[0])
        self.assertNotRegex(weight_page.body() + weight_page.TITLE + weight_page.DESC, "[–—]")

    def test_the_row_of_tabs_lights_no_tab(self):
        row = site_chrome.tabs_for(weight_page.URL)
        self.assertIn("/priced-in-map/", row)
        self.assertNotIn("aria-current", row)
        self.assertIn('aria-current="page"', site_chrome.tabs_for("/tools/"))

    def test_script_uses_the_same_numbers(self):
        script = (ROOT / "assets/js/weight.js").read_text(encoding="utf-8")
        self.assertIn("KOREA = %d, OTHER = %d, US = %d" % (weight_page.KOREA, weight_page.OTHER, weight_page.US), script)
        for name in re.findall(r'\$\("(wx-[a-z-]+)"\)', script):
            self.assertIn('id="%s"' % name, weight_page.body())
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        line = re.search(r"  function usValue\(c\).*", script)[0]
        both = re.search(r"  function cents\(v\).*", script)[0] + line
        run = ("var US=50;%s;var o=[];for(var f=-30;f<=30;f++)for(var u=-20;u<=20;u++)for(var h=0;h<=100;h+=5){"
               "var v=usValue({fx:f/2,us:u/2,hedge:h});o.push(v.toFixed(2)+' '+cents(20/(50+v)*100).toFixed(2))}console.log(o.join())" % both)
        made = subprocess.run([node, "-e", run], capture_output=True, text=True, timeout=60, check=True).stdout.strip().split(",")
        want = []
        for f in range(-30, 31):
            for u in range(-20, 21):
                for h in range(0, 101, 5):
                    total, share = weight_page.weight(f / 2, u / 2, h)
                    want.append("%.2f %.2f" % (total - 50, share))
        self.assertEqual(len(made), 52521)
        self.assertEqual(made, want)

    def test_links_and_places(self):
        for href in (weight_page.BRIEF, weight_page.HEDGING, weight_page.SWAP):
            self.assertTrue((ROOT / href.strip("/") / "index.html").is_file(), href)
        self.assertIn(weight_page.PATH, build_home.EXAMPLE)
        self.assertIn("<loc>%s</loc>" % weight_page.URL, (ROOT / "sitemap.xml").read_text(encoding="utf-8"))

    def test_build_writes_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "about").mkdir()
            shutil.copy(ROOT / "about/index.html", Path(tmp) / "about/index.html")
            weight_page.build(tmp)
            page = (Path(tmp) / "tools/korean-stock-weight/index.html").read_text(encoding="utf-8")
        self.assertIn("<title>%s</title>" % weight_page.TITLE, page)
        self.assertIn('"@type": "WebApplication"', page)


if __name__ == "__main__":
    unittest.main()
