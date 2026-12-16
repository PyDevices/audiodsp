# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Measure the peak level of a square wave.

The wave alternates between half of full scale and its negative.
The meter should report a peak close to -6 dB.

Needs: a MicroPython or CircuitPython build with audiodsp, or CPython
with omnipython-audiodsp installed.

Run it:

    micropython audioanalysis_simpletest.py

Tested on: Unix MicroPython 1.30.0-preview, Unix CircuitPython 11.0.0
and CPython 3.12.3 on Linux with omnipython-audiodsp 0.6.21rc7.
"""

import struct

import audioanalysis

# Change these to match your setup.
AMPLITUDE = 16384  # 1 to 32767

# Repeat a pair of signed 16-bit samples long enough for a meter reading.
samples = struct.pack("<hh", AMPLITUDE, -AMPLITUDE) * 2048
meter = audioanalysis.Meter()
meter.feed(samples, 48000, 1)

# Each step on the meter is half a decibel above -100 dB.
sequence, levels, peak, rms = meter.levels()
print("Peak %.1f dB" % (peak / 2 - 100))
meter.deinit()
