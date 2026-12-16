# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play middle C and check the first block of sound.

Press a MIDI note and read its samples without a speaker.
The program prints True if the block contains sound.

Needs: a MicroPython or CircuitPython build with audiodsp, or CPython
with omnipython-audiodsp installed.

Run it:

    micropython synthio_simpletest.py

Tested on: Unix MicroPython 1.30.0-preview, Unix CircuitPython 11.0.0
and CPython 3.12.3 on Linux with omnipython-audiodsp 0.6.21rc7.
"""

import audiocore
import synthio

# Change these to match your setup.
NOTE = 60  # MIDI note number, 0 to 127

# Read one block while the note is held.
synth = synthio.Synthesizer()
synth.press(NOTE)
status, block = audiocore.get_buffer(synth)
print("Note produced sound:", any(block))
synth.release(NOTE)
