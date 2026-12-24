#!/bin/bash
# tools/fetch_build.sh [RUN_ID]
#
# Brings the fonts GitHub Actions built (.github/workflows/fonts.yml) into
# out/, for tools/release.sh. Without RUN_ID: the build of origin/main's own
# commit, which must have passed its checks. Whatever was in out/ is replaced.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=zjlgdx/yisu-fonts
RUN=${1:-}
if [ -z "$RUN" ]; then
  git fetch -q origin main
  SHA=$(git rev-parse origin/main)
  RUN=$(gh run list -R "$REPO" --workflow fonts.yml --commit "$SHA" --status success --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  [ -n "$RUN" ] || { echo "no build of main (${SHA:0:7}) has passed: see gh run list -R $REPO --workflow fonts.yml" >&2; exit 1; }
fi
new=$(mktemp -d)
trap 'rm -rf "$new"' EXIT
gh run download "$RUN" -R "$REPO" -n yisu-fonts -D "$new"
(cd "$new" && shasum -a 256 -c SHA256SUMS)
rm -rf out
mkdir out
cp "$new"/* out/
echo "out/ holds run $RUN"
