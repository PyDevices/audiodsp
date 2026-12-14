# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Put a short note through a plate reverb and save it as a WAV file.

An audiospace Tank is a plate reverberator. The program plays one short
synthio note into it and keeps listening after the note ends, writing the
result to a WAV file: a quick pluck followed by a smooth tail that fades
away over a couple of seconds.

Needs: audiodsp, built into MicroPython or installed on CPython with
pip install omnipython-audiodsp. CircuitPython has these modules built in.

Run it:

    micropython audioverb_simpletest.py

Tested on: the unix port of MicroPython 1.30 preview, the unix port of
CircuitPython 11 alpha and CPython 3.12 on Linux, which write identical WAV
files.
"""

import struct

import audiocore
import audiospace
import synthio

# Change these to match your setup.
FILENAME = "plate.wav"
SAMPLE_RATE = 22050
SECONDS = 3
NOTE = 64  # MIDI note number: E
DECAY = 0.8  # 0.0 to 0.999; higher rings longer

# A synthesizer whose notes die away quickly, like a pluck.
envelope = synthio.Envelope(attack_time=0.002, decay_time=0.15, sustain_level=0, release_time=0.05)
synth = synthio.Synthesizer(sample_rate=SAMPLE_RATE, envelope=envelope)

# A mono plate that takes the synthesizer as its input.
plate = audiospace.Tank(sample_rate=SAMPLE_RATE, channel_count=1, decay=DECAY, damping_hz=5000, mix=0.5)
plate.play(synth)

# Write the WAV header now; the data size is filled in at the end.
out = open(FILENAME, "wb")
out.write(b"RIFF\0\0\0\0WAVEfmt ")
out.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16))
out.write(b"data\0\0\0\0")

# Play the note once and let the plate ring on after it.
synth.press(NOTE)
size = 0
while size < SECONDS * SAMPLE_RATE * 2:
    status, block = audiocore.get_buffer(plate)
    size += out.write(block)

# Go back and fill in the two sizes.
out.seek(4)
out.write(struct.pack("<I", 36 + size))
out.seek(40)
out.write(struct.pack("<I", size))
out.close()
print("Wrote %d samples to %s" % (size // 2, FILENAME))
