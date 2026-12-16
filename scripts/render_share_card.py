"""Render a 1200x630 brief share card and store it as base64.

Social apps (Bluesky, Reddit) read og:image. Tool pages already have their own
cards. A brief must not reuse those, or the shared picture shows the tool name
instead of the brief headline.

This step is for authors. The daily dashboard stays on the Python standard
library and does not redraw these files. Run, from the repo root:

  uv run --with pillow python3 scripts/render_share_card.py

Writes assets/og/briefs/<slug>.png.b64 (Vercel decodes every assets/*.b64).
The PNG itself is gitignored.

Card copy comes from the brief front matter. Optional `card:` is a semicolon
separated list of short factual lines. When the body embeds {{regime-dial}} or
{{priced-in-map}}, the right side is cropped from that tool's published PNG.
The bottom-right watermark is the text ryzm.app.
"""
import base64
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_briefs  # noqa: E402

ROOT = build_briefs.ROOT
W, H = 1200, 630
BG = (243, 240, 232)
INK = (28, 31, 29)
MUTED = (60, 66, 62)
BRAND = (36, 90, 79)
DOT = (184, 75, 58)
RULE = (47, 111, 98)
FOOT = (104, 109, 103)

SERIF = "/usr/share/fonts/opentype/urw-base35/P052-Roman.otf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# Crop boxes measured on the 1200x630 tool cards. They keep the chart and drop
# the tool card's own footer and watermark, which this card draws again.
CROPS = {
    "regime-dial": (688, 64, 1176, 548),
    "priced-in-map": (548, 130, 1140, 520),
}


def card_lines(item):
    raw = (item.get("card") or "").strip()
    lines = [part.strip() for part in raw.split(";") if part.strip()]
    for line in lines:
        if "\u2014" in line or "\u2013" in line:
            raise ValueError("card line contains a forbidden dash: %s" % line)
    return lines


def og_rel(slug):
    return "assets/og/briefs/%s.png" % slug


def _wrap(text, font, width):
    words = text.split()
    lines, cur = [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if font.getlength(trial) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def _chart(item):
    body = item.get("body") or ""
    if "{{regime-dial}}" in body:
        return "regime-dial"
    if "{{priced-in-map}}" in body:
        return "priced-in-map"
    return None


def _load_tool_png(kind):
    from PIL import Image
    path = os.path.join(ROOT, "assets", "og", kind + ".png.b64")
    raw = base64.b64decode(open(path, encoding="utf-8").read())
    return Image.open(io.BytesIO(raw)).convert("RGB")


def render_png(item):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(im)
    title_font = ImageFont.truetype(SERIF, 46)
    kicker_font = ImageFont.truetype(SANS_BOLD, 15)
    sans = ImageFont.truetype(SANS, 22)
    small = ImageFont.truetype(SANS, 18)
    foot = ImageFont.truetype(SANS, 16)
    wm = ImageFont.truetype(SANS_BOLD, 20)

    kind = _chart(item)
    text_w = 620 if kind else 1040
    if kind:
        src = _load_tool_png(kind)
        box = CROPS[kind]
        chart = src.crop(box)
        im.paste(chart, (W - chart.width - 36, (H - chart.height) // 2 - 8))

    x = 52
    y = 118
    # Spaced kicker, same voice as the tool cards.
    label = "RYZM BRIEF"
    cursor = x + 22
    draw.ellipse((x, y + 4, x + 12, y + 16), fill=DOT)
    for ch in label:
        draw.text((cursor, y), ch, font=kicker_font, fill=BRAND)
        cursor += kicker_font.getlength(ch) + 1.6
    y += 46

    for line in _wrap(item["title"], title_font, text_w):
        draw.text((x, y), line, font=title_font, fill=INK)
        y += 56
    y += 8
    sub = "%s  |  %s" % (item.get("category") or "Korea Bridge", build_briefs._fmt_date(item["date"]))
    draw.text((x, y), sub, font=small, fill=MUTED)
    y += 46

    for line in card_lines(item)[:4]:
        draw.rectangle((x, y + 4, x + 3, y + 26), fill=RULE)
        draw.text((x + 16, y), line, font=sans, fill=MUTED)
        y += 40

    draw.text((x, H - 52), "Frameworks, not forecasts  ·  Sourced public data", font=foot, fill=FOOT)
    mark = "ryzm.app"
    mw = wm.getlength(mark)
    draw.text((W - 48 - mw, H - 54), mark, font=wm, fill=BRAND)
    return im


def write_card(item):
    im = render_png(item)
    rel = og_rel(item["slug"])
    png_path = os.path.join(ROOT, rel)
    b64_path = png_path + ".b64"
    os.makedirs(os.path.dirname(png_path), exist_ok=True)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    data = buf.getvalue()
    if len(data) > 900_000:
        raise RuntimeError("%s is %d bytes; keep share cards under 900KB" % (rel, len(data)))
    with open(png_path, "wb") as f:
        f.write(data)
    wrapped = "\n".join(_chunks(base64.b64encode(data).decode("ascii"))) + "\n"
    with open(b64_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(wrapped)
    return b64_path, len(data)


def _chunks(text, n=76):
    return [text[i:i + n] for i in range(0, len(text), n)]


def main():
    try:
        import PIL  # noqa: F401
    except ImportError:
        raise SystemExit("Pillow is required: uv run --with pillow python3 scripts/render_share_card.py")
    briefs = build_briefs.load_briefs()
    if not briefs:
        raise SystemExit("no briefs in content/briefs")
    # A card freezes the chart as of its brief. Only draw missing cards unless --force or slugs are given.
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv[1:]
    for item in briefs:
        if args and item["slug"] not in args:
            continue
        existing = os.path.join(ROOT, og_rel(item["slug"]) + ".b64") if not og_rel(item["slug"]).endswith(".b64") else os.path.join(ROOT, og_rel(item["slug"]))
        if os.path.exists(existing) and not (force or args):
            print("KEEP", item["slug"])
            continue
        path, size = write_card(item)
        print("SHARE", item["slug"], size, path)


if __name__ == "__main__":
    main()
