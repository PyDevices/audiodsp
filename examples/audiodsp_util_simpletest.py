# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Round a filter setting to the float a board holds, then use it.

A desktop's float has double precision and a board's has single, so a
setting worked out in Python differs slightly between them, and so does
the audio a node makes from it. audiodsp_util.float32 rounds the setting
to the number a board holds. The program prints the setting before and
after, and the coefficients a filter makes from it, which match on every
interpreter.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. The pip package includes audiodsp_util;
for MicroPython, put the repository's lib/audiodsp_util folder on the
module path, as the second command below does.

Run it:

    python audiodsp_util_simpletest.py
    MICROPYPATH=.frozen:../lib micropython audiodsp_util_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview and CPython 3.12 on
Linux, which print the same lines.
"""

import audiobiquad
from audiodsp_util import float32, float32_bits

# Change these to match your setup.
SEMITONES = 7  # how far above 440 Hz to put the filter's corner

# Work the corner out in Python, then round it as a board would hold it.
corner = 440 * 2 ** (SEMITONES / 12)
held = float32(corner)
print("worked out: %.12f" % corner)
print("as a board holds it: %.12f (bits %s)" % (held, float32_bits(held)))
print("already single precision here:", held == corner)

# Give the rounded corner to a filter and print its coefficients' bits.
lowpass = audiobiquad.Biquad(mode=audiobiquad.LOW_PASS, frequency=held, sample_rate=48000)
print("coefficients:", " ".join(float32_bits(c) for c in lowpass.coefficients))
