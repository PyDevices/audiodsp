# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Switch what a player hears through a Port and save it as a WAV file.

An audioroute Port is a wire whose source can change while it plays. The
player pulls the port the whole time; halfway through, the program points
the port at a second oscillator, without touching the player. The WAV file
it writes holds a low sawtooth that changes to a higher square wave.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audioroute_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import struct

import audiocore
import audiooscillator
import audioroute

# Change these to match your setup.
FILENAME = "switch.wav"
SAMPLE_RATE = 22050
SECONDS = 2

# Two sources in the same format, and a port that starts on the first.
low = audiooscillator.Oscillator(sample_rate=SAMPLE_RATE, frequency=220, level=0.4)
high = audiooscillator.Oscillator(
    sample_rate=SAMPLE_RATE, frequency=330, waveform=audiooscillator.PULSE, level=0.4
)
port = audioroute.Port(low)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Pull the port, and point it at the second source halfway through.
size = 0
while size < SECONDS * SAMPLE_RATE * 2:
    if size >= SECONDS * SAMPLE_RATE and port.source is low:
        port.play(high)
    status, block = audiocore.get_buffer(port)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
