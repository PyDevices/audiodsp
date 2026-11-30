# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play a sawtooth with vibrato and save it as a WAV file.

An audiooscillator Oscillator makes a band-limited sawtooth, and a second,
slow sine oscillator wobbles its pitch through the pitch input, read every
sample. The program writes a few seconds to a WAV file you can open in any
audio player: a bright tone whose pitch swings gently up and down.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audiooscillator_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import struct

import audiocore
import audiooscillator

# Change these to match your setup.
FILENAME = "vibrato.wav"
SAMPLE_RATE = 22050
SECONDS = 3
FREQUENCY = 220  # Hz
VIBRATO_RATE = 5  # Hz
VIBRATO_DEPTH = 0.03  # octaves either way

# A slow sine that only steers the pitch; the sawtooth is what you hear.
wobble = audiooscillator.Oscillator(
    sample_rate=SAMPLE_RATE, frequency=VIBRATO_RATE, waveform=audiooscillator.SINE
)
saw = audiooscillator.Oscillator(
    sample_rate=SAMPLE_RATE, frequency=FREQUENCY, level=0.5, pitch=wobble, pitch_octaves=VIBRATO_DEPTH
)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Pull the sawtooth one block at a time.
size = 0
while size < SECONDS * SAMPLE_RATE * 2:
    status, block = audiocore.get_buffer(saw)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
