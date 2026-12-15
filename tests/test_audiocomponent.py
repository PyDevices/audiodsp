# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check the shared component surface without an audio engine."""

import unittest

import audiocomponent as ac


class Output:
    sample_rate = 48000
    channel_count = 2

    def deinit(self):
        raise AssertionError("the component released a borrowed node")


class MidiChecks(unittest.TestCase):
    def test_integer_fields(self):
        class Key(int):
            pass

        key = Key(60)
        self.assertIs(ac.midi_value(key, "pitch"), key)
        for check, low, high in (
            (lambda n: ac.midi_value(n, "pitch"), 0, 127),
            (ac.midi_channel, 0, 15),
            (ac.pitch_bend, 0, 16383),
            (ac.check_note_id, -1, None),
            (ac.check_sample_position, 0, None),
            (ac.program_index, 0, None),
        ):
            self.assertEqual(check(low), low)
            upper = 65536 if high is None else high
            self.assertEqual(check(upper), upper)
            for invalid in (True, False, 1.0, "1", low - 1):
                self.assertRaises(ValueError, check, invalid)
            if high is not None:
                self.assertRaises(ValueError, check, high + 1)

    def test_diagnostics(self):
        with self.assertRaisesRegex(ValueError, "velocity must be an integer from 0 through 127"):
            ac.midi_value(True, "velocity")
        with self.assertRaisesRegex(ValueError, "pitch bend must be from 0 through 16383"):
            ac.pitch_bend(16384)
        with self.assertRaisesRegex(ValueError, "note_id must be -1 or non-negative"):
            ac.check_note_id(-2)
        with self.assertRaisesRegex(ValueError, "sample_position must be non-negative"):
            ac.check_sample_position(-1)
        with self.assertRaisesRegex(ValueError, "program index must be non-negative"):
            ac.program_index(-1)

    def test_continuous_controls(self):
        for value, expected in (
            (-10**400, 0.0), (10**400, 127.0), (float("nan"), 0.0),
            (float("-inf"), 0.0), (float("inf"), 127.0), (62.75, 62.75),
            (-1, 0.0), (128, 127.0), (True, 1.0), ("12.5", 12.5),
        ):
            result = ac.bounded_midi(value)
            self.assertIsInstance(result, float)
            self.assertEqual(result, expected)
        self.assertRaises(ValueError, ac.bounded_midi, "invalid")
        self.assertRaises(TypeError, ac.bounded_midi, None)


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.output = Output()
        self.unit = ac.Component(self.output)

    def test_default_state(self):
        unit = self.unit
        self.assertIs(unit.output, self.output)
        self.assertEqual((unit.sample_rate, unit.channel_count), (48000, 2))
        self.assertEqual((unit.latency_samples, unit.tail_samples), (0, None))
        self.assertEqual(unit.capabilities, ())
        self.assertIs(unit.transport, ac.static_transport)
        self.assertEqual(unit.transport(), (False, 0.0, 120.0, 4, 4))
        unit.transport_changed()
        unit.program_change(999)
        self.assertEqual(unit.patch_index, 0)
        self.assertRaises(IndexError, unit.get_macro, 0)
        self.assertRaises(IndexError, unit.set_macro, 0, 63.5)

    def test_reset_uses_the_subclass_program(self):
        class Player(ac.Component):
            def program_change(self, index, channel=0, note_id=-1, sample_position=0):
                self._patch_index = index

        def clock():
            return (True, 1.0, 90.0, 3, 4)

        unit = Player(self.output, clock)
        unit.program_change(2)
        self.assertEqual(unit.patch_index, 2)
        unit.reset()
        self.assertEqual(unit.patch_index, 0)
        self.assertIs(unit.transport, clock)

    def test_unused_messages_are_checked(self):
        unit = self.unit
        unit.pitch_bend(8192, channel=15)
        unit.control_change(127, 10**400)
        unit.channel_pressure(-10)
        unit.poly_pressure(0, 0.5, note_id=12, sample_position=8)
        self.assertRaises(ValueError, unit.pitch_bend, 1.0)
        self.assertRaises(ValueError, unit.control_change, 128, 0)
        self.assertRaises(ValueError, unit.channel_pressure, 0, channel=16)
        self.assertRaises(ValueError, unit.poly_pressure, 0, 0, note_id=-2)
        self.assertRaises(ValueError, unit.poly_pressure, -1, 0)
        self.assertRaises(ValueError, unit.program_change, True)
        self.assertRaises(ValueError, unit.program_change, 0, sample_position=-1)

    def test_deinit_is_idempotent_and_guards_live_access(self):
        unit = self.unit
        unit.deinit()
        unit.deinit()
        for name in ("output", "sample_rate", "channel_count", "latency_samples",
                     "tail_samples", "capabilities", "patch_index"):
            self.assertRaises(RuntimeError, getattr, unit, name)
        for method, args in (
            (unit.reset, ()), (unit.transport_changed, ()), (unit.program_change, (0,)),
            (unit.pitch_bend, (0,)), (unit.control_change, (0, 0)),
            (unit.channel_pressure, (0,)), (unit.poly_pressure, (0, 0)),
            (unit.get_macro, (0,)), (unit.set_macro, (0, 1)),
        ):
            self.assertRaises(RuntimeError, method, *args)
