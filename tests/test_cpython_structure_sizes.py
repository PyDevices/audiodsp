# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check that reported sample sizes fit caller-owned buffers."""

from array import array
from io import BytesIO
from pathlib import Path
import unittest
import wave

import audiocore
import audiofilters
import audiomixer
import audiomp3
import audiopump
import audioutility
import audiovorbis
import synthio


FIXTURES = Path(__file__).parent / "parity" / "fixtures"


def wave_source(channels, width, frames, buffer=None):
    stream = BytesIO()
    with wave.open(stream, "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(width)
        out.setframerate(8000)
        out.writeframes(bytes(channels * width * frames))
    return audiocore.WaveFile(stream, buffer)


class StructureSizes(unittest.TestCase):
    def check_pulls(self, source, expected_size):
        self.addCleanup(source.deinit)
        audiocore.reset_buffer(source)
        size = audiocore.get_structure(source)[2]
        self.assertEqual(audioutility.get_structure(source)[2], size)
        self.assertEqual(size, expected_size)
        destination = bytearray(size)
        total = 0
        for _ in range(200):
            status, written = audiocore.get_buffer(source, destination)
            self.assertLessEqual(written, size)
            total += written
            if status == 0:
                break
        self.assertGreater(total, 0)

    def test_sources(self):
        for name, expected, factory in (
            ("raw", 128, lambda: audiocore.RawSample(array("h", range(64)))),
            ("wave", 256, lambda: wave_source(2, 2, 400)),
            ("wave custom and padding", 12, lambda: wave_source(1, 1, 19, bytearray(24))),
            ("wave large frame", 12, lambda: wave_source(3, 3, 2, bytearray(8))),
            ("mp3", 4608, lambda: audiomp3.MP3Decoder(str(FIXTURES / "rewind.mp3"))),
            ("mp3 custom", 4608, lambda: audiomp3.MP3Decoder(str(FIXTURES / "rewind.mp3"), bytearray(16384))),
            ("vorbis stereo", 4096, lambda: audiovorbis.VorbisDecoder(str(FIXTURES / "vorbis_stereo.ogg"))),
            ("vorbis mono custom", 512, lambda: audiovorbis.VorbisDecoder(str(FIXTURES / "vorbis_mono.ogg"), bytearray(2048))),
            ("synth mono", 512, lambda: synthio.Synthesizer(channel_count=1)),
            ("synth stereo", 1024, lambda: synthio.Synthesizer(channel_count=2)),
            ("midi", 512, lambda: synthio.MidiTrack(b"\x00\x90\x3c\x40\x10\xff", 100)),
            ("mixer", 1024, lambda: audiomixer.Mixer(buffer_size=2048)),
            ("filter", 1024, lambda: audiofilters.Filter(buffer_size=1024)),
            ("ring", 256, lambda: audiopump.Ring(frames=64)),
            ("drift", 256, lambda: audiopump.DriftResampler(audiopump.Ring(frames=64))),
        ):
            with self.subTest(source=name):
                self.check_pulls(factory(), expected)

    def test_inspection_does_not_pull_and_unknown_remains_unknown(self):
        class Source:
            def _get_buffer(self, single, channel):
                raise AssertionError("inspection pulled the source")

        self.assertEqual(audiocore.get_structure(Source())[2], 0)
        source = wave_source(1, 1, 19, bytearray(24))
        audiocore.reset_buffer(source)
        position = source._stream.tell()
        self.assertEqual(audiocore.get_structure(source)[2], 12)
        self.assertEqual(source._stream.tell(), position)
        destination = bytearray(12)
        self.assertEqual(audiocore.get_buffer(source, destination), (1, 12))
        self.assertEqual(audiocore.get_buffer(source, destination), (0, 8))
        source.deinit()


if __name__ == "__main__":
    unittest.main()
