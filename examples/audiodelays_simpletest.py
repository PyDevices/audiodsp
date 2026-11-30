# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Echo a plucked note and save it as a WAV file.

An audiodelays Echo repeats a synthio pluck every 300 ms, and each
repeat feeds half of itself into the next. The program writes the result
to a WAV file you can open in any audio player; you should hear the note
and a trail of copies that fade away.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audiodelays_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux. MicroPython and CPython write
identical WAV files.
"""

import struct

import audiocore
import audiodelays
import synthio

# Change these to match your setup.
FILENAME = "echo.wav"
NOTE = 64  # MIDI note number: E above middle C
SAMPLE_RATE = 22050
SECONDS = 3
DELAY_MS = 300  # time between repeats
DECAY = 0.5  # how loud each repeat is next to the one before, 0.0 to 1.0

# A synthesizer whose notes are short plucks that die away on their own.
envelope = synthio.Envelope(attack_time=0.005, decay_time=0.3, sustain_level=0.0, attack_level=0.5)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)

# An echo that takes the synthesizer as its input.
effect = audiodelays.Echo(max_delay_ms=500, delay_ms=DELAY_MS, decay=DECAY, mix=0.5,
                          sample_rate=SAMPLE_RATE)
effect.play(synth)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Pluck one note and pull the result a block at a time.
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
