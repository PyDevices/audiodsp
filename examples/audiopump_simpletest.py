# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Run a synthesizer through the audio pump and save it as a WAV file.

The audiopump module pulls an audio graph in C, on a thread of its own where
the port has one, so the sound keeps its clock whatever Python is doing. On
a board it plays to the speaker; here it writes into a ring buffer that the
program drains to a WAV file. Success is a WAV holding a held chord, and a
digest of everything pulled that is the same on every interpreter.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython's build has no pump of its
own, because its audio output already pulls in C. On a board whose firmware
opens an audio output, spawn with sink=True to hear it.

Run it:

    micropython audiopump_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview and CPython 3.12 on
Linux, which write identical WAV files and print the same digest.
"""

import struct

import audiopump
import synthio

# Change these to match your setup.
FILENAME = "pumped.wav"
SAMPLE_RATE = 22050
BLOCKS = 200  # blocks of 256 frames: a little over two seconds
NOTES = (57, 61, 64)  # MIDI note numbers: A, C sharp and E

# A synthesizer holding a chord is the graph the pump pulls.
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE)
synth.press(NOTES)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Start the pump into a ring. Where there is no thread, service() pulls.
status = bytearray(audiopump.STATUS_BYTES)
audiopump.spawn(synth, BLOCKS, status, ring=bytearray(16384))

# Drain the ring until the pump has stopped and nothing is left in it.
# Ask whether it runs before draining, so a last block is never missed.
buffer = bytearray(4096)
size = 0
while True:
    running = audiopump.running()
    audiopump.service()
    count = audiopump.drain(buffer)
    size += out.write(memoryview(buffer)[:count])
    if count == 0 and not running:
        break
audiopump.shutdown()

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()

# The status block holds counters: blocks pulled, bytes and a digest of them.
blocks, total, digest = struct.unpack("<QQQ", status[:24])
print("Pumped %d blocks, %d bytes, digest %016x" % (blocks, total, digest))
print("Wrote %d samples to %s" % (size // 2, FILENAME))
