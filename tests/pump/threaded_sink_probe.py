# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Run the production pump against a clocked, blocking Unix test sink."""

import array
import gc
import struct
import sys
import time
import uctypes

import _pumpsink as sink
import audiocore
import audiopump


RATE = 24000
CHUNK_BYTES = RATE // 100 * 2
ERROR = 5
PARKED = 7
SINK_TIMEOUTS = 14
SAMPLES = array.array("h", range(RATE * 2 // 5))
PCM = bytes(SAMPLES)
REPLACEMENT = b"\xa5" * len(PCM)


def wait_for(predicate):
    started = time.ticks_ms()
    while not predicate():
        assert time.ticks_diff(time.ticks_ms(), started) < 700, "pump did not make progress"
        time.sleep_ms(1)


def reclaim_buffer(address):
    # MicroPython's GC uses its own heap. Prove it has handed out the very
    # same allocation before looking for the replacement bytes in the sink.
    gc.collect()
    candidates = []
    for _ in range(16):
        candidate = bytearray(REPLACEMENT)
        if uctypes.addressof(candidate) == address:
            return candidate
        candidates.append(candidate)
    raise AssertionError("could not reuse the deinitialised sample's buffer")


def check(case):
    capture = bytearray(len(PCM) * 2)
    status = bytearray(audiopump.STATUS_BYTES)
    sink.arm(capture, len(capture))
    if case == "progress":
        # This write fits within 200 ms on its own, but crosses that mark
        # from the start of the block after the first eleven 10 ms chunks.
        sink.delay_write(12, 120)
    elif case == "deadline":
        sink.delay_write(4, 5000)
    deinit = case.startswith("deinit_")
    if deinit:
        gc.collect()
        samples = array.array("h", PCM)
        address = uctypes.addressof(samples)
        sample = audiocore.RawSample(samples, sample_rate=RATE)
        del samples
    else:
        sample = audiocore.RawSample(SAMPLES, sample_rate=RATE)
    check_timeout = case in ("progress", "deadline")
    limit = 200 if check_timeout else 1200
    blocks = 1 if check_timeout else 2
    assert audiopump.spawn(sample, blocks, status, sink="stub", loop=True,
                           pace=True, timeout_ms=limit) == -1
    try:
        # The first write blocks in the sink until the park request wakes it.
        wait_for(lambda: sink.taken()[1] != 0)
        assert sink.taken() == (0, 1)
        if case != "deinit_in_flight":
            assert sink.park_in_write(200000), "did not park within a chunk"
            paused = sink.taken()
            assert paused == (CHUNK_BYTES, 1), ("park did not land at the first chunk", paused)
            assert struct.unpack_from("<Q", status, PARKED * 8)[0] == 1
            time.sleep_ms(25)
            assert sink.taken() == paused, "wrote while paused"

        if deinit:
            if case == "deinit_retarget":
                audiopump.retarget(audiocore.RawSample(SAMPLES, sample_rate=RATE))
            sample.deinit()
            reclaimed = reclaim_buffer(address)
            if case != "deinit_in_flight":
                assert sink.taken() == paused, "deinit wrote while paused"
            if case == "deinit_stop":
                audiopump.stop()
            else:
                audiopump.unpark()
            assert audiopump.join(2000), "pump still held a deinitialised sample"
            written, _ = sink.taken()
            assert written >= CHUNK_BYTES, "sink did not finish its first chunk"
            expected = PCM[:CHUNK_BYTES] + PCM if case == "deinit_retarget" else PCM[:written]
            assert capture[:written] == expected, "sink output changed after deinit"
            assert reclaimed == REPLACEMENT
        elif case == "resume":
            audiopump.unpark()
            assert audiopump.join(2000), "pump never finished the two blocks"
            assert sink.taken()[0] == len(capture), "short output after resume"
            assert capture == PCM * 2, "samples after resume changed or moved"
        elif case == "boundary":
            assert not audiopump.park(5000), "boundary park acknowledged a partial block"
            assert not sink.at_boundary(), "boundary flag is set inside a write"
            assert audiopump.park(1200000), "pump did not reach the block boundary"
            assert sink.at_boundary(), "boundary flag is missing"
            assert sink.taken()[0] == len(PCM), "park acknowledged before the block was written"
        elif case == "stop":
            audiopump.stop()
            assert audiopump.join(2000), "pump never stopped"
            assert sink.taken() == paused, "sink was called after stop"
        elif check_timeout:
            time.sleep_ms(250)
            audiopump.unpark()
            assert audiopump.join(1200), "sink did not finish within its write timeout"
            written, calls = sink.taken()
            timeouts = struct.unpack_from("<Q", status, SINK_TIMEOUTS * 8)[0]
            print("%s: %d/%d bytes captured, %d writes, %d sink timeouts"
                  % (case, written, len(PCM), calls, timeouts))
            if case == "progress":
                assert written == len(PCM), "sink truncated a block while making progress"
                assert timeouts == 0
            else:
                assert (written, calls, timeouts) == (3 * CHUNK_BYTES, 4, 1)
                timeout = sink.delayed_timeout_ms()
                assert timeout == limit, ("stalled chunk did not get its full timeout", timeout, limit)
            assert capture[:written] == PCM[:written], "sink output changed"
    finally:
        audiopump.stop()
        assert audiopump.join(2000), "pump did not release its thread"
    print("PASS threaded sink", case)


def check_repark(case):
    mid = case == "repark_mid"
    park = sink.park_in_write if mid else audiopump.park
    capture = bytearray(len(PCM) * 3)
    status = bytearray(audiopump.STATUS_BYTES)
    sink.arm(capture, len(capture))
    sample = audiocore.RawSample(SAMPLES, sample_rate=RATE)
    assert audiopump.spawn(sample, 3, status, sink="stub", loop=True, timeout_ms=1200) == -1
    try:
        wait_for(lambda: sink.taken()[1] != 0)
        assert park(1200000), "initial park did not land"
        assert sink.at_boundary() != mid, "initial park landed in the wrong place"
        sink.hold_park_wait(True)
        try:
            wait_for(sink.park_wait_held)
            paused = sink.taken()[0]
            audiopump.unpark()
            got = park(0)
            print(case, "park(0) with the previous wait held:", got)
            assert not got, "park acknowledged the previous request"
        finally:
            sink.hold_park_wait(False)

        wait_for(lambda: sink.taken()[0] > paused)
        assert park(1200000), "new park did not get an acknowledgement"
        assert struct.unpack_from("<Q", status, PARKED * 8)[0] == 1
        paused = sink.taken()
        time.sleep_ms(25)
        assert sink.taken() == paused, "wrote after acknowledging the new park"
        audiopump.unpark()
        assert audiopump.join(3000), "pump did not finish after the second unpark"
        assert capture == PCM * 3, "samples after resume changed or moved"
    finally:
        audiopump.stop()
        assert audiopump.join(2000), "pump did not release its thread"
    print("PASS threaded sink", case)


def check_end(case):
    # A one-shot plays out, and the pump is held on its way out: its loop has
    # ended, but it has not said finished yet. A retarget there used to return
    # as though the new tail would play, and then nothing played it.
    short = SAMPLES[:RATE // 10]
    capture = bytearray(len(short) * 4)
    status = bytearray(audiopump.STATUS_BYTES)
    sink.arm(capture, len(capture))
    sink.hold_end(True)
    raised = None
    try:
        sample = audiocore.RawSample(short, sample_rate=RATE)
        assert audiopump.spawn(sample, 100, status, sink="stub", loop=False,
                               timeout_ms=1200) == -1
        wait_for(lambda: sink.taken()[1] != 0)
        audiopump.unpark()      # end the first write's wait for a park
        started = time.ticks_ms()
        while not sink.end_held():
            assert time.ticks_diff(time.ticks_ms(), started) < 2000, "pump did not end"
            time.sleep_ms(1)
        assert not audiopump.running(), "pump still reports running after it decided to end"
        replacement = audiocore.RawSample(array.array("h", [-1000] * len(short)),
                                          sample_rate=RATE)
        try:
            if case == "end_retarget_fade":
                audiopump.retarget(replacement, loop=False, fade=True)
            else:
                audiopump.retarget(replacement, loop=False)
        except RuntimeError as err:
            raised = err
    finally:
        sink.hold_end(False)
        audiopump.stop()
        assert audiopump.join(2000), "pump did not release its thread"
    written = sink.taken()[0]
    played = capture[len(short) * 2:written].count(b"\x18\xfc") * 2
    print("%s: raised %r, %d of %d bytes, %d bytes of the new tail"
          % (case, raised, written, len(capture), played))
    assert capture[:len(short) * 2] == bytes(short), "the one-shot changed"
    assert raised is not None or played == len(short) * 2, \
        "retarget returned, and the new tail never played"
    print("PASS threaded sink", case)


def check_fade_retarget_limit():
    short = SAMPLES[:RATE // 10]
    pcm = bytes(short)
    capture = bytearray(len(pcm) * 2)
    status = bytearray(audiopump.STATUS_BYTES)
    sink.arm(capture, len(capture))
    sample = audiocore.RawSample(short, sample_rate=RATE)
    replacement = audiocore.RawSample(array.array("h", [-1000] * len(short)), sample_rate=RATE)
    assert audiopump.spawn(sample, 1, status, sink="stub", loop=False,
                           timeout_ms=1200) == -1
    try:
        # The first write is already in flight. Leave the stub's one-second
        # wait to expire so the fade request reaches the pump before EOF.
        wait_for(lambda: sink.taken()[1] != 0)
        assert sink.taken() == (0, 1)
        try:
            outcome = audiopump.retarget(replacement, loop=False, fade=True,
                                         timeout_us=2000000)
        except RuntimeError as err:
            outcome = err
        assert audiopump.join(2000), "pump did not finish at its block limit"
        written, _ = sink.taken()
        error = struct.unpack_from("<Q", status, ERROR * 8)[0]
        print("fade_retarget_limit: retarget %r, error %d, %d of %d one-shot bytes, "
              "%d bytes after the one-shot" % (
                  outcome, error, written, len(pcm), max(0, written - len(pcm))))
        assert isinstance(outcome, RuntimeError), "retarget did not raise at the block limit"
        assert error == 3, "pump did not report one-shot EOF"
        assert written == len(pcm) and capture[:written] == pcm, "one-shot output changed"
    finally:
        audiopump.stop()
        assert audiopump.join(2000), "pump did not release its thread"
    print("PASS threaded sink fade_retarget_limit")


end_cases = ("end_retarget", "end_retarget_fade")
repark_cases = ("repark_boundary", "repark_mid")
cases = ("resume", "boundary", "stop", "progress", "deadline",
         "deinit_resume", "deinit_stop", "deinit_in_flight", "deinit_retarget") \
    + repark_cases + end_cases + ("fade_retarget_limit",)
if len(sys.argv) > 1:
    assert sys.argv[1] in cases
    cases = (sys.argv[1],)
sink.enable_thread()
assert audiopump.driver() == "sinkstub" and audiopump.threaded()
for name in cases:
    if name in repark_cases:
        check_repark(name)
    elif name in end_cases:
        check_end(name)
    elif name == "fade_retarget_limit":
        check_fade_retarget_limit()
    else:
        check(name)
