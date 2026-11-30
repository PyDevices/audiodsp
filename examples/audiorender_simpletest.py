# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Render a short tune offline with audiorender and save it as a WAV file.

audiorender turns a composition (a tempo map, tracks and their notes) into
a mixed stereo master, a block at a time, through any voice that takes note
events and hands back frames. The program describes a one-track arpeggio,
plays it on a synthio synthesizer, prints the level report and writes the
master to a WAV file. Success is a report with no clipping and a WAV of
eight rising and falling notes.

Needs: CPython with pip install "omnipython-audiodsp[render]", which brings
numpy. audiorender is a desktop library and does not run on MicroPython or
CircuitPython.

Run it:

    python audiorender_simpletest.py

Tested on: CPython 3.12 on Linux.
"""

import audiorender
import synthio

# Change these to match your setup.
FILENAME = "arpeggio.wav"
BPM = 120
PITCHES = (60, 64, 67, 72, 67, 64, 60, 55)  # MIDI note numbers, one a beat


# The composition: a single track and the few functions a render asks for.
class Arpeggio:
    TITLE = "Arpeggio"
    SAMPLE_RATE = 22050
    MASTER_GAIN_DB = -6.0
    TEMPO_MAP = [(0, BPM)]
    TOTAL_BEATS = len(PITCHES)
    SONG_SECONDS = TOTAL_BEATS * 60 / BPM
    RENDER_SECONDS = SONG_SECONDS + 1  # one more second for the last note's tail
    SECTIONS = [("tune", 0, TOTAL_BEATS)]
    notes = [(beat, 0.5, pitch, 1.0) for beat, pitch in enumerate(PITCHES)]
    TRACKS = [
        {"name": "lead", "script": "lead.py", "pan": 0.0, "notes": notes, "macros": {}, "macro_env": {}}
    ]

    beats_to_seconds = staticmethod(lambda beat: beat * 60 / BPM)
    macro_value = staticmethod(lambda track, index, beat: 0.5)
    track_gain = staticmethod(lambda track, beat: 1.0)
    active_track_count = staticmethod(lambda beat: 1)


# A voice is anything that takes note events and hands out stereo frames.
class SynthVoice(audiorender.Puller):
    def __init__(self, track, clock):
        envelope = synthio.Envelope(attack_time=0.01, release_time=0.2)
        self.synth = synthio.Synthesizer(
            sample_rate=Arpeggio.SAMPLE_RATE, channel_count=2, envelope=envelope
        )
        audiorender.Puller.__init__(self, self.synth)

    def deliver(self, event, sample_position):
        _position, kind, pitch, _value = event
        if kind == audiorender.NOTE_ON:
            self.synth.press(pitch)
        elif kind == audiorender.NOTE_OFF:
            self.synth.release(pitch)


# Render every track, print the level report and write the master.
master = audiorender.render(Arpeggio, SynthVoice, out=print)
usable = audiorender.report(master)
audiorender.write_wav(FILENAME, master.data, master.sample_rate)
print("Wrote %d frames to %s; usable: %s" % (len(master.data), FILENAME, usable))
