# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Listen for a click that returns at half level every two frames."""

from array import array
import audiocore
import audiospace

delay = audiospace.FeedbackDelay(sample_rate=8000, channel_count=1, max_delay_ms=10,
                                 delay_frames=2, feedback=0.5, mix=2)
delay.play(audiocore.RawSample(array("h", [16000] + [0] * 255), sample_rate=8000))
print(list(array("h", bytes(audiocore.get_buffer(delay)[1]))[:9]))
