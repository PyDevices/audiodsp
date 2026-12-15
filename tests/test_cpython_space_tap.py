# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check a fractional delay across the ends of a stereo line."""

from array import array
import unittest

import audiocore
import audiospace


class FractionalTapTest(unittest.TestCase):
    def test_neighbours_straddle_the_wrap(self):
        # At frame 10 the nearer sample is in cell 0 and the older one
        # is in cell 7. Give each channel a different slope across the seam.
        samples = array("h", [0] * 512)
        samples[14:18] = array("h", [4000, -8000, 12000, 4000])
        node = audiospace.FeedbackDelay(
            sample_rate=8000, max_delay_ms=1.0, delay_frames=2.25,
            feedback=0.0, mix=2.0)
        node.play(audiocore.RawSample(samples, sample_rate=8000, channel_count=2))
        heard = array("h", bytes(audiocore.get_buffer(node)[1]))
        expected = array("h", [0] * 512)
        expected[18:24] = array("h", [3000, -6000, 10000, 1000, 3000, 1000])
        self.assertEqual(heard, expected)
