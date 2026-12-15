# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Require a working PDM binding on ports with microphone support."""

import audiobusio

print("audiobusio.PDMIn", *sorted(attr for attr in dir(audiobusio.PDMIn) if not attr.startswith("_")))
