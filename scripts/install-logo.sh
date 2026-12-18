#!/usr/bin/env bash
# Installs the APPROVED logo set from ./logo-draft into the live site.
# Run once after you approve the logo:  bash scripts/install-logo.sh
set -euo pipefail
cd "$(dirname "$0")/.."
SRC=logo-draft; BRAND=static/img/brand
[ -f "$SRC/logo.svg" ] || { echo "No logo files in $SRC"; exit 1; }
mkdir -p "$BRAND"
cp "$SRC"/logo.svg "$SRC"/logo-dark.svg "$SRC"/logo-mark.svg "$SRC"/logo.png "$SRC"/favicon.svg \
   "$SRC"/favicon-32.png "$SRC"/apple-touch-icon.png "$SRC"/icon-192.png "$SRC"/icon-512.png "$SRC"/og.png "$BRAND"/
cp "$SRC"/favicon.ico "$SRC"/site.webmanifest static/
echo "Logo installed. Browser-tab icon (favicon), header/footer logo, social-share image and structured-data logo are now active."
