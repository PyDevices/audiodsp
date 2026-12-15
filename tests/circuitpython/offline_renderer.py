# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check that CircuitPython renders into caller-owned buffers without allocating."""

import gc
from array import array

import audiocore
import audiopump


def check():
    assert hasattr(audiopump, "_OfflineRenderer")
    renderer = audiopump._OfflineRenderer(128)
    pcm = array("h", range(-32, 32))
    sample = audiocore.RawSample(pcm, channel_count=2)
    out = array("h", bytes(128))
    gc.collect()
    gc.disable()
    try:
        before = gc.mem_free()
        for i in range(1000):
            pcm[0] = i
            assert renderer.pull_into(sample, out) == 128
            assert out[0] == i
        used = before - gc.mem_free()
    finally:
        gc.enable()
    print("1000 pulls allocated %d bytes" % used)
    assert used == 0
    assert out == pcm

    # A short destination takes a prefix, but the ring must fit the whole block.
    short = bytearray(8)
    assert renderer.pull_into(sample, short) == 8
    assert short == bytes(pcm)[:8]
    try:
        audiopump._OfflineRenderer(64).pull_into(sample, out)
    except ValueError:
        pass
    else:
        raise AssertionError("a short ring dropped the block silently")


check()
print("ALL PASS")
