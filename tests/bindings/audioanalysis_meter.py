# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Read band levels, peak and RMS for a 2 kHz tone."""

from array import array
import audioanalysis

meter = audioanalysis.Meter(4, low_hz=100, high_hz=4000)
meter.feed(array("h", [0, 16384, 0, -16384] * 128), 8000, 1)
seq, levels, peak, rms = meter.levels()
print(seq, list(levels), peak, rms)
