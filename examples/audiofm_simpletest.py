# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play a chord on a two-operator FM patch and save it as a WAV file.

An audiovoices Patch starts as a single sine. The program turns on a second
operator that modulates the first, gives both a decaying envelope, plays
a chord on an audiovoices Synth and writes it to a WAV file. You should hear
a bright, electric-piano-like attack that mellows as it fades.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audiofm_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview and CPython 3.12 on
Linux, which write identical WAV files.
"""

import struct

import audiocore
import audiovoices

# Change these to match your setup.
FILENAME = "fm.wav"
NOTES = (60, 64, 67)  # MIDI note numbers: C, E and G
SAMPLE_RATE = 22050
SECONDS = 3
BRIGHTNESS = 80  # operator 2's level, 0 to 99; higher is brighter

# In algorithm 1, operator 2 modulates operator 1, which is heard.
patch = audiovoices.Patch()
patch.name = "SIMPLE EP"
patch.algorithm = 1
carrier, modulator = patch.operators[0], patch.operators[1]
carrier.rates, carrier.levels = (96, 25, 25, 67), (99, 75, 0, 0)
modulator.rates, modulator.levels = (99, 40, 25, 67), (99, 50, 0, 0)
modulator.level = BRIGHTNESS
print("Patch %s, %d bytes packed" % (patch.name, len(patch.pack())))

# A synth that plays the patch.
synth = audiovoices.Synth(sample_rate=SAMPLE_RATE, patch=patch)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Strike the chord and pull the audio a block at a time.
for note in NOTES:
    synth.press(note)
size = 0
while size < SECONDS * SAMPLE_RATE * 2:
    status, block = audiocore.get_buffer(synth)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
