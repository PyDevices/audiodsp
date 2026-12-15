# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check byte reads and short writes through the wheel's audio bindings."""

import unittest
from array import array

import audiocore
import audioutility
from audiopump import Ring


class BufferTest(unittest.TestCase):
    def test_signedness_describes_the_sample_and_the_view_counts_bytes(self):
        for code, high, signed in (("b", -1, 1), ("B", 255, 0),
                                   ("h", -1, 1), ("H", 65535, 0)):
            with self.subTest(code=code):
                data = array(code, [high, 2, 3, 4])
                source = audiocore.RawSample(data, channel_count=2)
                status, block = audioutility.get_buffer(source)
                self.assertEqual(status, audioutility.GET_BUFFER_DONE)
                self.assertEqual(block.format, "B")
                self.assertEqual(block[0], 255)
                self.assertEqual(len(block), len(bytes(data)))
                self.assertEqual(bytes(block), bytes(data))
                self.assertEqual(audioutility.get_structure(source), (1, signed, len(block), 1))
                self.assertIsNone(audioutility.reset_buffer(source, True))
                self.assertEqual(bytes(audioutility.get_buffer(source, True)[1]),
                                 bytes(array(code, [high, 3])))
                self.assertIsNone(audioutility.reset_buffer(source, True, 1))
                self.assertEqual(bytes(audioutility.get_buffer(source, True, 1)[1]),
                                 bytes(array(code, [2, 4])))

    def test_read_and_reset_forward_the_same_channel(self):
        calls = []

        class Source:
            def _reset_buffer(self, single, channel):
                calls.append(("reset", single, channel))

            def _get_buffer(self, single, channel):
                calls.append(("read", single, channel))
                return 0, b""

        source = Source()
        for args, single, channel in (((), False, 0), ((True,), True, 0), ((True, 1), True, 1)):
            audioutility.reset_buffer(source, *args)
            audioutility.get_buffer(source, *args)
            self.assertEqual(calls, [("reset", single, channel), ("read", single, channel)])
            calls.clear()

    def test_channel_arity(self):
        source = audiocore.RawSample(array("h", [1, 2]), channel_count=2)
        for call in (audioutility.get_buffer, audioutility.reset_buffer):
            with self.assertRaises(TypeError):
                call(source, True, 1, 0)
            with self.assertRaises(TypeError):
                call(source, audio_channel=1)
        with self.assertRaises(TypeError):
            audioutility.get_structure(source, True)

    def test_error_has_no_block_and_done_can_have_an_empty_block(self):
        class Source:
            def _get_buffer(self, single, channel):
                return (2, None) if single else (0, b"")

        self.assertEqual((audioutility.GET_BUFFER_DONE, audioutility.GET_BUFFER_MORE_DATA,
                          audioutility.GET_BUFFER_ERROR), (0, 1, 2))
        self.assertEqual(audioutility.get_buffer(Source(), True), (2, None))
        status, block = audioutility.get_buffer(Source())
        self.assertEqual(status, 0)
        self.assertEqual(block.format, "B")
        self.assertEqual(len(block), 0)

    def test_retry_in_bytes_and_keep_the_first_read_across_buffer_reuse(self):
        data = array("h", range(12))
        source = audiocore.RawSample(data)
        ring = Ring(sample_rate=8000, channel_count=1, frames=4, capacity=2)
        _, block = audioutility.get_buffer(source, False, 0)
        written = ring.write(block)
        self.assertEqual(written, 16)
        status, first = audioutility.get_buffer(ring)
        self.assertEqual(status, audioutility.GET_BUFFER_MORE_DATA)
        self.assertEqual(ring.write(block[written:]), 8)
        rest = b"".join(bytes(audioutility.get_buffer(ring)[1]) for _ in range(2))
        self.assertEqual(bytes(first) + rest, bytes(data))
