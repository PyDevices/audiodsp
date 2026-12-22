# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check WaveFile pulls and exact-block audiospeed loops on MicroPython."""

import os
import struct
import sys

import audiocore
import audiopump
import audiospeed


PCM = struct.pack("<8h", -12000, 2700, -3000, 14000, -1, 1, 32767, -32768)
UNTOUCHED = b"\xa5" * 32
NO_ERROR = 0
BUFFER_ERROR = 1
DONE = 3


def write_wave(path, pcm, declared_size=len(PCM)):
    with open(path, "wb") as wav:
        wav.write(struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF", 36 + declared_size, b"WAVE", b"fmt ", 16, 1, 2, 8000, 32000,
            4, 16, b"data", declared_size,
        ))
        wav.write(pcm)


def check_pull(sample, expected, reason, renderer, eof_blocks=0):
    out = bytearray(UNTOUCHED)
    name = type(sample).__name__
    if renderer is None:
        status = bytearray(audiopump.STATUS_BYTES)
        audiopump.pull(sample, 1, status, None, bytearray(128))
        count = audiopump.drain(out)
        blocks, total, _, _, _, actual = struct.unpack_from("<6Q", status)
        print("%s: %d blocks, %d bytes, %d drained, reason %d"
              % (name, blocks, total, count, actual))
        assert actual == reason, "%s: expected reason %d, got %d" % (name, reason, actual)
        assert blocks == (1 if expected else eof_blocks)
        assert total == len(expected)
    else:
        try:
            count = renderer.pull_into(sample, out)
        except RuntimeError as exc:
            print("OfflineRenderer %s: %s" % (name, exc))
            assert reason == BUFFER_ERROR and str(exc) == "a node in the graph returned no buffer"
            count = 0
        else:
            print("OfflineRenderer %s: %d bytes" % (name, count))
            assert reason != BUFFER_ERROR, "%s: expected a buffer error" % name
    assert count == len(expected)
    assert out == expected + UNTOUCHED[len(expected):]


def check_exact_block_loop(wrap):
    # At unity, 128 mono 8-bit frames fill one output block. The pump must
    # consume the empty DONE block between the two copies before rewinding.
    pcm = bytearray(range(128))
    sample = wrap(audiocore.RawSample(pcm, sample_rate=8000))
    status = bytearray(audiopump.STATUS_BYTES)
    ring = bytearray(len(pcm) * 4)
    out = bytearray(len(pcm) * 2)
    threaded = audiopump.threaded()
    audiopump.spawn(sample, 3, status, ring=ring, loop=True)
    try:
        if not threaded:
            audiopump.service(4)
        assert audiopump.join(1000), "loop pump did not finish"
        count = audiopump.drain(out)
        blocks, total, _, _, _, reason = struct.unpack_from("<6Q", status)
        name = type(sample).__name__
        print("%s exact-block loop (%s): %d blocks, %d bytes, %d drained, reason %d"
              % (name, "worker" if threaded else "service", blocks, total, count, reason))
        assert reason == NO_ERROR, "%s: looping stopped with reason %d" % (name, reason)
        assert blocks == 3
        assert count == total == len(out)
        assert out == bytes(pcm) * 2
    finally:
        audiopump.shutdown()


def check(path, renderer):
    for wrap, eof_blocks in (
        (lambda sample: sample, 0),
        (audiospeed.SpeedChanger, 1),
        (audiospeed.Resampler, 1),
    ):
        write_wave(path, PCM[:-4])
        with open(path, "rb") as wav:
            sample = wrap(audiocore.WaveFile(wav))
            audiocore.reset_buffer(sample)
            check_pull(sample, b"", BUFFER_ERROR, renderer)

        write_wave(path, PCM)
        with open(path, "rb") as wav:
            sample = wrap(audiocore.WaveFile(wav))
            audiocore.reset_buffer(sample)
            check_pull(sample, PCM, DONE, renderer)
            check_pull(sample, b"", DONE, renderer, eof_blocks)
            check_pull(sample, b"", DONE, renderer, eof_blocks)

    for wrap in (audiospeed.SpeedChanger, audiospeed.Resampler):
        write_wave(path, b"", declared_size=0)
        with open(path, "rb") as wav:
            sample = wrap(audiocore.WaveFile(wav))
            audiocore.reset_buffer(sample)
            check_pull(sample, b"", DONE, renderer)

        sample = wrap(audiocore.RawSample(bytearray(1), channel_count=2))
        check_pull(sample, b"", BUFFER_ERROR, renderer)
        check_pull(sample, b"", BUFFER_ERROR, renderer)

        # Each half of this WaveFile buffer holds two stereo frames.
        write_wave(path, PCM[:8])
        with open(path, "rb") as wav:
            sample = wrap(audiocore.WaveFile(wav, bytearray(16)))
            audiocore.reset_buffer(sample)
            check_pull(sample, PCM[:8], NO_ERROR, renderer)
            check_pull(sample, b"", BUFFER_ERROR, renderer)
            with open(path, "ab") as repaired:
                repaired.write(PCM[8:])
            check_pull(sample, b"", BUFFER_ERROR, renderer)
            audiocore.reset_buffer(sample)
            check_pull(sample, PCM, DONE, renderer)


renderer = None
if "--wrapper" in sys.argv:
    from audiodev.pump import OfflineRenderer

    renderer = OfflineRenderer(128)
else:
    for wrap in (audiospeed.SpeedChanger, audiospeed.Resampler):
        check_exact_block_loop(wrap)

path = "offline_wavefile_probe.wav"
try:
    check(path, renderer)
finally:
    os.remove(path)
print("ALL PASS")
