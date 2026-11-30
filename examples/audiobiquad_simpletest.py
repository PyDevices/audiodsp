# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Sweep a resonant low-pass across a chord and save it as a WAV file.

A synthio Synthesizer holds a chord and an audiobiquad Biquad low-pass,
its corner swept by a synthio LFO, turns it into a slow wah. The program
prints the filter's coefficients, then writes the result to a WAV file
you can open in any audio player; the chord should open and close twice.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audiobiquad_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import struct

import audiobiquad
import audiocore
import synthio

# Change these to match your setup.
FILENAME = "biquad.wav"
NOTES = (48, 55, 64)  # MIDI note numbers: C, G and E
SAMPLE_RATE = 22050
SECONDS = 4
Q = 4.0  # resonance, 0.05 to 60; higher rings more at the corner

# A quiet synthesizer, so the resonance has room, and a low-pass whose
# corner an LFO sweeps from 300 to 2700 Hz.
envelope = synthio.Envelope(attack_level=0.3, sustain_level=0.3)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)
sweep = synthio.LFO(rate=0.5, scale=1200.0, offset=1500.0)
lowpass = audiobiquad.Biquad(mode=audiobiquad.LOW_PASS, frequency=sweep, Q=Q,
                             sample_rate=SAMPLE_RATE, channel_count=1)
lowpass.play(synth)
print("b0 b1 b2 a1 a2 = %.4f %.4f %.4f %.4f %.4f" % lowpass.coefficients)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Hold the chord and pull the filtered audio a block at a time.
synth.press(NOTES)
size = 0
while size < SECONDS * SAMPLE_RATE * 2:
    status, block = audiocore.get_buffer(lowpass)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
