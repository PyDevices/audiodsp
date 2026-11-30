# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Make a tone in memory, save it as a WAV file and read it back.

An audiocore RawSample plays a sine wave held in an array, and
audiocore.get_buffer pulls its audio out by hand, which is how any
audiodsp source or effect is read without a speaker. The program saves
the tone as a WAV file, opens it again as an audiocore WaveFile and
checks the audio that comes back is the audio that went in.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has this module built in.

Run it:

    micropython audiocore_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import math
import struct
from array import array

import audiocore

# Change these to match your setup.
FILENAME = "tone.wav"
FREQUENCY = 441  # Hz; a whole number of cycles fits in the table
SAMPLE_RATE = 22050
SECONDS = 1
AMPLITUDE = 16000  # out of 32767

# Fill an array with the sine and wrap it in a RawSample.
frames = SECONDS * SAMPLE_RATE
tone = array("h", [int(AMPLITUDE * math.sin(2 * math.pi * FREQUENCY * i / SAMPLE_RATE))
                   for i in range(frames)])
sample = audiocore.RawSample(tone, sample_rate=SAMPLE_RATE)

# A single-buffer sample hands out all of its audio in one block.
status, block = audiocore.get_buffer(sample)
written = bytes(block)
with open(FILENAME, "wb") as out:
    out.write(b"RIFF" + struct.pack("<I", 36 + len(written)) + b"WAVEfmt ")
    out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
    out.write(b"data" + struct.pack("<I", len(written)) + written)

# Open the file and rewind it to its first block, as a player would.
wave = audiocore.WaveFile(FILENAME)
audiocore.reset_buffer(wave)
rate = wave.sample_rate

# Stream it back a block at a time until it reports its last block.
back = b""
status = 1
while status == 1:
    status, block = audiocore.get_buffer(wave)
    back += bytes(block)
wave.deinit()
print("%s: %d Hz, %d frames, same as written: %s"
      % (FILENAME, rate, len(back) // 2, back == written))
