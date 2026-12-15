# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Render one cycle of a sine at half level."""

from array import array
import audiocore
import audiovoices

osc = audiovoices.Oscillator(sample_rate=8000, channel_count=1, buffer_size=16,
                             frequency=1000, waveform=audiovoices.SINE, level=0.5)
samples = array("h", bytes(audiocore.get_buffer(osc)[1]))
print([round(value / 32768, 3) for value in samples])
