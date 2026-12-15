# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check the DAC outputs without opening a channel."""

import audioio
import audioutility

for module in (audioio, audioutility):
    print(module.__name__ + ".AudioOut",
          *sorted(attr for attr in dir(module.AudioOut) if not attr.startswith("_")))
print("I2SOut", hasattr(audioutility, "I2SOut"))
print("I2SIn", hasattr(audioutility, "I2SIn"))
