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
for case in crc chain loop race restart eofrestart midrestart endlater lateend midpage chaingap seekgap stopfree starve slots stop alloc; do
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
out=dropheaders; build -DAUDIODSP_TREMOR_FAULT_DROP_HEADERS || exit 1
planted chaingap "$fixture"
out=deaf; build -DAUDIOPUMP_DECODE_FAULT=2 || exit 1
planted stop "$fixture"
# The deaf worker again: shutdown must still leave every slot free.
if ! timeout 60 "$work/$out" shutdown "$fixture" >/dev/null; then
    echo "FAILED: shutdown after a stop that never came back" >&2; status=1
fi
# The case for a refused start runs on the deaf worker, where a stop fails.
if ! timeout 60 "$work/$out" busy "$fixture" >/dev/null; then
    echo "FAILED: a start of a stream whose stop failed" >&2; status=1
fi
out=stale; build -DAUDIOPUMP_DECODE_FAULT=5 || exit 1
planted shutdown "$fixture"
out=strand; build -DAUDIOPUMP_DECODE_FAULT=6 || exit 1
planted shutdown "$fixture"
out=recount; build -DAUDIOPUMP_DECODE_FAULT=9 || exit 1
planted eofrestart "$fixture"
planted midrestart "$fixture"
out=block; build -DAUDIOPUMP_DECODE_FAULT=11 || exit 1
planted midrestart "$fixture"
out=gap; build -DAUDIOPUMP_DECODE_FAULT=12 || exit 1
if ! timeout 60 "$work/$out" lateend "$fixture" >/dev/null; then
    echo "FAILED: input ended while the worker waits for it" >&2; status=1
fi
out=nolook; build -DAUDIOPUMP_DECODE_FAULT=13 || exit 1
planted lateend "$fixture"
out=busy; build -DAUDIOPUMP_DECODE_FAULT=10 || exit 1
planted busy "$fixture"
out=race; build -DAUDIOPUMP_DECODE_FAULT=3 || exit 1
planted race "$fixture"
out=ack; build -DAUDIOPUMP_DECODE_FAULT=4 || exit 1
planted restart "$fixture"
out=alloc; build -DAUDIOPUMP_DECODE_FAULT=1 || exit 1
planted alloc "$fixture"
# ThreadSanitizer: the same cases, where the compiler has it. Clean on the
# worker as written, and a report on the one that flushes before it looks at
# `rewind`.
NORAND=""
# Newer kernels map memory where ThreadSanitizer won't have it; running
# without address randomisation is the usual way round.
if setarch "$(uname -m)" -R true 2>/dev/null; then NORAND="setarch $(uname -m) -R"; fi
if echo 'int main(void){return 0;}' | $CC -fsanitize=thread -x c - -o "$work/tsan_probe" 2>/dev/null \
        && $NORAND "$work/tsan_probe" 2>/dev/null; then
    export TSAN_OPTIONS="exitcode=66 halt_on_error=0"
    out=tsan; build -fsanitize=thread || exit 1
    for case in crc loop race restart stop chaingap; do
        if ! timeout 120 $NORAND "$work/tsan" "$case" "$fixture" >/dev/null 2>"$work/tsan.log"; then
            echo "FAILED under ThreadSanitizer: $case" >&2; head -20 "$work/tsan.log" >&2; status=1
        fi
    done
    out=tsanrace; build -fsanitize=thread -DAUDIOPUMP_DECODE_FAULT=3 || exit 1
    if timeout 120 $NORAND "$work/tsanrace" loop "$fixture" >/dev/null 2>"$work/tsan.log"; then
        echo "ThreadSanitizer found nothing in the planted race" >&2; status=1
    elif grep -q "WARNING: ThreadSanitizer: data race" "$work/tsan.log"; then
        echo "planted fault caught by ThreadSanitizer: loop"
    else
        echo "ThreadSanitizer did not run: $(head -1 "$work/tsan.log")" >&2; status=1
    fi
else
    echo "no working ThreadSanitizer with $CC: skipped"
fi
# AddressSanitizer: a stream freed the moment its stop returns must not be
# written to afterwards. The planted fault gives the worker the window.
if echo 'int main(void){return 0;}' | $CC -fsanitize=address -x c - -o "$work/asan_probe" 2>/dev/null \
        && "$work/asan_probe" 2>/dev/null; then
    export ASAN_OPTIONS="detect_leaks=0"
    out=asan; build -fsanitize=address -fno-omit-frame-pointer || exit 1
    for case in restart eofrestart midrestart stopfree crc chaingap seekgap; do
        if ! timeout 120 "$work/asan" "$case" "$fixture" >/dev/null 2>"$work/asan.log"; then
            echo "FAILED under AddressSanitizer: $case" >&2; head -20 "$work/asan.log" >&2; status=1
        fi
    done
    out=asanwin; build -fsanitize=address -fno-omit-frame-pointer -DAUDIOPUMP_DECODE_FAULT=7 || exit 1
    if timeout 120 "$work/asanwin" stopfree "$fixture" >/dev/null 2>"$work/asan.log"; then
        echo "AddressSanitizer found nothing in the planted window" >&2; status=1
    elif grep -q "heap-use-after-free" "$work/asan.log"; then
        echo "planted fault caught by AddressSanitizer: stopfree"
    else
        echo "AddressSanitizer did not run: $(head -1 "$work/asan.log")" >&2; status=1
    fi
else
    echo "no working AddressSanitizer with $CC: skipped"
fi
exit $status
