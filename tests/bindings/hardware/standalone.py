# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check that a standalone build has no hardware exports."""

import audioutility

for name in ("I2SOut", "AudioOut", "I2SIn"):
    print(name, hasattr(audioutility, name))
