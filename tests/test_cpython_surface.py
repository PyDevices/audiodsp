# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Compare the wheel with the CircuitPython 11.0.0-beta.0 binding fixtures."""

from array import array
from contextlib import redirect_stdout
import io
from pathlib import Path
import runpy
import unittest
import wave

import audiocore
import audiodelays
import audiofilters
import audiofreeverb
import audiomixer
import audiomp3
import audiopump
import audiospeed
import audioutility
import synthio


TESTS = Path(__file__).resolve().parent
BINDINGS = TESTS / "bindings"


class WheelSurface(unittest.TestCase):
    def test_public_modules_and_classes(self):
        for name in ("modules", "classes"):
            with self.subTest(probe=name):
                output = io.StringIO()
                with redirect_stdout(output):
                    runpy.run_path(str(BINDINGS / f"{name}.py"))
                self.assertEqual(output.getvalue(), (BINDINGS / f"{name}.py.exp").read_text())

    def test_public_instance_fields(self):
        # A field assigned only by __init__ escapes the class probe.
        rows = (BINDINGS / "classes.py.exp").read_text().splitlines()
        expected = {name: fields for name, *fields in map(str.split, rows)}
        raw = audiocore.RawSample(array("h", [1, 2]), sample_rate=8000)
        stream = io.BytesIO()
        with wave.open(stream, "wb") as writer:
            writer.setparams((1, 2, 8000, 0, "NONE", ""))
            writer.writeframes(bytes(4))
        mixer = audiomixer.Mixer()
        with audiocore.WaveFile(stream) as wav, audiomp3.MP3Decoder(
                str(TESTS / "parity" / "fixtures" / "rewind.mp3")) as mp3:
            for node in (
                raw, wav, mp3, mixer, mixer.voice[0],
                audiodelays.Chorus(), audiodelays.Echo(), audiodelays.Flanger(),
                audiodelays.GranularPitchShift(), audiodelays.MultiTapDelay(),
                audiodelays.PitchShift(), audiofilters.Distortion(), audiofilters.Filter(),
                audiofilters.Phaser(), audiofreeverb.Freeverb(), audiospeed.Resampler(raw),
                audiospeed.SpeedChanger(raw), synthio.Biquad(synthio.FilterMode.LOW_PASS, 500),
                synthio.LFO(), synthio.Math(synthio.MathOperation.SUM, 1),
                synthio.MidiTrack(b"\x00\xff", 192), synthio.Note(440), synthio.Synthesizer(),
            ):
                cls = type(node)
                key = "audiocore.RawSample" if node is raw else f"{cls.__module__}.{cls.__name__}"
                with self.subTest(node=key):
                    self.assertEqual(sorted(n for n in dir(node) if not n.startswith("_")),
                                     expected[key])

    def test_voice_end_finishes_the_current_pass(self):
        mixer = audiomixer.Mixer(channel_count=1, buffer_size=16)
        voice = mixer.voice[0]
        with self.assertRaises(TypeError):
            type(voice)()
        voice.play(audiocore.RawSample(array("h", [1, 2]), sample_rate=8000), loop=True)
        voice.end()
        self.assertTrue(voice.playing)
        self.assertFalse(voice.loop)
        audiocore.get_buffer(mixer)
        self.assertFalse(voice.playing)

    def test_track_owns_its_synthesizer(self):
        with synthio.MidiTrack(b"\x00\x90\x3c\x40\x10\xff", 100) as track:
            self.assertNotIsInstance(track, synthio.Synthesizer)
            track.sample_rate = 1000
            audiocore.reset_buffer(track)
            self.assertEqual(len(audiocore.get_buffer(track)[1]), 160)
        with self.assertRaises(ValueError):
            audiocore.get_buffer(track)
        track.deinit()

    def test_unsigned_format_and_block_length_survive_routing(self):
        raw = audiocore.RawSample(array("H", range(32)), sample_rate=8000)
        port = audioutility.Port(raw)
        self.assertEqual(audiopump.info(port), (8000, 1, 16, 64, False, True))
        mixer = audiomixer.Mixer(channel_count=1, buffer_size=128, samples_signed=False)
        mixer.play(audiospeed.SpeedChanger(raw))
        self.assertEqual(audiopump.info(mixer), (8000, 1, 16, 128, False, False))
        self.assertEqual(audiocore.get_buffer(mixer)[1].format, "H")
        with self.assertRaises(ValueError):
            audiomixer.Mixer(channel_count=1).play(raw)
