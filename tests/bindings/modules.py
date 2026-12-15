# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""List public names in the audio modules shared with CircuitPython.

The reference is the module globals in CircuitPython 11.0.0-beta.0
(77d5ccfb), with CIRCUITPY_AUDIOCORE_DEBUG enabled. Include audiospeed
from its bindings even though the Unix coverage build omits it.
"""

import audiocore
import audiodelays
import audiofilters
import audiofreeverb
import audiomixer
import audiomp3
import audiospeed
import synthio


for module in (audiocore, audiodelays, audiofilters, audiofreeverb, audiomixer,
               audiomp3, audiospeed, synthio):
    print(module.__name__, *sorted(name for name in dir(module) if not name.startswith("_")))

print("synthio.waveform_max_length", synthio.waveform_max_length)
