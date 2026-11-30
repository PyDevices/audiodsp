# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Mix two tones into stereo and save them as a WAV file.

An audiomixer Mixer plays looping sine waves on two voices, one panned
left and one right, starting the second halfway through. The program writes
the stereo mix to a WAV file: a low tone in the left ear from the start,
then a higher one in the right.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audiomixer_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import array
import math
import struct

import audiocore
import audiomixer

# Change these to match your setup.
FILENAME = "mix.wav"
SAMPLE_RATE = 22050
SECONDS = 2
PERIODS = (100, 67)  # samples in one cycle of each tone: about 220 and 330 Hz


# One cycle of a stereo sine, looped by the mixer to make a steady tone.
def tone(period):
    cycle = array.array("h", [0] * (period * 2))
    for i in range(period):
        cycle[2 * i] = cycle[2 * i + 1] = int(12000 * math.sin(2 * math.pi * i / period))
    return audiocore.RawSample(cycle, channel_count=2, sample_rate=SAMPLE_RATE)


# A stereo mixer with one voice for each tone, the first left and the second right.
mixer = audiomixer.Mixer(voice_count=2, channel_count=2, sample_rate=SAMPLE_RATE)
mixer.voice[0].panning = -1.0
mixer.voice[1].panning = 1.0
mixer.play(tone(PERIODS[0]), voice=0, loop=True)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 2, SAMPLE_RATE, SAMPLE_RATE * 4, 4, 16))
out.write(b"data\0\0\0\0")

# Pull the mix a block at a time, starting the second voice halfway.
size = 0
while size < SECONDS * SAMPLE_RATE * 4:
    if size >= SECONDS * SAMPLE_RATE * 2 and not mixer.voice[1].playing:
        mixer.play(tone(PERIODS[1]), voice=1, loop=True)
    status, block = audiocore.get_buffer(mixer)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d stereo frames to %s" % (size // 4, FILENAME))
