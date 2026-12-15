# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Measure the first reflections of a single click."""

from array import array
import audiocore
import audiofreeverb

verb = audiofreeverb.Freeverb(sample_rate=8000, mix=1.0, buffer_size=512)
verb.play(audiocore.RawSample(array("h", [16000] + [0] * 1535), sample_rate=8000))
for block in range(6):
    samples = array("h", bytes(audiocore.get_buffer(verb)[1]))
    print(block, min(samples), max(samples), sum(abs(x) for x in samples))
