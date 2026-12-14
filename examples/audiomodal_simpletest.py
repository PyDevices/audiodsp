# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Strike a bank of resonators like a bell and save it as a WAV file.

An audiovoices Bank rings at the frequencies you give it, each fading at its
own rate. The program strikes it once with a single click and lets it ring
into silence, writing the sound to a WAV file: a bell-like tone whose high
partials die away before the low ones.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audiomodal_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import array
import struct

import audiocore
import audiovoices

# Change these to match your setup.
FILENAME = "bell.wav"
SAMPLE_RATE = 22050
SECONDS = 3
# Each mode is (frequency in Hz, seconds to fade by 60 dB, gain).
MODES = ((440, 2.5, 0.5), (1096, 1.5, 0.3), (1840, 0.8, 0.2), (2650, 0.4, 0.15))

# A mono bank holding the modes.
bank = audiovoices.Bank(modes=len(MODES), sample_rate=SAMPLE_RATE, channel_count=1)
bank.set_modes(MODES)

# The stick: one block of silence with a single click at its start.
click = array.array("h", [0] * audiovoices.FRAMES)
click[0] = 12000
bank.play(audiocore.RawSample(click, sample_rate=SAMPLE_RATE))

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Strike once: after the first block, let go of the click so it does not
# repeat, and the bank rings on by itself.
size = 0
while size < SECONDS * SAMPLE_RATE * 2:
    status, block = audiocore.get_buffer(bank)
    size += out.write(block)
    bank.stop()

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
