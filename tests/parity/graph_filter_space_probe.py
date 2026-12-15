# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Compare BIQUAD and FBDELAY with the standalone nodes through live moves.

Run with --fault to move just the graph delay by six extra frames. The
comparison must fail even if both nodes still use the same kernel.
"""

import sys
from array import array
from hashlib import sha256

import audiocore
import audiograph as ag
import audiospace
import audiotone

RATE = 48000
FRAMES = 256


def compare(name, kind, arg, node, settings, levels, move):
    graph = ag.Graph(sample_rate=RATE, frames=FRAMES, channel_count=1, buffers=2, nodes=2)
    src, dst = graph.buffer(), graph.buffer()
    effect = graph.add(kind, ag.ALWAYS, (src,), dst, arg)
    graph.add(ag.OUT, ag.ALWAYS, (dst,), None)
    for slot, value in settings:
        graph.set(effect, slot, value)

    samples = array("h", (level for level in levels for _ in range(FRAMES)))
    node.play(audiocore.RawSample(samples, sample_rate=RATE))
    out = array("h", [0] * FRAMES)
    digest = sha256()
    for block in range(len(levels)):
        move(block, graph, effect, node)
        graph.write(src, samples[block * FRAMES:(block + 1) * FRAMES])
        graph.run(out, 0)
        expected = bytes(audiocore.get_buffer(node)[1])
        if len(expected) != 2 * FRAMES:
            raise AssertionError("unequal buffer lengths")
        if bytes(out) != expected:
            for i, value in enumerate(array("h", expected)):
                if out[i] != value:
                    print("%s differs at frame %d: graph %d, standalone %d" %
                          (name, block * FRAMES + i, out[i], value))
                    sys.exit(1)
        digest.update(bytes(out))
    print(name, digest.digest().hex())


def move_delay(block, graph, effect, node):
    if block == 3:
        node.set(delay_ms=11.25)
        graph.set(effect, ag.DELAY_MS, 11.375 if "--fault" in sys.argv else 11.25)


def move_filter(block, graph, effect, node):
    if block == 1:
        node.frequency = 3750
        graph.set(effect, ag.BIQUAD_FREQUENCY, 3750)
    if block == 3:
        node.frequency = 80
        node.gain_db = -9
        graph.set(effect, ag.BIQUAD_FREQUENCY, 80)
        graph.set(effect, ag.BIQUAD_GAIN_DB, -9)


levels = (12000, -8000, 0, 6000)
delay = audiospace.FeedbackDelay(sample_rate=RATE, channel_count=1, max_delay_ms=60,
                                 delay_ms=7.5, feedback=0.375, mix=1.5,
                                 damping_hz=4000, wow_hz=0.5, wow_depth_ms=1)
compare("FBDELAY", ag.FBDELAY, 60, delay,
        ((ag.DELAY_MS, 7.5), (ag.DELAY_FEEDBACK, 0.375), (ag.DELAY_MIX, 1.5),
         (ag.DELAY_DAMPING_HZ, 4000), (ag.DELAY_WOW_HZ, 0.5), (ag.DELAY_WOW_DEPTH_MS, 1)),
        levels + (0,) * 12, move_delay)

# Move again before the first 1024-frame walk ends, then let the second
# finish and exercise the direct-form state it hands back.
for mode in range(7):
    tone = audiotone.Biquad(mode=mode, frequency=1200, Q=2.0, gain_db=6,
                            sample_rate=RATE, channel_count=1, buffer_size=2 * FRAMES)
    compare("BIQUAD-%d" % mode, ag.BIQUAD, 0, tone,
            ((ag.BIQUAD_MODE, mode), (ag.BIQUAD_FREQUENCY, 1200),
             (ag.BIQUAD_Q, 2), (ag.BIQUAD_GAIN_DB, 6)), levels * 3, move_filter)
