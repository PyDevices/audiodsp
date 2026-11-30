# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Add reverb to a plucked note and save it as a WAV file.

An audiofreeverb Freeverb puts a synthio pluck in a large room. The
program writes the result to a WAV file you can open in any audio player;
the note should stop quickly while the room keeps ringing for a couple
of seconds.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audiofreeverb_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import struct

import audiocore
import audiofreeverb
import synthio

# Change these to match your setup.
FILENAME = "reverb.wav"
NOTE = 60  # MIDI note number: middle C
SAMPLE_RATE = 22050
SECONDS = 3
ROOMSIZE = 0.85  # 0 to 1; larger rings longer
DAMP = 0.4  # 0 to 1; higher loses treble faster

# A synthesizer whose notes are short plucks that die away on their own.
envelope = synthio.Envelope(attack_time=0.005, decay_time=0.3, sustain_level=0.0, attack_level=0.5)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)

# A reverb that takes the synthesizer as its input.
effect = audiofreeverb.Freeverb(roomsize=ROOMSIZE, damp=DAMP, mix=0.4,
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
