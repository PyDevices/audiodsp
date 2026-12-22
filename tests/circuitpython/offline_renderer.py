# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check allocation-free rendering and WaveFile EOF on CircuitPython."""

import gc
import os
import struct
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


def check_wavefile_eof():
    path = "offline_renderer_wavefile.wav"
    pcm = struct.pack("<8h", -12000, 2700, -3000, 14000, -1, 1, 32767, -32768)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(pcm), b"WAVE", b"fmt ", 16, 1, 2, 8000, 32000,
        4, 16, b"data", len(pcm),
    )
    try:
        with open(path, "wb") as wav:
            wav.write(header)
            wav.write(pcm)
        renderer = audiopump._OfflineRenderer(128)
        untouched = bytes([0xA5] * 32)
        out = bytearray(untouched)
        with open(path, "rb") as wav:
            sample = audiocore.WaveFile(wav)
            audiocore.reset_buffer(sample)
            count = renderer.pull_into(sample, out)
            assert count == 4 * 4  # Four stereo frames of signed 16-bit PCM.
            assert out[:count] == pcm
            assert out[count:] == untouched[count:]
            print("WaveFile rendered %d frames with matching PCM" % (count // 4))

            for _ in range(2):
                assert renderer.pull_into(sample, out) == 0
                assert out[:count] == pcm
                assert out[count:] == untouched[count:]
            print("WaveFile EOF returned 0 twice and left the output intact")
    finally:
        os.remove(path)


check()
check_wavefile_eof()
print("ALL PASS")
