# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""List public class attributes for comparison with CircuitPython 11.0.0-beta.0."""

import audiocore
import audiodelays
import audiofilters
import audiofreeverb
import audiomixer
import audiomp3
import audiospeed
import synthio


def show(name, cls):
    print(name, *sorted(attr for attr in dir(cls) if not attr.startswith("_")))


for module in (audiocore, audiodelays, audiofilters, audiofreeverb, audiomixer,
               audiomp3, audiospeed, synthio):
    for name in sorted(dir(module)):
        obj = getattr(module, name)
        if not name.startswith("_") and isinstance(obj, type):
            show(module.__name__ + "." + name, obj)

# The mixer exposes its voice type only through its instances.
show("audiomixer.MixerVoice", type(audiomixer.Mixer().voice[0]))

# Envelope is a named tuple. Its field names appear on the instance.
show("synthio.Envelope()", synthio.Envelope())
