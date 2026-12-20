"""Text on the sky backdrop stays readable wherever the picture is brightest."""
import base64
import io
from pathlib import Path
import re
import unittest

try:
    from PIL import Image
except ImportError:  # the hourly publishers run the suite without Pillow and never touch the pictures
    Image = None

ROOT = Path(__file__).resolve().parents[2]


def light(rgb):
    parts = [c / 255 for c in rgb]
    parts = [p / 12.92 if p <= .04045 else ((p + .055) / 1.055) ** 2.4 for p in parts]
    return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]


class Backdrop(unittest.TestCase):
    @unittest.skipUnless(Image, "Pillow is required to measure the pictures")
    def test_text_on_the_brightest_cloud_keeps_its_contrast(self):
        css = (ROOT / "assets/css/palette.css").read_text(encoding="utf-8")
        css = css[css.index("v16 backdrop"):]
        sky = max(float(v) for v in re.findall(r"--sky: (\.\d+)", css))
        muted = re.search(r"--text-muted: #(\w{6})", css)[1]
        muted = [int(muted[i:i + 2], 16) for i in (0, 2, 4)]
        names = set(re.findall(r"brand/(sky[\w-]*)\.webp", css))
        self.assertEqual(len(names), 3)
        for name in names:
            data = base64.b64decode((ROOT / "assets/img/brand" / (name + ".webp.b64")).read_bytes())
            self.assertLess(len(data), 40000, name)
            picture = Image.open(io.BytesIO(data)).convert("RGB").resize((240, 135))
            brightest = max((picture.getpixel((x, y)) for x in range(240) for y in range(135)), key=light)
            behind = [c * sky + b * (1 - sky) for c, b in zip(brightest, (11, 12, 14))]
            self.assertGreaterEqual((light(muted) + .05) / (light(behind) + .05), 4.5, name)


if __name__ == "__main__":
    unittest.main()
