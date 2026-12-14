# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Ring-modulate a note with a sine and save it as a WAV file.

An audioutility Multiply multiplies a held synthio note by a sine wave,
sample by sample. The product holds the sum and difference of the two
frequencies, so a plain note turns into a metallic, bell-like clang. The
sine is a short table in an audiocore RawSample, which the node loops.
The program writes the result to a WAV file.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audiomath_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import math
import struct
from array import array

import audiocore
import audioutility
import synthio

# Change these to match your setup.
FILENAME = "ring.wav"
NOTE = 57  # MIDI note number: A below middle C
SAMPLE_RATE = 22050
SECONDS = 2
TABLE = 37  # frames in one cycle of the sine, so it plays at about 596 Hz

# A synthesizer to play the note.
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE)

# One cycle of a full-scale sine, to multiply by.
sine = array("h", [int(32767 * math.sin(2 * math.pi * i / TABLE)) for i in range(TABLE)])
modulator = audiocore.RawSample(sine, sample_rate=SAMPLE_RATE)

# A mono multiplier with the note as its source and the sine as its modulator.
effect = audioutility.Multiply(synth, modulator, sample_rate=SAMPLE_RATE, channel_count=1)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Hold the note and pull the product a block at a time.
synth.press(NOTE)
size = 0
while size < SECONDS * SAMPLE_RATE * 2:
    status, block = audiocore.get_buffer(effect)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
