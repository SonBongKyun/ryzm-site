#!/bin/sh
# Decode committed .b64 assets for a Vercel (or local) static build.
# The R mark overwrites the legacy favicon and apple-touch-icon paths so
# existing pages that still point at those URLs show the same icon.
set -e
base64 -d assets/og-image.png.b64 > og-image.png
base64 -d assets/favicon-32.png.b64 > favicon-32.png
base64 -d assets/apple-touch-icon.png.b64 > apple-touch-icon.png
find assets -name '*.b64' -exec sh -c 'base64 -d "$1" > "${1%.b64}"' _ {} \;
cp assets/img/ryzm-mark-32.png favicon-32.png
cp assets/img/ryzm-mark.png apple-touch-icon.png
