# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Decode an MP3 file and save it as a WAV file.

An audiomp3 MP3Decoder reads an MP3 file as it plays and hands out 16-bit
samples, so it plays wherever any other audio source does. The program pulls
the whole file through it a block at a time, writes the samples to a WAV
file and prints the format and length, which should come within a few
hundredths of a second of what your audio player says about the MP3.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp, and an MP3 file named song.mp3. To make a
two-second one with ffmpeg: ffmpeg -f lavfi -i sine=440:duration=2 song.mp3

Run it:

    micropython audiomp3_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import struct

import audiocore
import audiomp3

# Change these to match your setup.
INPUT = "song.mp3"
FILENAME = "song.wav"

# Open the MP3; its rate and channel count come from the file.
decoder = audiomp3.MP3Decoder(INPUT)
rate, channels = decoder.sample_rate, decoder.channel_count

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * channels * 2, channels * 2, 16))
out.write(b"data\0\0\0\0")

# Pull blocks until the decoder says the last one has come.
size, status = 0, 1
while status == 1:
    status, block = audiocore.get_buffer(decoder)
    size += out.write(block)
decoder.deinit()

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
seconds = size / (rate * channels * 2)
print("%s: %d Hz, %s, %.2f seconds" % (INPUT, rate, ("mono", "stereo")[channels - 1], seconds))
print("Wrote %d frames to %s" % (size // (channels * 2), FILENAME))
