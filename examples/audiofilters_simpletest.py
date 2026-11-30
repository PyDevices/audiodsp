# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run a chord through a sweeping phaser and save it as a WAV file.

An audiofilters Phaser mixes a synthio chord with a copy passed through a
chain of all-pass stages, which carves moving notches in its sound. A
synthio LFO sweeps the stages' frequency, so the chord swirls. The program
writes the result to a WAV file you can open in any audio player.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audiofilters_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import struct

import audiocore
import audiofilters
import synthio

# Change these to match your setup.
FILENAME = "phaser.wav"
NOTES = (48, 55, 64)  # MIDI note numbers: C, G and E
SAMPLE_RATE = 22050
SECONDS = 4
RATE = 0.5  # sweeps a second
STAGES = 6  # more stages make more notches

# A quiet synthesizer, so the phaser's feedback has room.
envelope = synthio.Envelope(attack_level=0.3, sustain_level=0.3)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)

# A phaser whose frequency an LFO sweeps between 200 and 1800 Hz.
sweep = synthio.LFO(rate=RATE, scale=800.0, offset=1000.0)
effect = audiofilters.Phaser(frequency=sweep, feedback=0.6, mix=0.5, stages=STAGES,
                             sample_rate=SAMPLE_RATE)
effect.play(synth)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Hold the chord and pull the result a block at a time.
synth.press(NOTES)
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
