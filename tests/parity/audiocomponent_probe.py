# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Exercise the component API on a board interpreter with lib on its path."""

import sys

import audiocomponent as ac


class Output:
    sample_rate = 8000
    channel_count = 1


class Instrument(ac.Component):
    _kind = "instrument"


unit = Instrument(Output())
if "--fault" in sys.argv:
    unit._sample_rate = 16000
assert unit.sample_rate == unit.output.sample_rate == 8000
assert unit.channel_count == 1 and unit.patch_index == 0
assert unit.transport() == (False, 0.0, 120.0, 4, 4)
assert ac.bounded_midi(float("nan")) == 0.0
assert ac.bounded_midi(63.5) == 63.5
assert ac.bounded_midi(float("inf")) == 127.0
unit.pitch_bend(16383, channel=15)
unit.control_change(0, 127)
unit.channel_pressure(60.5)
unit.poly_pressure(127, 0, note_id=-1, sample_position=1)
unit.transport_changed()
unit.reset()
for check, value in ((ac.pitch_bend, True), (ac.midi_channel, 16),
                     (ac.check_note_id, -2), (ac.check_sample_position, 1.0)):
    try:
        check(value)
    except ValueError:
        continue
    raise AssertionError("invalid MIDI field accepted")
unit.deinit()
unit.deinit()
try:
    unit.output
except RuntimeError:
    print("audiocomponent OK")
else:
    raise AssertionError("released component is still live")
