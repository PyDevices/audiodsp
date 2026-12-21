# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check caller-owned buffers for audio pulls."""

from array import array
from pathlib import Path
import unittest

import audiocore
import audiomp3


class GetBufferIntoTests(unittest.TestCase):
    def test_reuses_destination_and_preserves_legacy_call(self):
        source = audiocore.RawSample(bytearray(range(8)), single_buffer=False)
        destination = bytearray([99] * 6)
        self.assertEqual(audiocore.get_buffer(source, destination), (0, 4))
        self.assertEqual(destination, bytearray([0, 1, 2, 3, 99, 99]))
        self.assertEqual(audiocore.get_buffer(source, destination), (0, 4))
        self.assertEqual(destination[:4], bytes(range(4, 8)))
        audiocore.reset_buffer(source)
        self.assertEqual(bytes(audiocore.get_buffer(source)[1]), bytes(range(4)))

    def test_typed_destination_and_invalid_destinations(self):
        source = audiocore.RawSample(array("h", [1, -2]))
        dest = array("h", [0, 0])
        self.assertEqual(audiocore.get_buffer(source, dest), (0, 4))
        self.assertEqual(dest.tolist(), [1, -2])
        with self.assertRaises((TypeError, ValueError, BufferError)):
            audiocore.get_buffer(source, bytes(4))
        with self.assertRaises(ValueError):
            audiocore.get_buffer(source, bytearray(3))

    def test_empty_and_error(self):
        class Source:
            bits_per_sample = 8

            def _get_buffer(self, single, channel):
                return self.result, b""

        source = Source()
        source.result = 0
        self.assertEqual(audiocore.get_buffer(source, bytearray()), (0, 0))
        source.result = 2
        self.assertEqual(audiocore.get_buffer(source, bytearray()), (2, 0))

    def test_mp3_blocks_match_legacy_pulls(self):
        path = str(Path(__file__).parent / "parity" / "fixtures" / "rewind.mp3")
        legacy = audiomp3.MP3Decoder(path)
        caller_owned = audiomp3.MP3Decoder(path)
        audiocore.reset_buffer(legacy)
        audiocore.reset_buffer(caller_owned)
        dest = bytearray(4608)
        for _ in range(200):
            expected_status, expected = audiocore.get_buffer(legacy)
            status, size = audiocore.get_buffer(caller_owned, dest)
            self.assertEqual(status, expected_status)
            self.assertEqual(dest[:size], bytes(expected))
            if status == 0:
                break
        else:
            self.fail("MP3 did not finish")
        legacy.deinit()
        caller_owned.deinit()


if __name__ == "__main__":
    unittest.main()
