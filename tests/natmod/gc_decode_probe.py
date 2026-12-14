# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Stress garbage collection and repeated teardown while decoding Vorbis and MP3.

    micropython tests/natmod/gc_decode_probe.py

Decodes the Vorbis and MP3 parity fixtures twice: once normally, and once with
a tiny allocation threshold and a collection before every pulled block while
scratch allocations churn the heap. The decoded byte counts and checksums must
not move. Then opens, decodes and tears down each decoder many times, and drops
decoders without `deinit()`, checking that `gc.mem_alloc()` doesn't climb.
"""

import gc
import hashlib
import io
import sys

import audiocore
import audiomp3
import audiovorbis

HERE = __file__.replace("\\", "/").rsplit("/", 1)[0]
FIXTURES = HERE + "/../parity/fixtures"
STEREO_OGG = FIXTURES + "/vorbis_stereo.ogg"
MONO_OGG = FIXTURES + "/vorbis_mono.ogg"
REWIND_MP3 = FIXTURES + "/rewind.mp3"
MORE = 1
LEAK_BATCHES = 5
LEAK_CYCLES = 8


def decode_pass(sample, stress):
    digest, total = hashlib.sha256(), 0
    while True:
        if stress:
            # Allocate and drop a block of the size Tremor and Helix use, so
            # swept blocks are recycled while the decoder still holds its own.
            _ = bytearray(512)
            gc.collect()
        result, buf = audiocore.get_buffer(sample)
        if buf:
            data = bytes(buf)
            digest.update(data)
            total += len(data)
        if result != MORE:
            return result, total, digest.digest()[:4].hex()


def check_gc_invariance(label, open_decoder):
    gc.threshold(-1)
    gc.collect()
    with open_decoder() as clean:
        want_first = decode_pass(clean, False)
        audiocore.reset_buffer(clean)
        want_second = decode_pass(clean, False)

    gc.collect()
    gc.threshold(256)
    try:
        with open_decoder() as stressed:
            got_first = decode_pass(stressed, True)
            gc.collect()
            audiocore.reset_buffer(stressed)
            got_second = decode_pass(stressed, True)
    finally:
        gc.threshold(-1)

    ok = want_first == got_first and want_second == got_second
    print("gc %-14s %s lap1=%d:%s lap2=%d:%s" % (
        label, "ok" if ok else "FAIL",
        got_first[1], got_first[2], got_second[1], got_second[2]))
    if not ok:
        print("  wanted lap1=%r lap2=%r, got lap1=%r lap2=%r" % (
            want_first, want_second, got_first, got_second))
    return ok


def drop_one(make_from_bytes, raw):
    dec = make_from_bytes(io.BytesIO(raw))
    audiocore.get_buffer(dec)
    audiocore.get_buffer(dec)


def scrub_stack(depth):
    if depth > 0:
        return scrub_stack(depth - 1) + 1
    return 0


def grows(used):
    """Return True when every batch left more memory in use than the last.

    One step up is a stale pointer the collector found on the C stack. A leak
    climbs with every batch.
    """
    return all(after > before for before, after in zip(used, used[1:]))


def check_no_leak(label, make_from_bytes, raw, deinit):
    gc.threshold(-1)
    used = [0] * LEAK_BATCHES
    for batch in range(LEAK_BATCHES):
        for _ in range(LEAK_CYCLES):
            if deinit:
                dec = make_from_bytes(io.BytesIO(raw))
                decode_pass(dec, False)
                dec.deinit()
                dec = None
            else:
                drop_one(make_from_bytes, raw)
        scrub_stack(8)
        gc.collect()
        used[batch] = gc.mem_alloc()

    ok = not grows(used)
    print("leak %-12s %s %s: %s" % (
        label, "ok" if ok else "FAIL", "deinit" if deinit else "drop",
        " ".join(str(value) for value in used)))
    return ok


with open(STEREO_OGG, "rb") as f:
    stereo_bytes = f.read()
with open(MONO_OGG, "rb") as f:
    mono_bytes = f.read()
with open(REWIND_MP3, "rb") as f:
    mp3_bytes = f.read()

ok = True
ok = check_gc_invariance(
    "vorbis_stereo", lambda: audiovorbis.VorbisDecoder(io.BytesIO(stereo_bytes))) and ok
ok = check_gc_invariance(
    "vorbis_mono", lambda: audiovorbis.VorbisDecoder(io.BytesIO(mono_bytes))) and ok
ok = check_gc_invariance(
    "mp3_rewind", lambda: audiomp3.MP3Decoder(io.BytesIO(mp3_bytes))) and ok

for deinit in (True, False):
    ok = check_no_leak("vorbis", audiovorbis.VorbisDecoder, mono_bytes, deinit) and ok
    ok = check_no_leak("mp3", audiomp3.MP3Decoder, mp3_bytes, deinit) and ok

if not ok:
    print("GC DECODE FAIL")
    sys.exit(1)
print("GC DECODE PASS")
