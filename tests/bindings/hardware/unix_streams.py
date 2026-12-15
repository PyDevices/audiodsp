# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Exercise the extended constructors with desktop I2S pins and wire frames."""

from array import array

import audioutility

with audioutility.I2SOut(12, 10, 11, port=0, sample_rate=16000, main_clock_fs=256,
                         sink=None, data_in=9) as output:
    print("output", output.playing, output.pump_frame_bytes, output.status is output.status)

wire = bytes(array("h", [10, -1, 20, -2]))
with audioutility.I2SIn(12, 10, 9, port=0, main_clock_fs=256, source=wire, take=1) as mic:
    samples = array("h", [0, 0])
    print("right", mic.record(samples, 2), *samples)
