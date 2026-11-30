# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Compress a tone that drops from loud to quiet and save it as a WAV.

An audiodynamics Dynamics compressor turns down whatever rises above its
threshold. The program plays it a tone that is loud for a second and
quiet for the next, prints the gain the compressor applies every
half second, and writes the result to a WAV file. Expect a gain of about
-13 dB while the tone is loud, and close to 0 dB once it is quiet.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audiodynamics_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import math
import struct
from array import array

import audiocore
import audiodynamics

# Change these to match your setup.
FILENAME = "compressed.wav"
SAMPLE_RATE = 22050
SECONDS = 2
LOUD, QUIET = 30000, 3000  # the tone's two levels, out of 32767
THRESHOLD_DB = -20  # the level above which the compressor turns down
RATIO = 4  # 4 dB in above the threshold gives 1 dB out

# A 441 Hz tone, a second loud, then quiet for longer than the program reads.
tone = array("h", bytes(6 * SAMPLE_RATE))
for i in range(len(tone)):
    tone[i] = int((LOUD if i < SAMPLE_RATE else QUIET) * math.sin(2 * math.pi * i / 50))
source = audiocore.RawSample(tone, sample_rate=SAMPLE_RATE)

# A mono compressor that takes the tone as its input.
effect = audiodynamics.Dynamics(audiodynamics.DYN_COMPRESS, sample_rate=SAMPLE_RATE,
                                channel_count=1, threshold_db=THRESHOLD_DB, ratio=RATIO)
effect.play(source)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Pull two seconds of the compressed tone, and print the gain the compressor
# is applying every half second (a half second is SAMPLE_RATE bytes).
size = 0
report = SAMPLE_RATE
while size < SECONDS * SAMPLE_RATE * 2:
    status, block = audiocore.get_buffer(effect)
    size += out.write(block)
    if size >= report:
        print("%.1f s: gain %.1f dB" % (size / (SAMPLE_RATE * 2), effect.gain_reduction_db()))
        report += SAMPLE_RATE

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
