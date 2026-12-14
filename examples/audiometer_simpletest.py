# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Measure a tone's level and find the band it falls in.

An audioanalysis Meter splits audio into log-spaced bands and reports each
band's level in half-dB steps, plus the peak and the RMS. The program feeds
it a second of a 1 kHz sine at half scale and prints the loudest band's
edges and the levels in dB. Success is a band around 1 kHz, a peak near
-6 dB and an RMS about 3 dB below that.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython's build does not include
audioanalysis.

Run it:

    micropython audiometer_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview and CPython 3.12 on
Linux, which print the same lines.
"""

import math
import struct

import audioanalysis

# Change these to match your setup.
FREQUENCY = 1000  # Hz
AMPLITUDE = 16384  # half of full scale
SAMPLE_RATE = 48000
BANDS = 16
LOW_HZ = 35
HIGH_HZ = 20000

# Make one second of the sine as mono signed 16-bit samples.
step = 2 * math.pi * FREQUENCY / SAMPLE_RATE
samples = [int(AMPLITUDE * math.sin(step * i)) for i in range(SAMPLE_RATE)]
pcm = struct.pack("<%dh" % SAMPLE_RATE, *samples)

# Feed it to the meter and take the reading.
meter = audioanalysis.Meter(BANDS, low_hz=LOW_HZ, high_hz=HIGH_HZ)
meter.feed(pcm, SAMPLE_RATE, 1)
seq, levels, peak, rms = meter.levels()

# The bands are spaced evenly on a log scale, so work out the loudest one's edges.
loudest = max(range(BANDS), key=lambda band: levels[band])
ratio = (HIGH_HZ / LOW_HZ) ** (1 / BANDS)
low, high = LOW_HZ * ratio**loudest, LOW_HZ * ratio ** (loudest + 1)

# Each byte is a half-dB step above -100 dB.
print("%d analyses" % seq)
print("loudest band: %d, %.0f to %.0f Hz" % (loudest, low, high))
print("peak %.1f dB, rms %.1f dB" % (peak / 2 - 100, rms / 2 - 100))
meter.deinit()
