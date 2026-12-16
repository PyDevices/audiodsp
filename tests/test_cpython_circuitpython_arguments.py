# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Where CircuitPython has a call, the CPython twin takes the arguments it does.

Each case was run on a CircuitPython 11.0.0-alpha.2 desktop build: the calls
below that raise there raise here, and the ones that work there work here.

    python -m unittest tests.test_cpython_circuitpython_arguments
"""

from array import array
import io
from pathlib import Path
import unittest

import audiocore
import audiodelays
import audiomixer
import audiomp3
import synthio


class SynthesizerArgumentTests(unittest.TestCase):
    def setUp(self):
        self.synth = synthio.Synthesizer(sample_rate=22050)

    def test_press_release_and_note_info_take_the_note_by_position_only(self):
        for name in ("press", "release", "release_all_then_press"):
            with self.subTest(name=name):
                call = getattr(self.synth, name)
                call(60)
                with self.assertRaises(TypeError):
                    call(notes=60)
        self.synth.note_info(60)
        with self.assertRaises(TypeError):
            self.synth.note_info(note=60)

    def test_midi_to_hz_and_voct_to_hz_take_one_positional_argument(self):
        self.assertAlmostEqual(synthio.midi_to_hz(60), 261.625, places=3)
        self.assertAlmostEqual(synthio.voct_to_hz(1), 130.8125, places=4)
        with self.assertRaises(TypeError):
            synthio.midi_to_hz(note=60)
        with self.assertRaises(TypeError):
            synthio.voct_to_hz(ctrl=1)

    def test_change_takes_release_press_and_retrigger_by_position_or_name(self):
        self.synth.press(60)
        self.synth.change(60)
        self.assertEqual(self.synth.note_info(60)[0],
                         synthio.EnvelopeState.RELEASE)
        self.synth.change(press=61)
        self.synth.release_then_press(61, 62)
        self.synth.release_then_press(release=62, press=63)

    def test_lfo_tick_needs_a_block(self):
        with self.assertRaises(TypeError):
            synthio.lfo_tick()
        self.assertEqual(len(synthio.lfo_tick(synthio.LFO())), 1)


class FileAndMixerArgumentTests(unittest.TestCase):
    def test_stock_classes_reject_extension_settings(self):
        for node, name in ((audiomixer.Mixer(), "level_ramp"),
                           (audiodelays.Flanger(), "mix_ramp"),
                           (synthio.Synthesizer(), "refused")):
            with self.subTest(name=name):
                self.assertNotIn(name, dir(type(node)))
                with self.assertRaises(AttributeError):
                    setattr(node, name, 8)
                self.assertFalse(hasattr(node, name))

    def test_sample_views_and_channel_arity(self):
        for code, high in (("b", -1), ("B", 255), ("h", -1), ("H", 65535)):
            sample = audiocore.RawSample(array(code, [high, 0, 1, 2]))
            status, view = audiocore.get_buffer(sample)
            self.assertEqual((status, view.format, len(view), view[0]), (0, code, 4, high))
            for call in (audiocore.get_buffer, audiocore.reset_buffer, audiocore.get_structure):
                with self.assertRaises(TypeError):
                    call(sample, True)

    def test_rates_are_checked_before_reading(self):
        for rate in (0, -1):
            with self.assertRaises(ValueError):
                audiocore.RawSample(array("h", [1]), sample_rate=rate)
            with self.assertRaises(ValueError):
                synthio.MidiTrack(b"", 192, sample_rate=rate)
            stream = io.BytesIO(b"invalid")
            with self.assertRaises(ValueError):
                synthio.from_file(stream, sample_rate=rate)
            self.assertEqual(stream.tell(), 0)

    def test_file_arguments(self):
        path = str(Path(__file__).parent / "parity" / "fixtures" / "rewind.mp3")
        for decoder in (audiocore.WaveFile, audiomp3.MP3Decoder):
            with self.assertRaises(OSError):
                decoder(path.encode())
        with self.assertRaises(OSError):
            synthio.from_file(path)
        with self.assertRaises(TypeError):
            synthio.from_file(io.StringIO("MThd"))
        with audiomp3.MP3Decoder(path) as decoder:
            original = decoder.file
            decoder.open(path)
            self.assertIsNot(decoder.file, original)
            with self.assertRaises(TypeError):
                decoder.open(filepath=path)

    def test_a_mixer_voice_stop_accepts_and_ignores_an_argument(self):
        mixer = audiomixer.Mixer(voice_count=1, sample_rate=8000)
        mixer.voice[0].stop()
        mixer.voice[0].stop(0)
        with self.assertRaises(TypeError):
            mixer.voice[0].stop(0, 1)

    def test_decoders_take_their_file_by_position_only(self):
        for decoder in (audiocore.WaveFile, audiomp3.MP3Decoder):
            with self.subTest(decoder=decoder.__name__):
                with self.assertRaises(TypeError):
                    decoder(file=io.BytesIO(b""))

    def test_exit_takes_its_three_arguments_by_position_only(self):
        sample = audiomixer.Mixer(voice_count=1, sample_rate=8000)
        with self.assertRaises(TypeError):
            sample.__exit__(exc_type=None, exc=None, tb=None)
        with self.assertRaises(TypeError):
            sample.__exit__()
        sample.__exit__(None, None, None)


if __name__ == "__main__":
    unittest.main()
