# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Add one echo to a click.

Delay a single loud sample by four frames. The first eight samples
should show a second, quieter click four frames after the first.

Needs: a MicroPython or CircuitPython build with audiodsp, or CPython
with omnipython-audiodsp installed.

Run it:

    micropython audiospace_simpletest.py

Tested on: Unix MicroPython 1.30.0-preview, Unix CircuitPython 11.0.0
and CPython 3.12.3 on Linux with omnipython-audiodsp 0.6.21rc7.
"""

import struct
from array import array

import audiocore
import audiospace

# Change these to match your setup.
DELAY = 4  # frames

# Put a single click at the start of a silent block.
samples = array("h", [16000] + [0] * 255)
click = audiocore.RawSample(samples, sample_rate=48000)

# Read the first eight samples after processing the click.
effect = audiospace.FeedbackDelay(
    delay_frames=DELAY, feedback=0.0, mix=0.5, sample_rate=48000, channel_count=1
)
effect.play(click)
status, block = audiocore.get_buffer(effect)
print(struct.unpack_from("<8h", block))
