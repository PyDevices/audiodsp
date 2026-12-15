# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Render filters and delay lines whose PCM can differ between runtimes.

verify_filter_space.py checks each render against the same interpreter before
the change. The native module comparison runs these cases too.
"""

from array import array
from hashlib import sha256

import audiocore
import audiodelays
import audiofilters
import audiofreeverb
import audiospace
import synthio

RATE = 48000
Mode = synthio.FilterMode


def source(frames, channels=1, level=16000):
    # Different words on the two channels, with no floating point in the input.
    words = array("h", ((7919 * i) % (2 * level) - level
                        for i in range(frames * channels)))
    return audiocore.RawSample(words, sample_rate=RATE, channel_count=channels)


def render(name, node, blocks, changes=()):
    digest = sha256()
    for block in range(blocks):
        for when, obj, attr, value in changes:
            if block == when:
                setattr(obj, attr, value)
        digest.update(bytes(audiocore.get_buffer(node)[1]))
    print(name, digest.digest().hex())


def cascades():
    # The wheel applies the knee at each stage and mixes against the last
    # stage's input. The native stream mixes once against the original dry.
    for name, level, mix in (("hot", 32000, 1.0), ("partial", 9000, 0.375)):
        shelf = synthio.Biquad(Mode.HIGH_SHELF, 1800, 0.75, A=1.75)
        low = synthio.Biquad(Mode.LOW_PASS, 4100, 1.5)
        node = audiofilters.Filter(filter=(shelf, low), mix=mix, sample_rate=RATE,
                                   channel_count=2, buffer_size=1024)
        node.play(source(317, 2, level), loop=True)
        render(name, node, 8, ((2, shelf, "frequency", 120),
                               (4, shelf, "A", 0.625), (6, low, "Q", 4.0)))

    # Changing the object on a playing stream leaves the wheel's original
    # chain in place. Capture the setter separately from moving a section.
    low = synthio.Biquad(Mode.LOW_PASS, 4100, 4.0)
    node = audiofilters.Filter(filter=None, sample_rate=RATE)
    node.play(source(1024))
    render("assign", node, 4, ((1, node, "filter", low), (3, node, "filter", None)))


def repeats():
    # All seven shapes also run in the wheel's private feedback filter.
    # The low shelf at 40 Hz exposes its different reciprocal square root.
    for name, mode in (("low", Mode.LOW_PASS), ("high", Mode.HIGH_PASS),
                       ("band", Mode.BAND_PASS), ("notch", Mode.NOTCH),
                       ("peak", Mode.PEAKING_EQ), ("bass", Mode.LOW_SHELF),
                       ("treble", Mode.HIGH_SHELF)):
        section = synthio.Biquad(mode, 40 if name == "bass" else 2300, 0.7, A=1.4)
        echo = audiodelays.Echo(max_delay_ms=20, delay_ms=8, decay=0.625,
                                filter=section, mix=1, freq_shift=False, sample_rate=RATE)
        echo.play(source(4096))
        render("repeat-" + name, echo, 22, ((12, section, "frequency", 400),))

    # A Q8 step of more than three cells, then a different rate. Park the
    # cursor dry and pull 255 words at a time to split stereo frames.
    filters = (synthio.Biquad(Mode.LOW_PASS, 2800, 0.75),
               synthio.Biquad(Mode.LOW_SHELF, 100, 0.75, A=1.5))
    for name, chain in (("fast", None), ("filtered", filters)):
        echo = audiodelays.Echo(max_delay_ms=31, delay_ms=8.25, decay=0.75,
                                filter=chain, mix=1, freq_shift=True, sample_rate=RATE,
                                channel_count=2, buffer_size=510)
        echo.play(source(1537, 2, 31000))
        render("shift-" + name, echo, 28, ((4, echo, "mix", 0.0),
                                          (6, echo, "mix", 1.0),
                                          (8, echo, "delay_ms", 5.5)))

    for code, bits, signed in (("b", 8, True), ("B", 8, False), ("H", 16, False)):
        words = array(code, ((i * 73) % (1 << bits) - (128 if signed else 0)
                             for i in range(901)))
        echo = audiodelays.Echo(max_delay_ms=16, delay_ms=8, decay=0.75,
                                mix=0.75, freq_shift=False, sample_rate=RATE,
                                bits_per_sample=bits, samples_signed=signed)
        echo.play(audiocore.RawSample(words, sample_rate=RATE))
        render("format-" + code, echo, 8)

    # Half a frame splits the return between two cells. Read through
    # multiple wraps, including the stereo tail after the input ends.
    delay = audiospace.FeedbackDelay(sample_rate=RATE, channel_count=2, max_delay_ms=10,
                                     delay_frames=317.5, feedback=0.75, cross_feed=0.5,
                                     damping_hz=4000, mix=2.0)
    delay.play(source(777, 2))
    render("delay-wrap", delay, 24)


def rooms():
    # Just below and above the first nonzero Q15 damp coefficient. When
    # damp1 is zero, damp2 is -32768 in the C bank, +32768 in filtered Python.
    for name, damp in (("zero", 0.0), ("tiny", 1 / 16384), ("small", 1 / 8192)):
        for path, pre in (("bare", None),
                          ("unity", synthio.Biquad(Mode.PEAKING_EQ, 1000, 1, A=1))):
            node = audiofreeverb.Freeverb(sample_rate=RATE, roomsize=0.75,
                                          damp=damp, mix=1, pre_filter=pre)
            node.play(audiocore.RawSample(array("h", [16000]), sample_rate=RATE))
            render("room-" + name + "-" + path, node, 16)

    # Switch paths with both banks ringing, then listen through another lap.
    pre = synthio.Biquad(Mode.LOW_SHELF, 120, 0.75, A=1.5)
    post = synthio.Biquad(Mode.HIGH_PASS, 500, 1.0)
    node = audiofreeverb.Freeverb(sample_rate=RATE, channel_count=2, buffer_size=1024,
                                  roomsize=0.75, damp=0.5, mix=1, pre_filter=pre)
    node.play(source(733, 2))
    render("room-stereo", node, 24, ((3, node, "post_filter", post),
                                     (8, post, "frequency", 40),
                                     (10, node, "pre_filter", None),
                                     (12, node, "post_filter", None),
                                     (16, node, "pre_filter", pre)))

    # Drive both modulated all-passes through multiple line wraps.
    tank = audiospace.Tank(sample_rate=RATE, channel_count=2, mod_depth_ms=1.25,
                           mod_rate_hz=1.5, decay=0.75, mix=2.0)
    tank.play(source(777, 2))
    render("tank-wrap", tank, 96)


cascades()
repeats()
rooms()
