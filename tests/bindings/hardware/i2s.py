# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check both I2S drivers without opening a bus."""

import audiobusio
import audioi2sin
import audioutility


def show(name, cls):
    print(name, *sorted(attr for attr in dir(cls) if not attr.startswith("_")))


show("audiobusio.I2SOut", audiobusio.I2SOut)
show("audioi2sin.I2SIn", audioi2sin.I2SIn)
show("audioutility.I2SOut", audioutility.I2SOut)
show("audioutility.I2SIn", audioutility.I2SIn)
print("AudioOut", hasattr(audioutility, "AudioOut"))
