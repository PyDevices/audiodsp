# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check PCM and clean EOF when pulling a WaveFile offline on MicroPython."""

import os
import struct
import sys

import audiocore
import audiopump


PCM = struct.pack("<8h", -12000, 2700, -3000, 14000, -1, 1, 32767, -32768)
HEADER = struct.pack(
    "<4sI4s4sIHHIIHH4sI",
    b"RIFF", 36 + len(PCM), b"WAVE", b"fmt ", 16, 1, 2, 8000, 32000,
    4, 16, b"data", len(PCM),
)
UNTOUCHED = b"\xa5" * 32


def check_native(sample):
    status = bytearray(audiopump.STATUS_BYTES)
    ring = bytearray(128)
    out = bytearray(UNTOUCHED)
    for expected in (PCM, b"", b""):
        audiopump.pull(sample, 1, status, None, ring)
        count = audiopump.drain(out)
        blocks, total, _, _, _, reason = struct.unpack_from("<6Q", status)
        print("WaveFile: %d blocks, %d bytes, %d drained, reason %d"
              % (blocks, total, count, reason))
        assert blocks == bool(expected)
        assert count == total == len(expected)
        assert out == PCM + UNTOUCHED[len(PCM):]
        assert reason == 3, "expected clean end of stream (3), got %d" % reason


def check_truncated(sample):
    status = bytearray(audiopump.STATUS_BYTES)
    out = bytearray(UNTOUCHED)
    audiopump.pull(sample, 1, status, None, bytearray(128))
    reason = struct.unpack_from("<Q", status, 5 * 8)[0]
    print("Truncated WaveFile: reason %d" % reason)
    assert reason == 1
    assert audiopump.drain(out) == 0
    assert out == UNTOUCHED


def check_wrapper(sample, renderer):
    out = bytearray(UNTOUCHED)
    for expected in (len(PCM), 0, 0):
        count = renderer.pull_into(sample, out)
        print("OfflineRenderer: %d bytes" % count)
        assert count == expected
        assert out == PCM + UNTOUCHED[len(PCM):]


def check(path):
    try:
        with open(path, "wb") as wav:
            wav.write(HEADER)
            wav.write(PCM)
        with open(path, "rb") as wav:
            sample = audiocore.WaveFile(wav)
            audiocore.reset_buffer(sample)
            if "--wrapper" in sys.argv:
                from audiodev.pump import OfflineRenderer

                check_wrapper(sample, OfflineRenderer(128))
            else:
                check_native(sample)
        if "--wrapper" not in sys.argv:
            with open(path, "wb") as wav:
                wav.write(HEADER)
                wav.write(PCM[:-4])
            with open(path, "rb") as wav:
                sample = audiocore.WaveFile(wav)
                audiocore.reset_buffer(sample)
                check_truncated(sample)
    finally:
        os.remove(path)


check("offline_wavefile_probe.wav")
print("ALL PASS")
