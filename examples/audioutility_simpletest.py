# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Send the same sound to two destinations.

A splitter lets two readers share a single oscillator. The program
prints True when both readers get the same first block of sound.

Needs: a MicroPython or CircuitPython build with audiodsp, or CPython
with omnipython-audiodsp installed.

Run it:

    micropython audioutility_simpletest.py

Tested on: Unix MicroPython 1.30.0-preview, Unix CircuitPython 11.0.0
and CPython 3.12.3 on Linux with omnipython-audiodsp 0.6.21rc7.
"""

import audiocore
import audioutility
import audiovoices

# Give each reader its own tap on the oscillator.
tone = audiovoices.Oscillator(frequency=440)
splitter = audioutility.Splitter(tone)
status, first = audiocore.get_buffer(splitter.tap(0))
status, second = audiocore.get_buffer(splitter.tap(1))
print("Matching audio:", any(first) and bytes(first) == bytes(second))
