# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""audiofreeverb: the traits the renders cannot check.

`tests/parity/freeverb_filter_probe.py` pins what this module renders across
interpreters once a filter is set. What is left for here is the empty-chain
identity and that each property is not a no-op.

## The traits, with their bars

| ID | Trait | Bar |
|---|---|---|
| V1 | No pre/post filter is a bit-exact identity with `pre_filter=None, post_filter=None` | exact, 0 LSB |
| V2 | `pre_filter` changes the reverb input | at least 1 sample differs |
| V3 | `post_filter` changes the reverb output | at least 1 sample differs |
"""

from array import array
import unittest

import audiocore
import audiofreeverb
import synthio

SAMPLE_RATE = 8000


def burst(frames=1600, level=14000):
    values = array("h")
    for frame in range(frames):
        if frame < 120:
            shape = ((frame * 97) % 2001) - 1000
            values.append(shape * level // 1000)
        else:
            values.append(0)
    return audiocore.RawSample(values, sample_rate=SAMPLE_RATE,
                               channel_count=1)


def words(node, blocks):
    out = []
    for _block in range(blocks):
        data = bytes(audiocore.get_buffer(node)[1])
        for position in range(0, len(data), 2):
            word = data[position] | (data[position + 1] << 8)
            out.append(word - 65536 if word >= 32768 else word)
    return out


def verb(**extra):
    return audiofreeverb.Freeverb(roomsize=0.5, damp=0.5, mix=0.7,
                                  sample_rate=SAMPLE_RATE, channel_count=1,
                                  buffer_size=512, **extra)


class EmptyChainTest(unittest.TestCase):
    """V1, and the controls that give V2 and V3 teeth."""

    def test_omitted_filters_match_explicit_none(self):
        """V1."""
        implicit = verb()
        explicit = verb(pre_filter=None, post_filter=None)
        implicit.play(burst())
        explicit.play(burst())
        for _block in range(6):
            self.assertEqual(bytes(audiocore.get_buffer(implicit)[1]),
                             bytes(audiocore.get_buffer(explicit)[1]))

    def test_V1_discriminates_a_pre_filter(self):
        """V2's control, and V1's planted fault."""
        bare = verb()
        filtered = verb(pre_filter=synthio.Biquad(
            synthio.FilterMode.HIGH_PASS, 200, 0.7))
        bare.play(burst())
        filtered.play(burst())
        differed = any(bytes(audiocore.get_buffer(bare)[1])
                       != bytes(audiocore.get_buffer(filtered)[1])
                       for _block in range(6))
        self.assertTrue(differed, "a high-pass pre_filter already matches "
                        "an empty chain, so V1 cannot fail")

    def test_a_pre_filter_changes_the_render(self):
        """V2."""
        bare_node = verb()
        bare_node.play(burst())
        bare = words(bare_node, 6)
        node = verb(pre_filter=synthio.Biquad(
            synthio.FilterMode.HIGH_PASS, 200, 0.7))
        node.play(burst())
        self.assertNotEqual(words(node, 6), bare)

    def test_V1_discriminates_a_post_filter(self):
        """V3's control."""
        bare = verb()
        filtered = verb(post_filter=synthio.Biquad(
            synthio.FilterMode.LOW_PASS, 2000, 0.7))
        bare.play(burst())
        filtered.play(burst())
        differed = any(bytes(audiocore.get_buffer(bare)[1])
                       != bytes(audiocore.get_buffer(filtered)[1])
                       for _block in range(6))
        self.assertTrue(differed, "a low-pass post_filter already matches "
                        "an empty chain, so V3 cannot fail")

    def test_a_post_filter_changes_the_render(self):
        """V3."""
        node = verb()
        node.play(burst())
        bare = words(node, 6)
        node = verb(post_filter=synthio.Biquad(
            synthio.FilterMode.LOW_PASS, 2000, 0.7))
        node.play(burst())
        self.assertNotEqual(words(node, 6), bare)


class BankReturnTest(unittest.TestCase):
    def test_first_and_second_returns_across_the_damping_threshold(self):
        # Only the bare bank narrows +32768 to -32768.
        for damp, bare_return in ((0.0, -419), (1 / 16384, -419), (1 / 8192, 419)):
            unity = synthio.Biquad(synthio.FilterMode.PEAKING_EQ, 1000, 1, A=1)
            for pre, expected in ((None, bare_return), (unity, 419)):
                with self.subTest(damp=damp, filtered=pre is not None):
                    node = audiofreeverb.Freeverb(
                        sample_rate=SAMPLE_RATE, roomsize=0.75, damp=damp,
                        mix=1, pre_filter=pre)
                    node.play(audiocore.RawSample(array("h", [16000]),
                                                  sample_rate=SAMPLE_RATE))
                    output = words(node, 9)
                    self.assertFalse(any(output[:1116]))
                    self.assertEqual(output[1116], 449)
                    self.assertEqual(output[2232], expected)

    def test_loud_combs_keep_the_filtered_product_wide(self):
        # With sustained full-scale input the eight combs first push
        # their scaled sum past the signed 32-bit limit at frame 6228.
        unity = synthio.Biquad(synthio.FilterMode.PEAKING_EQ, 1000, 1, A=1)
        for pre, expected in ((None, 28520), (unity, -5129)):
            node = audiofreeverb.Freeverb(sample_rate=SAMPLE_RATE, roomsize=1,
                                          damp=0.5, mix=1, pre_filter=pre)
            node.play(audiocore.RawSample(array("h", [32767]) * 6400,
                                          sample_rate=SAMPLE_RATE))
            self.assertEqual(words(node, 25)[6228], expected)

    def test_switching_filters_keeps_the_ringing_bank(self):
        reference = verb()
        switched = verb()
        reference.play(burst())
        switched.play(burst())
        unity = synthio.Biquad(synthio.FilterMode.PEAKING_EQ, 1000, 1, A=1)
        for block in range(20):
            if block == 3:
                switched.pre_filter = unity
            if block == 7:
                switched.post_filter = unity
            if block == 10:
                switched.pre_filter = None
            if block == 12:
                switched.post_filter = None
            self.assertEqual(words(switched, 1), words(reference, 1), block)


if __name__ == "__main__":
    unittest.main()
