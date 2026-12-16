# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""audiocore.WaveFile on CPython reads the blocks a MicroPython build reads.

A new WaveFile has nothing to give until `reset_buffer`, each block is half
the buffer (256 bytes when the sample allocates its own), and the file is
read from its start wherever the file object was left. The unix MicroPython
build gives the same block sizes for each case here.
"""

import io
import struct
import unittest

import audiocore


def wav(frames, rate=8000, channels=1):
    data = struct.pack("<%dh" % (frames * channels), *range(frames * channels))
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1,
        channels, rate, rate * channels * 2, channels * 2, 16, b"data", len(data))
    return io.BytesIO(header + data)


def blocks(sample):
    """Pull ``sample`` to its end: the last result and every block's length."""
    sizes = []
    while True:
        result, block = audiocore.get_buffer(sample)
        sizes.append(block.nbytes)
        if result != 1:
            return result, sizes


class WaveFileReads(unittest.TestCase):
    def test_nothing_before_the_first_reset(self):
        sample = audiocore.WaveFile(wav(1000))
        result, block = audiocore.get_buffer(sample)
        self.assertEqual((result, len(block)), (0, 0))

    def test_blocks_of_256_bytes_after_a_reset(self):
        sample = audiocore.WaveFile(wav(1000))
        audiocore.reset_buffer(sample)
        result, sizes = blocks(sample)
        self.assertEqual(result, 0)
        self.assertEqual(sizes, [256] * 7 + [208])

    def test_a_given_buffer_is_split_in_two(self):
        sample = audiocore.WaveFile(wav(100), bytearray(64))
        audiocore.reset_buffer(sample)
        _, sizes = blocks(sample)
        self.assertEqual(sizes, [32] * 6 + [8])

    def test_the_last_block_is_padded_to_a_word(self):
        sample = audiocore.WaveFile(wav(129))
        audiocore.reset_buffer(sample)
        _, sizes = blocks(sample)
        self.assertEqual(sizes, [256, 4])
        audiocore.reset_buffer(sample)
        audiocore.get_buffer(sample)
        _, last = audiocore.get_buffer(sample)
        self.assertEqual(struct.unpack("<2h", last), (128, 0))

    def test_a_reset_starts_it_again(self):
        sample = audiocore.WaveFile(wav(200))
        audiocore.reset_buffer(sample)
        first = bytes(audiocore.get_buffer(sample)[1])
        blocks(sample)
        self.assertEqual(audiocore.get_buffer(sample)[0], 0)
        audiocore.reset_buffer(sample)
        self.assertEqual(bytes(audiocore.get_buffer(sample)[1]), first)

    def test_the_header_is_read_from_the_start(self):
        stream = wav(200)
        stream.seek(0, 2)
        sample = audiocore.WaveFile(stream)
        audiocore.reset_buffer(sample)
        self.assertEqual(audiocore.get_buffer(sample)[1].nbytes, 256)


if __name__ == "__main__":
    unittest.main()
