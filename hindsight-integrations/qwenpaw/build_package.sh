#!/bin/bash
# Build the zip that QwenPaw installs and the AgentScope Platform marketplace takes:
# dist/memory-hindsight-<version>.zip with a single top-level memory-hindsight/ folder.
set -euo pipefail

cd "$(dirname "$0")"

VERSION=$(sed -n 's/^  "version": "\(.*\)",$/\1/p' plugin.json)
NAME="memory-hindsight"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

(cd frontend && npm ci --no-fund --no-audit && npm run build)

mkdir -p "$STAGE/$NAME/backend" "$STAGE/$NAME/frontend/dist" dist
cp plugin.json plugin.py requirements.txt README.md LICENSE "$STAGE/$NAME/"
cp backend/*.py "$STAGE/$NAME/backend/"
cp frontend/dist/index.js "$STAGE/$NAME/frontend/dist/"

rm -f "dist/$NAME-$VERSION.zip"
(cd "$STAGE" && zip -r -D -q "$OLDPWD/dist/$NAME-$VERSION.zip" "$NAME")
echo "Created $(pwd)/dist/$NAME-$VERSION.zip"
