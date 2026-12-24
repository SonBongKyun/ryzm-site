"""The two title fonts: files, licence and how the pages load them."""
import base64
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CSS = (ROOT / "assets/css/palette.css").read_text(encoding="utf-8")


class CardFonts(unittest.TestCase):
    def test_every_font_in_the_css_is_a_real_small_woff2_file(self):
        files = re.findall(r'url\("(/assets/fonts/[^"]+\.woff2)"\)', CSS)
        self.assertEqual(len(files), 2)
        for path in files:
            data = base64.b64decode((ROOT / (path[1:] + ".b64")).read_bytes())
            self.assertEqual(data[:4], b"wOF2", path)
            self.assertLess(len(data), 60_000, path)

    def test_the_brush_font_leaves_numbers_to_the_other_font(self):
        face = re.search(r'@font-face \{\s*font-family: "RYZM Script".*?\}', CSS, re.S).group(0)
        ranges = [[int(x, 16) for x in part.split("-")] for part in re.findall(r"U\+([0-9A-F]+(?:-[0-9A-F]+)?)", face)]
        for char in "0123456789$%+":
            self.assertFalse([r for r in ranges if r[0] <= ord(char) <= r[-1]], char)
        self.assertRegex(CSS, r'--script: "RYZM Script", "RYZM Hand",')

    def test_the_licence_is_published_and_the_reserved_name_is_not_used(self):
        for name in ("OFL-kaushan-script.txt", "OFL-playpen-sans.txt"):
            self.assertIn("SIL Open Font License", (ROOT / "assets/fonts" / name).read_text(encoding="utf-8"))
        self.assertNotIn('font-family: "Kaushan', CSS)


if __name__ == "__main__":
    unittest.main()
