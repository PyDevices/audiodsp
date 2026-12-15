# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Give an instrument or effect the controls an audio host can use."""


def static_transport():
    """A stopped clock at beat zero, 120 bpm, in 4/4."""
    return (False, 0.0, 120.0, 4, 4)


def midi_value(value, name, high=127):
    """Check an integer MIDI field, including both endpoints."""
    # A board can skip two isinstance calls for the usual plain int.
    if type(value) is not int and (isinstance(value, bool) or not isinstance(value, int)):
        raise ValueError("%s must be an integer from 0 through %d" % (name, high))
    if not 0 <= value <= high:
        raise ValueError("%s must be from 0 through %d" % (name, high))
    return value


def bounded_midi(value):
    """Clamp a continuous control to 0..127, preserving fractions. NaN gives zero."""
    try:
        value = float(value)
    except OverflowError:
        return 127.0 if value > 0 else 0.0
    return min(127.0, max(0.0, value))


def pitch_bend(value):
    """Check a 14-bit bend, centred at 8192."""
    return midi_value(value, "pitch bend", 16383)


def midi_channel(value):
    """Check a zero-based MIDI channel."""
    return midi_value(value, "channel", 15)


def check_note_id(value):
    """Check a host note identifier. -1 means the host supplied none."""
    if type(value) is not int and (isinstance(value, bool) or not isinstance(value, int)):
        raise ValueError("note_id must be -1 or a non-negative integer")
    if value < -1:
        raise ValueError("note_id must be -1 or non-negative")
    return value


def check_sample_position(value):
    """Check a frame offset within the host's timeline."""
    if type(value) is not int and (isinstance(value, bool) or not isinstance(value, int)):
        raise ValueError("sample_position must be a non-negative integer")
    if value < 0:
        raise ValueError("sample_position must be non-negative")
    return value


def program_index(index):
    """Check the program number before looking it up in a patch table."""
    if isinstance(index, bool) or not isinstance(index, int):
        raise ValueError("program index must be a non-negative integer")
    if index < 0:
        raise ValueError("program index must be non-negative")
    return index


class Component:
    """Wrap a borrowed audio node with one program and no macros.

    Subclasses can supply their own construction and resource management.
    The format and patch reads use the instance's private fields. Override
    the MIDI handlers you respond to. The others check their arguments and
    ignore the message.
    """

    _kind = "component"
    _latency_samples = 0
    _tail_samples = None
    _capabilities = ()

    def __init__(self, output, transport=None):
        self._output = output
        self._sample_rate = output.sample_rate
        self._channel_count = output.channel_count
        self.transport = static_transport if transport is None else transport
        self._patch_index = 0
        self._deinited = False

    def _check_live(self):
        if self._deinited:
            raise RuntimeError("%s has been deinitialized" % self._kind)

    @property
    def output(self):
        self._check_live()
        return self._output

    @property
    def sample_rate(self):
        self._check_live()
        return self._sample_rate

    @property
    def channel_count(self):
        self._check_live()
        return self._channel_count

    @property
    def latency_samples(self):
        self._check_live()
        return self._latency_samples

    @property
    def tail_samples(self):
        self._check_live()
        return self._tail_samples

    @property
    def capabilities(self):
        self._check_live()
        return self._capabilities

    @property
    def patch_index(self):
        self._check_live()
        return self._patch_index

    def get_macro(self, index):
        self._check_live()
        raise IndexError("component has no macros")

    def set_macro(self, index, value, channel=0, note_id=-1, sample_position=0):
        self._check_live()
        raise IndexError("component has no macros")

    def program_change(self, index, channel=0, note_id=-1, sample_position=0):
        """Select program zero. Ignore requests for unknown programs."""
        self._check_live()
        midi_channel(channel)
        check_note_id(note_id)
        check_sample_position(sample_position)
        program_index(index)
        if index == 0:
            self._patch_index = 0

    def pitch_bend(self, value, channel=0, sample_position=0):
        self._check_live()
        pitch_bend(value)
        midi_channel(channel)
        check_sample_position(sample_position)

    def control_change(self, controller, value, channel=0, sample_position=0):
        self._check_live()
        midi_value(controller, "controller")
        bounded_midi(value)
        midi_channel(channel)
        check_sample_position(sample_position)

    def channel_pressure(self, value, channel=0, sample_position=0):
        self._check_live()
        bounded_midi(value)
        midi_channel(channel)
        check_sample_position(sample_position)

    def poly_pressure(self, pitch, value, channel=0, note_id=-1, sample_position=0):
        self._check_live()
        midi_value(pitch, "pitch")
        bounded_midi(value)
        midi_channel(channel)
        check_note_id(note_id)
        check_sample_position(sample_position)

    def transport_changed(self):
        """Notify a component that follows the host clock."""
        self._check_live()

    def reset(self):
        self._check_live()
        self.program_change(0)

    def deinit(self):
        """Drop the reference to the output. Its owner releases it."""
        self._output = None
        self._deinited = True
