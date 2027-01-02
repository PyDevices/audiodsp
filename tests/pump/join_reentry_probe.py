# SPDX-FileCopyrightText: 2027 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Run on a threaded MicroPython pump."""

import array
import time

import audiocore
import audiopump


def run():
    import micropython

    if audiopump.driver() == "sinkstub":
        import _pumpsink

        _pumpsink.enable_thread()
    assert audiopump.threaded(), "this probe needs a threaded driver"

    sample = audiocore.RawSample(array.array("h", [0] * 480), sample_rate=24000)
    callback_ran = [False]

    def replace(_):
        audiopump.shutdown()
        audiopump.spawn(sample, 1, bytearray(audiopump.STATUS_BYTES))
        deadline = time.ticks_add(time.ticks_ms(), 500)
        while audiopump.running() and time.ticks_diff(deadline, time.ticks_ms()) > 0:
            time.sleep_ms(1)
        callback_ran[0] = not audiopump.running()

    audiopump.spawn(sample, 1 << 20, bytearray(audiopump.STATUS_BYTES), pace=True, loop=True)
    try:
        micropython.schedule(replace, None)
        assert audiopump.join(1000), "old writer did not finish"
        assert callback_ran[0], "replacement did not run inside join"
        try:
            audiopump.spawn(sample, 1, bytearray(audiopump.STATUS_BYTES))
        except ValueError as exc:
            assert "already spawned" in str(exc), exc
        else:
            raise AssertionError("join reaped the replacement")
    finally:
        audiopump.shutdown()
    print("PASS: join left the completed replacement for its caller")


if __name__ == "__main__":
    run()
