# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Build a one-voice synth patch as a graph and save a note as a WAV.

An audiograph Graph wires a sawtooth oscillator, a ladder filter, an
envelope and an amplifier together, then renders the whole patch in one
call per block. The envelope opens the filter and the amplifier together,
so the note starts bright and dulls as it fades. The program holds the
key for a second, lets it go, and writes the result to a WAV file.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp.

Run it:

    micropython audiograph_simpletest.py

Tested on: the unix ports of MicroPython 1.30 preview and CircuitPython
11.0 alpha, and CPython 3.12 on Linux, which write identical WAV files.
"""

import struct

import audiograph as ag

# Change these to match your setup.
FILENAME = "graph.wav"
FREQUENCY = 110.0  # Hz, the A two octaves below concert A
SAMPLE_RATE = 22050
FRAMES = 128  # frames in each block
HOLD_BLOCKS = SAMPLE_RATE // FRAMES  # a second with the key down
RELEASE_BLOCKS = SAMPLE_RATE // FRAMES  # and a second after it lets go

# One buffer per wire, then the nodes in the order they run.
g = ag.Graph(sample_rate=SAMPLE_RATE, frames=FRAMES, channel_count=1)
gate, env, saw, vcf, vca = (g.buffer() for _ in range(5))
key = g.add(ag.CONST, 0, (), gate)
envelope = g.add(ag.ENV, 0, (gate,), env)
g.set(envelope, ag.ENV_DECAY, 0.6)
g.set(envelope, ag.ENV_SUSTAIN, 0.3)
osc = g.add(ag.OSC, 0, (None, None, None, None), saw)
g.set(osc, ag.OSC_FREQUENCY, FREQUENCY)
g.set(osc, ag.OSC_WAVEFORM, 1)  # a sawtooth
ladder = g.add(ag.LADDER, 0, (saw, env), vcf)
g.set(ladder, ag.LADDER_CUTOFF_HZ, 300.0)
g.add(ag.VCA, 0, (vcf, env, None), vca)
g.add(ag.OUT, ag.ALWAYS, (vca,), None)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Press the key, render, then release it and render the tail.
pcm = bytearray(FRAMES * 2)
g.set(key, 0, ag.UNIT)
for block in range(HOLD_BLOCKS + RELEASE_BLOCKS):
    if block == HOLD_BLOCKS:
        g.set(key, 0, 0)
    g.run(pcm, 0)
    out.write(pcm)
size = (HOLD_BLOCKS + RELEASE_BLOCKS) * len(pcm)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
