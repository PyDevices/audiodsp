# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Generate a sine wave and print its first eight samples.

An oscillator plays the A above middle C. The first few samples rise
from zero as the wave starts its first cycle.

Needs: a MicroPython or CircuitPython build with audiodsp, or CPython
with omnipython-audiodsp installed.

Run it:

    micropython audiovoices_simpletest.py

Tested on: Unix MicroPython 1.30.0-preview, Unix CircuitPython 11.0.0
and CPython 3.12.3 on Linux with omnipython-audiodsp 0.6.21rc7.
"""

import struct

import audiocore
import audiovoices

# Change these to match your setup.
FREQUENCY = 440  # Hz

# Read the start of the wave as signed 16-bit samples.
tone = audiovoices.Oscillator(frequency=FREQUENCY, waveform=audiovoices.SINE)
status, block = audiocore.get_buffer(tone)
print(struct.unpack_from("<8h", block))
