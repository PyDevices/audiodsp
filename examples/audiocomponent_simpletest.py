# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Read a synthesizer's audio format through a component.

Wrap a synthesizer so a host can read its settings like those of any
other instrument. The program prints 22050 Hz and one channel.

Needs: MicroPython or CircuitPython with synthio built in and audiocomponent on
the import path, or CPython with omnipython-audiodsp installed.

Run it:

    micropython audiocomponent_simpletest.py

Tested on: Unix MicroPython 1.30.0-preview, Unix CircuitPython 11.0.0
and CPython 3.12.3 on Linux with omnipython-audiodsp 0.6.21rc7.
"""

import audiocomponent
import synthio

# Change these to match your setup.
SAMPLE_RATE = 22050  # Hz

# The component borrows the synthesizer and reports its output format.
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, channel_count=1)
instrument = audiocomponent.Component(synth)
print("Sample rate %d Hz, channels %d" % (instrument.sample_rate, instrument.channel_count))

# Release the wrapper before releasing the synthesizer it borrowed.
instrument.deinit()
synth.deinit()
