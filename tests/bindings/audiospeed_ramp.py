# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Play a ramp at double speed and at half the original sample rate."""

from array import array
import audiocore
import audiofilters
import audiospeed

ramp = array("h", range(16))
fast = audiospeed.SpeedChanger(audiocore.RawSample(ramp, sample_rate=16000), 2)
resampled = audiospeed.Resampler(audiocore.RawSample(ramp, sample_rate=16000))
# The destination sets the resampling ratio when it starts playback.
destination = audiofilters.Filter(sample_rate=8000, channel_count=1, buffer_size=16)
destination.play(resampled)
for node in (fast, destination):
    data = audiocore.get_buffer(node)[1]
    print(node.sample_rate, list(array("h", bytes(data))))
