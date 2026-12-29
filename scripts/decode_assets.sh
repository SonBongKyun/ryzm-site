#!/bin/sh
# Decode committed .b64 assets for a Vercel (or local) static build.
# The R mark overwrites the legacy favicon and apple-touch-icon paths so
# existing pages that still point at those URLs show the same icon.
set -e
base64 -d assets/og-image.png.b64 > og-image.png
base64 -d assets/favicon-32.png.b64 > favicon-32.png
base64 -d assets/apple-touch-icon.png.b64 > apple-touch-icon.png
find assets -name '*.b64' -exec sh -c 'base64 -d "$1" > "${1%.b64}"' _ {} \;
# The decoded images are what the site serves; drop the base64 copies from
# this deployment so each deploy uses less Vercel storage.
find assets -name '*.b64' -delete
cp assets/img/ryzm-mark-32.png favicon-32.png
cp assets/img/ryzm-mark.png apple-touch-icon.png

# Cap the home Breaking list at the newest 60 items in the deployed page.
# The hourly Breaking routine prepends items to index.html and never trims,
# so the committed file keeps growing; the build trims its own copy.
if command -v python3 >/dev/null 2>&1; then
  # The intro snapshot is only on the source page now; it must not stop a news deploy.
  python3 scripts/pipeline/home_proof.py || echo "warning: intro snapshot not updated" >&2
  python3 scripts/trim_breaking.py index.html --limit 60
  # Build the news-first home, /updates/ and /tools/ only in this deployment copy.
  python3 scripts/build_home.py
  # A close told in pictures, on its page and on the home page. Never blocks a deploy.
  python3 scripts/story_cards.py || echo "warning: story cards not added" >&2
  # Search-result titles for close pages (scripts/serp_titles.py). Never blocks a deploy.
  python3 scripts/serp_titles.py || echo "warning: search titles not updated" >&2
  # Source-linked desk notes run on the generated copy, after citation numbering.
  python3 scripts/desk_followups.py --write || echo "warning: check desk follow-ups" >&2
else
  echo "warning: python3 not found, serving the full source homepage" >&2
fi
