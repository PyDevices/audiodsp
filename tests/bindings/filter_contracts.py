# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check filter construction and assignment against CircuitPython 11.0.0-beta.0."""

import audiodelays
import audiofilters
import audiofreeverb
import synthio


class DerivedBiquad(synthio.Biquad):
    pass


class DerivedTuple(tuple):
    pass


def check(cls, name, args, value):
    try:
        node = cls(*args, **{name: value})
    except TypeError:
        constructed = "TypeError"
    else:
        constructed = getattr(node, name) is value

    node = cls(*args, **{name: low})
    try:
        setattr(node, name, value)
    except TypeError:
        assert getattr(node, name) is low
        assigned = "TypeError"
    else:
        assigned = getattr(node, name) is value
    return constructed, assigned


low = synthio.Biquad(synthio.FilterMode.LOW_PASS, 800, 1)
high = synthio.Biquad(synthio.FilterMode.HIGH_PASS, 200, 1)
derived = DerivedBiquad(synthio.FilterMode.LOW_PASS, 800, 1)
for slot, cls, args in (
    ("Note.filter", synthio.Note, (440,)),
    ("Filter.filter", audiofilters.Filter, ()),
    ("Echo.filter", audiodelays.Echo, ()),
    ("Freeverb.pre_filter", audiofreeverb.Freeverb, ()),
    ("Freeverb.post_filter", audiofreeverb.Freeverb, ()),
):
    name = slot.split(".")[1]
    for label, value in (
        ("clear", None), ("single", high), ("empty", ()), ("singleton", (high,)),
        ("tuple", (low, high)), ("list", [low, high]), ("iterator", iter((low, high))),
        ("invalid", 1), ("invalid_stage", (low, None)),
        ("derived", derived), ("derived_stage", (derived,)),
        ("derived_tuple", DerivedTuple((high,))),
    ):
        print(slot, label, *check(cls, name, args, value))
