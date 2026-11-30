# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Distort a sine wave through a waveshaper and save it as a WAV file.

An audioshaper Waveshaper pushes audio through a transfer curve you give it
as data, oversampled so the harmonics it adds do not fold back as noise. The
program drives a quiet sine through a soft-clipping curve, harder each
second, and writes the result to a WAV file: a pure tone that grows buzzier
as its peaks flatten.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audioshaper_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import array
import struct

import audiocore
import audiooscillator
import audioshaper

# Change these to match your setup.
FILENAME = "shaped.wav"
SAMPLE_RATE = 22050
DRIVES = (1, 3, 9)  # one second at each drive
# The curve maps input from -1 to +1 onto output; it flattens at the ends.
CURVE = array.array("h", [-24000, -22000, -16000, 0, 16000, 22000, 24000])

# A quiet sine wave to shape.
sine = audiooscillator.Oscillator(
    sample_rate=SAMPLE_RATE, frequency=220, waveform=audiooscillator.SINE, level=0.3
)
shaper = audioshaper.Waveshaper(curve=CURVE, sample_rate=SAMPLE_RATE, channel_count=1)
shaper.play(sine)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Play a second at each drive, turning it up between them.
size = 0
for second, drive in enumerate(DRIVES):
    shaper.set(pre_gain=drive)
    while size < (second + 1) * SAMPLE_RATE * 2:
        status, block = audiocore.get_buffer(shaper)
        size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
