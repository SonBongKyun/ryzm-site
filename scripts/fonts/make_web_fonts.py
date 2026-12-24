"""Make the two web fonts from the picture-card fonts.

    uv run --with fonttools --with brotli python scripts/fonts/make_web_fonts.py CARD_FONTS_DIR OUT_DIR

CARD_FONTS_DIR holds kaushan.ttf and playpen.ttf. Save each result as base64 in assets/fonts/NAME.woff2.b64.
Both fonts are under the SIL Open Font License. "Kaushan Script" is a reserved name, so the changed file is "RYZM Script".
"""
import sys

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

FEATURES = ["kern", "liga", "mark", "mkmk", "ccmp", "locl"]
LATIN = (
    set(range(0x20, 0x7F)) | set(range(0xA0, 0x100)) - {0xAD}
    | {0x131, 0x152, 0x153, 0x160, 0x161, 0x178, 0x17D, 0x17E, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026}
    | {0x20AC, 0x20A9, 0x2122, 0x2190, 0x2192, 0x2212, 0x2248, 0x2264, 0x2265}
)
# The cards set numbers in the hand font, so the brush font leaves out digits, $, % and +.
NO_NUMBERS = {c for c in LATIN if not (0x30 <= c <= 0x39 or c in (0x24, 0x25, 0x2B))}


def make(source, codes, name, out, weights=None):
    font = TTFont(source)
    options = subset.Options()
    options.layout_features = FEATURES
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    options.notdef_outline = True
    options.hinting = False
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=codes)
    subsetter.subset(font)
    if weights:
        font = instancer.instantiateVariableFont(font, {"wght": weights})
    for record in font["name"].names:
        if record.nameID in (1, 4, 16):
            record.string = name
        elif record.nameID == 6:
            record.string = name.replace(" ", "")
        elif record.nameID == 3:
            record.string = name + " web subset"
    font.flavor = "woff2"
    font.save(out)


if __name__ == "__main__":
    source_dir, out_dir = sys.argv[1], sys.argv[2]
    make(f"{source_dir}/kaushan.ttf", NO_NUMBERS, "RYZM Script", f"{out_dir}/ryzm-script.woff2")
    make(f"{source_dir}/playpen.ttf", LATIN, "RYZM Hand", f"{out_dir}/ryzm-hand.woff2", (400, 800))
