"""Every text color of the cream theme stays readable on every paper color."""
from pathlib import Path
import re
import unittest
from xml.etree import ElementTree

import reading_aids

ROOT = Path(__file__).resolve().parents[2]


def light(color):
    parts = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    parts = [p / 12.92 if p <= .04045 else ((p + .055) / 1.055) ** 2.4 for p in parts]
    return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]


class Paper(unittest.TestCase):
    def test_text_keeps_its_contrast_on_every_paper_color(self):
        css = (ROOT / "assets/css/palette.css").read_text(encoding="utf-8")
        css = css[css.index("Cream paper (2026-12-24"):]
        tokens = dict(re.findall(r"--([\w-]+): #([0-9a-f]{6});", css.split("{", 1)[1].split("}", 1)[0]))
        for paper in ("bg", "surface", "surface-2", "paper", "chip", "field"):
            for text in ("text", "text-2", "text-muted", "body", "gold-2", "accent", "brick", "green", "red", "amber", "blue", "purple"):
                ratio = (light(tokens[paper]) + .05) / (light(tokens[text]) + .05)
                self.assertGreaterEqual(ratio, 4.5, f"{text} on {paper}")

    def test_nothing_switches_to_dark_on_a_dark_mode_phone(self):
        metas = b'<meta name="theme-color" content="#f4f0e8" media="(prefers-color-scheme: light)">\n<meta name="theme-color" content="#12100e" media="(prefers-color-scheme: dark)">'
        self.assertEqual(reading_aids.BAR.sub(rb'\1#f9f4ea"', metas).count(b"#f9f4ea"), 2)
        for chart in (ROOT / "assets/breaking").glob("*.svg"):
            light_only = reading_aids.DARK.sub(b"", chart.read_bytes())
            self.assertNotIn(b"prefers-color-scheme: dark", light_only, chart.name)
            ElementTree.fromstring(light_only)


if __name__ == "__main__":
    unittest.main()
