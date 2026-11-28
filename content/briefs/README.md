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
og: /assets/og/regime-dial.png
---
```

## Live tool embeds

Place either shortcode on its own line in the Markdown body:

- `{{regime-dial}}` embeds the RYZM Regime Dial (pre-rendered SVG in initial HTML, refreshed from `/data/dashboard_state.json`).
- `{{priced-in-map}}` embeds the RYZM Priced-In Bubble Map (pre-rendered SVG in initial HTML, refreshed from `/data/dashboard_state.json`).

## Build command

```bash
python3 scripts/build_briefs.py
python3 scripts/build_articles.py --retemplate
```

## Rules

- No em dashes (`—`) or en dashes (`–`): `build_briefs.py` fails closed if any appear.
- Facts and numbers must come from verified primary sources with dates.
- No forecasts, trading signals, or promotional tone.
