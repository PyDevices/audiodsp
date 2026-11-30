# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Speed a tone up an octave and save it as a WAV file.

An audiospeed SpeedChanger plays its source faster or slower, which moves
the pitch with it. The program holds one synthio note through it, switches
the rate from 1.0 to 2.0 halfway, and writes the result to a WAV file: a
steady tone that jumps up an octave.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audiospeed_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import struct

import audiocore
import audiospeed
import synthio

# Change these to match your setup.
FILENAME = "octave.wav"
SAMPLE_RATE = 22050
SECONDS = 2
NOTE = 57  # MIDI note number: the A below middle C, 220 Hz
RATES = (1.0, 2.0)  # one second at each speed

# A synthesizer holding one note, played through the speed changer.
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE)
synth.press(NOTE)
changer = audiospeed.SpeedChanger(synth)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Play a second at each rate.
size = 0
for second, rate in enumerate(RATES):
    changer.rate = rate
    while size < (second + 1) * SAMPLE_RATE * 2:
        status, block = audiocore.get_buffer(changer)
        size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
