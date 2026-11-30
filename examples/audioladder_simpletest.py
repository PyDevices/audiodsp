# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Sweep a resonant ladder filter over a bass note and save it as a WAV.

An audioladder Ladder, the four-pole low-pass of classic analog synths,
filters a held synthio note. Its cutoff starts low, then glides up over
a second, so the note goes from a muffled hum to a bright, ringing
buzz. The program writes the result to a WAV file.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audioladder_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import struct

import audiocore
import audioladder
import synthio

# Change these to match your setup.
FILENAME = "ladder.wav"
NOTE = 36  # MIDI note number: two octaves below middle C
SAMPLE_RATE = 22050
SECONDS = 3
START_HZ = 150  # the cutoff at the start
END_HZ = 4000  # the cutoff the glide ends on
RESONANCE = 3.5  # 0.0 to 4.2; near 4 it rings at the cutoff

# A synthesizer at half level, so the resonance has room.
envelope = synthio.Envelope(attack_level=0.5, sustain_level=0.5)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)

# A mono ladder whose cutoff changes take a second to arrive. Passband
# compensation gives back the low end the resonance takes away.
effect = audioladder.Ladder(sample_rate=SAMPLE_RATE, channel_count=1,
                            cutoff_hz=START_HZ, resonance=RESONANCE,
                            passband_comp=1.0, ramp_ms=1000)
effect.play(synth)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Hold the note, and half a second in, start the glide up.
synth.press(NOTE)
size = 0
gliding = False
while size < SECONDS * SAMPLE_RATE * 2:
    if size >= SAMPLE_RATE and not gliding:
        effect.set(cutoff_hz=END_HZ)
        gliding = True
    status, block = audiocore.get_buffer(effect)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
