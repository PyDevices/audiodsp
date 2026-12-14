# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Send a pluck round a darkening feedback delay and save it as a WAV.

An audiospace FeedbackDelay repeats a synthio pluck every 250 ms. A
low-pass inside its loop takes a little more treble off each pass, so
the repeats sound duller as they fade, as a tape echo's do. The program
writes the result to a WAV file you can open in any audio player.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audioecho_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import struct

import audiocore
import audiospace
import synthio

# Change these to match your setup.
FILENAME = "feedback_delay.wav"
NOTE = 67  # MIDI note number: G above middle C
SAMPLE_RATE = 22050
SECONDS = 3
DELAY_MS = 250  # time between repeats
FEEDBACK = 0.6  # how much of each repeat comes round again, 0.0 to 0.99
DAMPING_HZ = 2000  # the low-pass in the loop; lower is darker

# A synthesizer whose notes are short plucks that die away on their own.
envelope = synthio.Envelope(attack_time=0.005, decay_time=0.3, sustain_level=0.0, attack_level=0.5)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)

# A mono feedback delay that takes the synthesizer as its input.
effect = audiospace.FeedbackDelay(sample_rate=SAMPLE_RATE, channel_count=1,
                                 max_delay_ms=500, delay_ms=DELAY_MS,
                                 feedback=FEEDBACK, mix=0.8, damping_hz=DAMPING_HZ)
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
