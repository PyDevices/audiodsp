# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check the caller-owned audio buffer on a native interpreter."""

import audiocore

sample = audiocore.RawSample(bytearray(range(8)), single_buffer=False)
destination = bytearray([99] * 6)
assert audiocore.get_buffer(sample, destination) == (0, 4)
assert destination == bytearray([0, 1, 2, 3, 99, 99])
assert audiocore.get_buffer(sample, destination) == (0, 4)
assert destination[:4] == bytearray([4, 5, 6, 7])
audiocore.reset_buffer(sample)
assert bytes(audiocore.get_buffer(sample)[1]) == bytes(range(4))
try:
    audiocore.get_buffer(sample, bytes(4))
    raise AssertionError("read-only destination accepted")
except TypeError:
    pass
try:
    audiocore.get_buffer(sample, bytearray(3))
    raise AssertionError("short destination accepted")
except ValueError:
    pass
print("audiocore caller buffer: PASS")
