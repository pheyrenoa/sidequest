#!/usr/bin/env bash
# AI-assisted (Claude Code): web export for Vercel. Vercel's uploader skips any
# folder named node_modules, so Expo's font assets under dist/assets/node_modules
# would 404; move them to dist/assets/nm and rewrite the paths in the bundle.
set -euo pipefail
cd "$(dirname "$0")/.."
# Keep dist/.vercel (the link to the "sidequest" Vercel project) across rebuilds; without it,
# `vercel deploy` from dist creates a new project named "dist" instead of updating the live site.
link=$(mktemp -d)
[ -d dist/.vercel ] && cp -R dist/.vercel "$link/"
rm -rf dist
npx expo export -p web
[ -d "$link/.vercel" ] && cp -R "$link/.vercel" dist/
if [ -d dist/assets/node_modules ]; then
  mv dist/assets/node_modules dist/assets/nm
  grep -rl "assets/node_modules/" dist --include='*.js' --include='*.html' | xargs sed -i.bak 's#assets/node_modules/#assets/nm/#g'
  find dist -name '*.bak' -delete
fi
cp vercel.json dist/
