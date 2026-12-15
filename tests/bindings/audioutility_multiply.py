# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Multiply a constant signal by a bipolar envelope."""

from array import array
import audiocore
import audioutility

source = audiocore.RawSample(array("h", [16000] * 5), sample_rate=8000)
gain = audiocore.RawSample(array("h", [-32768, -16384, 0, 16384, 32767]), sample_rate=8000)
product = audioutility.Multiply(source, gain, sample_rate=8000, channel_count=1)
print(list(array("h", bytes(audiocore.get_buffer(product)[1]))[:5]))
