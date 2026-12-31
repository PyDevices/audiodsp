#!/usr/bin/env bash
# Fetch audiodsp's pinned MP3 decoder into .deps/ for
# standalone builds (a checkout with an Adafruit_MP3 clone already beside it
# needs none of this -- the build glue prefers .deps/ and falls back to
# the sibling).
#
#   ./scripts/fetch_deps.sh          # clone/checkout pins, apply patches
#   ./scripts/fetch_deps.sh --check  # verify only; nonzero on any mismatch
#   ./scripts/fetch_deps.sh --natmod # fetch the native .mpy build kit
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
DEPS="$HERE/.deps"
LOCK="$HERE/DEPENDENCIES.lock"
MODE="${1:-fetch}"
DEP=mp3
if [[ "$MODE" == "--natmod" ]]; then
    DEP=natmod-kit
fi
rc=0
while read -r name url rev; do
    [[ "$name" == "$DEP" ]] || continue
    dir="$DEPS/$name"
    if [[ "$MODE" == "--check" ]]; then
        have=$(git -C "$dir" rev-parse HEAD 2>/dev/null || echo missing)
        if [[ "$have" != "$rev" ]]; then
            echo "MISMATCH $name: have $have, want $rev" >&2; rc=1
        else
            echo "ok $name @ ${rev:0:12}"
        fi
        continue
    fi
    if [[ "$MODE" == "--natmod" ]] &&
        [[ -f "$dir/natmod/natmod_prefix.h" && "$(git -C "$dir" rev-parse --verify HEAD)" == "$rev" ]]; then
        exit 0
    fi
    if [[ ! -d "$dir/.git" ]]; then
        git init -q "$dir"
        git -C "$dir" remote add origin "$url"
    fi
    # A pin can move to another repository; fetch from the one the lock names.
    git -C "$dir" remote set-url origin "$url"
    git -C "$dir" fetch -q --depth 1 origin "$rev"
    git -C "$dir" checkout -qf "$rev"
    if [[ "$MODE" == "--natmod" ]]; then
        echo "ok $name @ ${rev:0:12}"
        exit 0
    fi
done < "$LOCK"
if [[ "$MODE" == "--natmod" ]]; then
    echo "Missing $DEP pin in $LOCK" >&2
    exit 1
fi
if [[ "$MODE" != "--check" ]]; then
    for p in "$HERE"/patches/adafruit_mp3/*.patch; do
        if git -C "$DEPS/mp3" apply --reverse --check "$p" 2>/dev/null; then
            echo "already applied: $(basename "$p")"
        else
            git -C "$DEPS/mp3" apply "$p"
            echo "applied: $(basename "$p")"
        fi
    done
    echo "Dependencies ready under $DEPS"
fi
exit $rc
