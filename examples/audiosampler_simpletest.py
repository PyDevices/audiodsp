# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Play a recorded wave as a chord and save it as a WAV file.

An audiosampler Sampler plays a buffer of samples at any pitch, loops it
while the note is held and shapes it with an envelope. The program uses one
cycle of a sawtooth as its recording, plays it at three pitches on three
voices, and releases them near the end. The WAV file it writes holds a major
chord that swells in and fades out.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audiosampler_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import array
import struct

import audiocore
import audiosampler

# Change these to match your setup.
FILENAME = "sampler.wav"
SAMPLE_RATE = 22050
SECONDS = 2
PERIOD = 100  # samples in the recording: one cycle, about 220 Hz at pitch 1
PITCHES = (1.0, 2 ** (4 / 12), 2 ** (7 / 12))  # a root, a major third and a fifth

# The recording: one cycle of a rising sawtooth, as signed 16-bit samples.
saw = array.array("h", [(i * 16000 // PERIOD) - 8000 for i in range(PERIOD)])

# A mono sampler, with each voice looping the whole recording at its own pitch.
sampler = audiosampler.Sampler(voice_count=len(PITCHES), channel_count=1, sample_rate=SAMPLE_RATE)
for voice, pitch in zip(sampler.voice, PITCHES):
    voice.play(saw, pitch=pitch, loop_mode=audiosampler.LOOP_FOREVER, attack=0.2, release=0.4)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Hold the chord, then release every voice for the last half second.
size = 0
held = True
while size < SECONDS * SAMPLE_RATE * 2:
    if held and size >= (SECONDS - 0.5) * SAMPLE_RATE * 2:
        for voice in sampler.voice:
            voice.release()
        held = False
    status, block = audiocore.get_buffer(sampler)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
