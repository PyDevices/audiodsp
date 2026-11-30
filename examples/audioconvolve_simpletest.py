# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Put a plucked note in a synthesized room and save it as a WAV file.

An audioconvolve Convolver makes a room from decaying noise, then
convolves a synthio pluck with it, so the note rings on after it has
stopped. The program prints the room's length and the delay the convolver
adds, then writes a WAV file; the note should fade out over about a second.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audioconvolve_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview and CPython 3.12 on
Linux, which write identical WAV files.
"""

import struct

import audioconvolve
import audiocore
import synthio

# Change these to match your setup.
FILENAME = "convolve.wav"
NOTE = 60  # MIDI note number: middle C
SAMPLE_RATE = 22050
SECONDS = 2
DECAY = 1.2  # seconds the room takes to fall by 60 dB

# A synthesizer whose notes are short plucks that die away on their own.
envelope = synthio.Envelope(attack_time=0.005, decay_time=0.3, sustain_level=0.0, attack_level=0.5)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)

# A convolver with room for the whole impulse, and a dark, soft-edged room.
effect = audioconvolve.Convolver(sample_rate=SAMPLE_RATE, channel_count=1,
                                 max_taps=int(DECAY * SAMPLE_RATE), mix=0.5)
effect.synthesize(decay=DECAY, damping_hz=3000, diffusion_ms=20)
effect.play(synth)
print("Room of %d frames, %d frames of delay" % (effect.taps, effect.latency))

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
