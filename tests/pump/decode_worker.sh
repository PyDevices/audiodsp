#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
#
# The decode worker's gates (audiopump_decode.c), built with a C compiler alone
# and run against a pthread stand-in for the driver's worker hooks. Then the
# planted faults: each must make the test fail, or the test proves nothing.
#
#     tests/pump/decode_worker.sh [fixture.ogg]
set -u
cd "$(dirname "$0")/../.."
fixture=${1:-tests/parity/fixtures/vorbis_stereo.ogg}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
CC=${CC:-cc}
srcs="tests/pump/decode_worker_test.c src/audiopump/audiopump_decode.c src/shared/audiodsp_vorbis.c src/shared/audiodsp_port.c"
build() {
    # shellcheck disable=SC2086
    $CC -O2 -g -pthread -Wall -Wextra -Wno-unused-function -I src "$@" $srcs -o "$work/$out" 2>&1 \
        | grep -v 'third_party/tremor' | grep -E 'warning|error' && return 1
    return 0
}
out=test; build || exit 1
status=0
for case in crc chain loop starve slots stop alloc; do
    if ! timeout 60 "$work/test" "$case" "$fixture"; then
        echo "FAILED: $case" >&2; status=1
    fi
done
planted() {
    if timeout 60 "$work/$out" "$@" >/dev/null 2>&1; then
        echo "the planted fault passed, so this test proves nothing: $*" >&2; status=1
    else
        echo "planted fault caught: $*"
    fi
}
planted crc "$fixture" --fault flip
planted chain "$fixture" --fault flip
planted starve "$fixture" --fault nofeed
planted loop "$fixture" --fault stuck
planted slots "$fixture" --fault skip
out=deaf; build -DAUDIOPUMP_DECODE_FAULT=2 || exit 1
planted stop "$fixture"
out=alloc; build -DAUDIOPUMP_DECODE_FAULT=1 || exit 1
planted alloc "$fixture"
exit $status
