# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Hold every second sample of a ramp."""

from array import array
import audiocore
import audiotone

source = audiocore.RawSample(array("h", range(-4, 4)), sample_rate=8000)
hold = audiotone.SampleHold(source, num=2, den=1)
print(list(array("h", bytes(audiocore.get_buffer(hold)[1]))))
