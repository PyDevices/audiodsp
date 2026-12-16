# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Smooth a click with a low-pass filter.

A click starts with one loud sample followed by silence. The printed
samples show how the filter spreads that peak over several frames.

Needs: a MicroPython or CircuitPython build with audiodsp, or CPython
with omnipython-audiodsp installed.

Run it:

    micropython audiotone_simpletest.py

Tested on: Unix MicroPython 1.30.0-preview, Unix CircuitPython 11.0.0
and CPython 3.12.3 on Linux with omnipython-audiodsp 0.6.21rc7.
"""

import struct
from array import array

import audiocore
import audiotone

# Change these to match your setup.
CUTOFF = 1000  # Hz

# Put a single click at the start of a silent block.
samples = array("h", [16000] + [0] * 255)
click = audiocore.RawSample(samples, sample_rate=48000)

# Read the first eight samples after processing the click.
effect = audiotone.Biquad(
    mode=audiotone.LOW_PASS, frequency=CUTOFF, sample_rate=48000, channel_count=1
)
effect.play(click)
status, block = audiocore.get_buffer(effect)
print(struct.unpack_from("<8h", block))
