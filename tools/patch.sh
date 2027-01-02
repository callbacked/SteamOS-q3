#!/bin/bash
# patch.sh [BASE]: writes patches/base.patch from the changed base (default work/base), and marks that base as up to date for the installer.
set -euo pipefail
cd "$(dirname "$0")/.."; repo=$PWD base=${1:-work/base}
commit=$(sed -n 's/^BASE_URL, BASE_COMMIT = .*"\([0-9a-f]\{40\}\)"$/\1/p' installer/setup.py)
index=$(mktemp -u)   # an index of its own: the base's stays as it is
trap 'rm -f "$index"' EXIT
export GIT_INDEX_FILE=$index
git -C "$base" read-tree "$commit"
git -C "$base" add -A -- . ':!.ready'
git -C "$base" diff --cached --binary "$commit" > patches/base.patch
sum=$( (sha256sum patches/base.patch 2>/dev/null || shasum -a 256 patches/base.patch) | cut -c1-64)
printf '%s %s' "$commit" "$sum" > "$base/.ready"
# does it fit an untouched copy, and give the same files?
unset GIT_INDEX_FILE; fresh=$(mktemp -d); trap 'rm -rf "$index" "$fresh"' EXIT
git -C "$base" archive "$commit" | tar -xf - -C "$fresh"
git -C "$fresh" init -q; git -C "$fresh" apply --whitespace=nowarn "$repo/patches/base.patch"
git -C "$base" ls-files -co --exclude-standard | grep -vx .ready | while read -r file; do [ ! -e "$base/$file" ] || cmp "$base/$file" "$fresh/$file"; done
echo "patches/base.patch: $(grep -c '^diff --git' patches/base.patch) files"
