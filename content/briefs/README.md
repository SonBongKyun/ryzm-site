# RYZM Briefs Authoring Guide

Each Markdown file in `content/briefs/<slug>.md` builds into `https://ryzm.app/briefs/<slug>/`.

## Front matter (required)

```yaml
---
title: Clear, factual headline with no em dashes
date: 2026-11-28
description: One or two plain sentences for meta description and index cards.
category: Korea Bridge
tags: Korea Bridge, USD/KRW, Dollar Liquidity
og: /assets/og/briefs/<slug>.png
card: One sourced fact; a second fact; a third fact
---
```

`card` is optional. Each piece is one short line on the share image. Use a
semicolon between lines. Numbers must already be in the brief and in the
dashboard. Do not put a forecast or a trade instruction on the card.

Render the image before `build_briefs.py`. The site build does not draw PNGs:

```bash
uv run --with pillow python3 scripts/render_share_card.py
```

That writes `assets/og/briefs/<slug>.png.b64`. The card crops the Regime Dial
or the Priced-In Map when the body embeds that tool, and it stamps `ryzm.app`
at the bottom right.

## Live tool embeds

Place either shortcode on its own line in the Markdown body:

- `{{regime-dial}}` embeds the RYZM Regime Dial (pre-rendered SVG in initial HTML, refreshed from `/data/dashboard_state.json`).
- `{{priced-in-map}}` embeds the RYZM Priced-In Bubble Map (pre-rendered SVG in initial HTML, refreshed from `/data/dashboard_state.json`).

## Build command

```bash
python3 scripts/build_briefs.py
```

`build_briefs.py` also patches the Briefs link into existing pages. Do not run
`build_articles.py --retemplate` for a new brief. That command rewrites every
article body.

## Rules

- No em dashes (`—`) or en dashes (`–`): `build_briefs.py` fails closed if any appear.
- Facts and numbers must come from verified primary sources with dates.
- No forecasts, trading signals, or promotional tone.
