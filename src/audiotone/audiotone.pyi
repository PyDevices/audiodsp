# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Filter, shape and control the dynamics of audio."""

from types import TracebackType
from typing import Protocol, Self, Union

__version__: str
"""The audiodsp package version."""
__revision__: str
"""The source revision used to build audiodsp."""


LOW_PASS: int
"""A `Biquad` mode: pass what is below ``frequency``. This is 0."""
HIGH_PASS: int
"""A `Biquad` mode: pass what is above ``frequency``. This is 1."""
BAND_PASS: int
"""A `Biquad` mode: pass a band around ``frequency``. This is 2."""
NOTCH: int
"""A `Biquad` mode: remove a band around ``frequency``. This is 3."""
PEAKING_EQ: int
"""A `Biquad` mode: boost or cut a band around ``frequency`` by ``gain_db``.
This is 4."""
LOW_SHELF: int
"""A `Biquad` mode: boost or cut everything below ``frequency`` by
``gain_db``. This is 5."""
HIGH_SHELF: int
"""A `Biquad` mode: boost or cut everything above ``frequency`` by
``gain_db``. This is 6."""
MODES: tuple[int, int, int, int, int, int, int]
"""The seven mode numbers, `LOW_PASS` to `HIGH_SHELF`, in order. They are
numbered exactly as ``synthio.FilterMode`` numbers its modes, so either can be
handed to either."""
FRAMES: int
"""Frames in one block when ``buffer_size`` is not given: 256."""
MAX_STAGES: int
"""The most stages an `AllPass` can have: 16."""

# A number, or a synthio.LFO or synthio.Math read once a block.
_BlockInput = Union[float, object, None]

class _AudioSample(Protocol):
    @property
    def sample_rate(self) -> int: ...
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...

class Biquad:
    """One filter section.

    Every argument is a keyword. ``frequency``, ``Q``, ``gain_db`` and ``mix``
    are block inputs: a number, or a ``synthio.LFO`` or ``synthio.Math`` that
    is read once a block, so an LFO on ``frequency`` arrives about a block
    late.

    When ``frequency``, ``Q``, ``gain_db`` or ``mode`` changes while the
    filter plays, it glides to the new filter over about 20 ms instead of
    jumping, so a preset change that drops the corner from 20 kHz to 20 Hz does
    not thump. A filter that has not played yet takes its new settings at once.

    Args:
        mode: One of `LOW_PASS`, `HIGH_PASS`, `BAND_PASS`, `NOTCH`,
            `PEAKING_EQ`, `LOW_SHELF` and `HIGH_SHELF`. The default is
            `LOW_PASS`.
        frequency: The corner or centre in Hz. The default is 1000.
        Q: The resonance, bounded to 0.05 to 60. The default, None, is 0.7071
            (Butterworth), and reads back as that number.
        gain_db: The boost or cut in dB, for `PEAKING_EQ`, `LOW_SHELF` and
            `HIGH_SHELF`. The default is 0.
        mix: A crossfade: 0 is a wire, 1 is the filtered signal alone. The
            default is 1.
        sample_rate: Frames per second. The default is 48000.
        channel_count: 1 or 2. The default is 2.
        buffer_size: Bytes in each block, a whole number of frames from one to
            256. The default, None, is 256 frames.

    Raises:
        ValueError: ``mode`` is not one of the seven, ``channel_count`` is not
            1 or 2, ``sample_rate`` is below 1, or ``buffer_size`` is not whole
            frames from one to 256.
    """

    def __init__(
        self,
        *,
        mode: int = 0,
        frequency: _BlockInput = 1000.0,
        Q: _BlockInput = None,
        gain_db: _BlockInput = 0.0,
        mix: _BlockInput = 1.0,
        sample_rate: int = 48000,
        channel_count: int = 2,
        buffer_size: int | None = None,
    ) -> None: ...
    mode: int
    """The filter's mode. Setting it raises `ValueError` for a number that is
    not one of the seven."""
    frequency: _BlockInput
    """The corner or centre in Hz."""
    Q: _BlockInput
    """The resonance, bounded to 0.05 to 60."""
    gain_db: _BlockInput
    """The boost or cut in dB."""
    mix: _BlockInput
    """The crossfade from the dry signal (0) to the filtered one (1)."""
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    @property
    def playing(self) -> bool:
        """Whether a source is set with `play`."""
    @property
    def coefficients(self) -> tuple[float, float, float, float, float]:
        """The filter's ``(b0, b1, b2, a1, a2)``, normalised, at the settings
        in force. Reading it does not advance an LFO on a block input."""
    def play(self, source: _AudioSample, /) -> None:
        """Set the stream to filter, replacing the last one."""
    def stop(self) -> None:
        """Forget the source. The node then hands out silence."""
    def clear(self) -> None:
        """Empty the filter's memory, which stops a ringing tail."""
    def deinit(self) -> None:
        """Release the node. Later calls other than `deinit` raise
        `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class AllPass:
    """A cascade of first-order all-pass stages.

    ``frequency`` really is the frequency at which one stage's phase passes
    minus 90 degrees, so nothing has to be pre-warped. With ``mix`` at 0.5 the
    cascade sums with the dry signal into the notches a script phaser makes,
    and that is where they are deepest.

    Every argument is a keyword. ``frequency``, ``feedback`` and ``mix`` are
    block inputs, as for `Biquad`. ``stages`` sizes the node's state, so it can
    only be given here.

    Args:
        stages: How many stages, 1 to `MAX_STAGES`. The default is 4.
        frequency: The frequency in Hz at which one stage reaches minus 90
            degrees. The default is 1000.
        feedback: Output fed back to the input, bounded to plus or minus 0.99.
            The default is 0.
        mix: A crossfade: 0 is a wire, 1 is the all-pass cascade alone. The
            default is 1.
        sample_rate: Frames per second. The default is 48000.
        channel_count: 1 or 2. The default is 2.
        buffer_size: Bytes in each block, as for `Biquad`.

    Raises:
        ValueError: ``stages`` is out of range, ``channel_count`` is not 1 or
            2, ``sample_rate`` is below 1, or ``buffer_size`` is not whole
            frames from one to 256.
    """

    def __init__(
        self,
        *,
        stages: int = 4,
        frequency: _BlockInput = 1000.0,
        feedback: _BlockInput = 0.0,
        mix: _BlockInput = 1.0,
        sample_rate: int = 48000,
        channel_count: int = 2,
        buffer_size: int | None = None,
    ) -> None: ...
    frequency: _BlockInput
    """The frequency in Hz at which one stage's phase passes minus 90 degrees."""
    feedback: _BlockInput
    """Output fed back to the input, bounded to plus or minus 0.99."""
    mix: _BlockInput
    """The crossfade from the dry signal (0) to the cascade (1)."""
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    @property
    def playing(self) -> bool:
        """Whether a source is set with `play`."""
    @property
    def stages(self) -> int:
        """How many stages the cascade has."""
    @property
    def coefficient(self) -> float:
        """The coefficient of each stage at the settings in force. Reading it
        does not advance an LFO on a block input."""
    def play(self, source: _AudioSample, /) -> None:
        """Set the stream to filter, replacing the last one."""
    def stop(self) -> None:
        """Forget the source. The node then hands out silence."""
    def clear(self) -> None:
        """Empty the filter's memory, which stops a ringing tail."""
    def deinit(self) -> None:
        """Release the node. Later calls other than `deinit` raise
        `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


class Waveshaper:
    """A waveshaper with oversampling, played like any audio sample.

    The shaping happens at ``oversample`` times the sample rate, between a
    matched pair of polyphase all-pass half-bands. It hands out 256 frames at
    a time and renders 16-bit audio. Every option is a keyword. ``curve``,
    ``sample_rate``, ``channel_count`` and ``oversample`` are fixed when the
    node is made, except that `set` can replace the curve. The rest can be
    given here or to `set`.

    ``curve`` is signed 16-bit samples (Q15) of at least two points,
    spanning -1 to +1 of input. Compute it once on a desktop and ship it as
    data; never rebuild it on a board, whose float is single precision where
    the desktop's is double. The node copies it.

    A curve that reaches the rails has a ceiling of its own, because the
    decimator can ring past the rails on a hard edge. Keep
    ``post_gain * max(abs(curve))`` at or below about 0.74 and put the rest
    of the level you want on a mixer voice after this node.

    The ``mix`` and ``post_gain`` of a playing node walk to a new value in a
    straight line over 20 ms instead of stepping, so turning one in a single
    call does not click. A node that has not played yet, or has just been
    cleared, takes them at once.

    Args:
        curve: The transfer curve: a buffer of signed 16-bit values, at
            least two points. Required.
        sample_rate: Frames per second. The default is 48000.
        channel_count: 1 or 2. The default is 2.
        oversample: 1, 2, 4 or 8. The default is 4. The oversampling adds a
            group delay of about 0, 2.2, 3.3 and 3.9 base-rate samples for
            those factors, for a component that has to report its latency.
        pre_gain: The drive knob: a gain into the normalised curve, -1000 to
            1000, clamped. The default is 1.
        bias: Moves the operating point, -1.0 to 1.0, clamped. The default
            is 0.
        post_gain: A gain after the curve, -1000 to 1000, clamped. The
            default is 1.
        mix: A crossfade, 0.0 to 1.0, clamped. 0 is the dry signal and 1 the
            shaped one. The default is 1.
        hysteresis: How much memory the curve has, 0.0 to 1.0, clamped.
            At 0, the default, there is none. Above 0 a slow signal in and
            out traces two paths and encloses an area.
        hysteresis_width: The half-width of that loop as a fraction of full
            scale at the input, 0.0 to 0.5, clamped. The default is 0.02.
        hysteresis_bias: How the width is split between the rising and
            falling branches, -1.0 to 1.0, clamped. The default is 0.

    Raises:
        ValueError: ``curve`` is missing, shorter than two points or not a
            whole number of 16-bit values; ``channel_count`` is not 1 or 2;
            or ``oversample`` is not 1, 2, 4 or 8.
        TypeError: An unknown option was given.
        MemoryError: The curve does not fit.
    """

    def __init__(
        self,
        *,
        curve: bytes | bytearray | memoryview,
        sample_rate: int = 48000,
        channel_count: int = 2,
        oversample: int = 4,
        pre_gain: float = 1.0,
        bias: float = 0.0,
        post_gain: float = 1.0,
        mix: float = 1.0,
        hysteresis: float = 0.0,
        hysteresis_width: float = 0.02,
        hysteresis_bias: float = 0.0,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    def stop(self) -> None:
        """Let go of the source. The node keeps handing out silence, and what
        it holds (a tail, a held level) carries on from there."""
    @property
    def playing(self) -> bool:
        """Whether a source is playing."""
    def play(self, source: _AudioSample, /) -> None:
        """Set the stream to shape, replacing the last one."""
    def set(
        self,
        *,
        curve: bytes | bytearray | memoryview = ...,
        pre_gain: float = ...,
        bias: float = ...,
        post_gain: float = ...,
        mix: float = ...,
        hysteresis: float = ...,
        hysteresis_width: float = ...,
        hysteresis_bias: float = ...,
    ) -> None:
        """Change options while the node plays. All the options given change
        together or not at all. ``sample_rate``, ``channel_count`` and
        ``oversample`` are accepted and ignored, because they are fixed when
        the node is made.

        Args:
            curve: A new transfer curve, as for the constructor.
            pre_gain: As for the constructor.
            bias: As for the constructor.
            post_gain: As for the constructor.
            mix: As for the constructor.
            hysteresis: As for the constructor.
            hysteresis_width: As for the constructor.
            hysteresis_bias: As for the constructor.

        Raises:
            ValueError: ``curve`` is shorter than two points or not a whole
                number of 16-bit values.
            TypeError: An unknown option was given.
        """
    def clear(self) -> None:
        """Empty the oversampling stages and put the hysteresis memory back
        to the start."""
    def recentre(self) -> bool:
        """Settle the node on its operating point after silence.

        Once every channel's input has been exactly zero for a whole block,
        this puts the hysteresis memory where a silent input would hold it,
        and moves the decimator's memories to match, so the output steps to
        the curve's answer at the operating point at once instead of ringing
        down from the old position. Under signal it does nothing.

        Returns:
            True if it moved anything, False under signal.
        """
    def deinit(self) -> None:
        """Release the node and let go of its source. Every later use
        raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class SampleHold:
    """A zero-order hold in which ``num`` source frames carry ``den`` new
    values.

    So 26040 Hz at 48 kHz is 400 over 217, and it is exact: one frame in, one
    frame out, at the source's own rate, channels and bit depth, with an
    integer accumulator that cannot drift however long the render runs. When
    ``num`` equals ``den`` the node is a wire, byte for byte. Its `latency` is
    0: what a hold displaces is an event landing on a frame it drops, up to
    ``ceil(num / den) - 1`` frames, which is the effect and for the caller to
    report.

    It reads mono or stereo audio of 8 or 16 bits.

    Args:
        source: The audio to hold.
        num: Source frames in the ratio, 1 or more.
        den: New values in the ratio, 1 or more and no more than ``num``,
            because a hold cannot invent frames. ``num`` can be up to 2**30.

    Raises:
        ValueError: The ratio is not whole numbers with ``den <= num``, or
            the source is not 1 or 2 channels of 8 or 16 bits.
        TypeError: ``source`` is not an audio source.
    """

    def __init__(self, source: _AudioSample, num: int = 1, den: int = 1) -> None: ...
    sample_rate: int
    """Frames per second, the source's to begin with. Writable, to 1 or
    more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits, the source's."""
    @property
    def channel_count(self) -> int:
        """Number of channels, the source's."""
    @property
    def num(self) -> int:
        """Source frames in the ratio."""
    @property
    def den(self) -> int:
        """New values in the ratio."""
    @property
    def latency(self) -> int:
        """Frames of delay the node adds: always 0."""
    def stop(self) -> None:
        """Let go of the source. The node keeps handing out silence, and what
        it holds (a tail, a held level) carries on from there."""
    @property
    def playing(self) -> bool:
        """Whether a source is playing."""
    def play(self, source: _AudioSample, /) -> None:
        """Hold a new source, and start the hold over.

        Raises:
            ValueError: The source's bit depth or channel count is not the
                one this node was made with.
        """
    def set(self, num: int, den: int) -> None:
        """Move the ratio while the node plays, as for the constructor.

        Raises:
            ValueError: The ratio is not whole numbers with ``den <= num``.
        """
    def clear(self) -> None:
        """Start the hold over."""
    def deinit(self) -> None:
        """Release the node and let go of its source. Every later use
        raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


class Ladder:
    """A four-pole transistor ladder low-pass filter, played like any audio
    sample.

    It hands out 256 frames at a time, or fewer with ``buffer_size``, and
    renders 16-bit audio. Every option is a keyword. ``sample_rate``,
    ``channel_count`` and ``buffer_size`` can only be given here; the rest can
    be given here or to `set`.

    Args:
        sample_rate: Frames per second, 1 or more. The default is 48000.
        channel_count: 1 or 2. The default is 2.
        buffer_size: Bytes in each block, a whole number of frames from one
            frame to 256. None, the default, is 256 frames.
        cutoff_hz: Where the filter turns over, in Hz. The default is 1000.
            It is held between 1 Hz and just under half the sample rate.
        resonance: Feedback around the loop, 0.0 to 4.2, clamped. The default
            is 0. At 4 the loop sustains a tone at the cutoff; a little past
            it is where a ladder is usually played.
        drive: A linear gain into the loop, 0.0 to 64.0, clamped, where 1 is
            unity. The default is 1.
        poles: Which stage the output is tapped from, 1 to 4, which is 6,
            12, 18 or 24 dB an octave above the cutoff. The default is 4.
            The feedback comes from the fourth stage at every tap.
        passband_comp: How much of the passband the feedback takes away to
            give back, 0.0 to 1.0, clamped. At a resonance of 4 the whole
            band below the cutoff is 14 dB down; 1 gives all of it back.
            The default is 0, which leaves the filter as the circuit behaves.
        oversample: 1 or 2. At 2, the default, the filter runs at twice the
            rate, so fewer of the harmonics it makes fold back above Nyquist.
        mix: A crossfade, 0.0 to 1.0, clamped. 0 is a wire and 1 is the
            filter. This is not the 0 to 2 scale of `audiodelays.Echo`. The
            default is 1.
        cutoff_octaves: How many octaves a full-scale `modulate` input moves
            the cutoff, of either sign. The default is 10.
        ramp_ms: How long a change of ``cutoff_hz``, ``resonance``,
            ``drive``, ``passband_comp`` or ``mix`` takes to arrive, 0 to
            1000 ms, clamped. The cutoff walks evenly in pitch and the rest
            in a straight line, a step every 8 frames, so a jump does not
            click. A change during a walk turns from where the walk stands.
            The default is 0, which lands a change at the next block.
            ``poles`` and ``oversample`` always land at once.
        cutoff: A stream to read the cutoff from, as for `modulate`.

    Raises:
        ValueError: ``sample_rate`` is less than 1, ``channel_count`` is not
            1 or 2, or ``buffer_size`` is not whole frames up to 256.
        TypeError: An unknown option was given.
    """

    def __init__(
        self,
        *,
        sample_rate: int = 48000,
        channel_count: int = 2,
        buffer_size: int | None = None,
        cutoff_hz: float = 1000.0,
        resonance: float = 0.0,
        drive: float = 1.0,
        poles: int = 4,
        passband_comp: float = 0.0,
        oversample: int = 2,
        mix: float = 1.0,
        cutoff_octaves: float = 10.0,
        ramp_ms: float = 0.0,
        cutoff: _AudioSample | None = None,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    def stop(self) -> None:
        """Let go of the source. The node keeps handing out silence, and what
        it holds (a tail, a held level) carries on from there."""
    @property
    def playing(self) -> bool:
        """Whether a source is playing."""
    def play(self, source: _AudioSample, /) -> None:
        """Set the stream to filter, replacing the last one."""
    def set(
        self,
        *,
        cutoff_hz: float = ...,
        resonance: float = ...,
        drive: float = ...,
        poles: int = ...,
        passband_comp: float = ...,
        oversample: int = ...,
        mix: float = ...,
        cutoff_octaves: float = ...,
        ramp_ms: float = ...,
    ) -> None:
        """Change options while the filter plays.

        The cutoff moves once a block, which is plenty for an envelope or a
        knob; with ``ramp_ms`` set, a move walks there over that long instead
        of landing at the next block. Swept by an audio-rate signal that way, it is heard as a
        staircase, a buzz at the block rate; use `modulate` for that. All the
        options given change together or not at all.

        Args:
            cutoff_hz: As for the constructor.
            resonance: As for the constructor.
            drive: As for the constructor.
            poles: As for the constructor.
            passband_comp: As for the constructor.
            oversample: As for the constructor.
            mix: As for the constructor.
            cutoff_octaves: As for the constructor.
            ramp_ms: As for the constructor.

        Raises:
            TypeError: An unknown option was given.
        """
    def modulate(self, *, cutoff: _AudioSample | None) -> None:
        """Read the cutoff from a stream, every sample.

        For an input at ``v`` of full scale the cutoff is
        ``cutoff_hz * 2 ** (v * cutoff_octaves)``, so filter FM sounds like
        filter FM. Only the first channel of a stereo input is read. An input
        of zero, or none at all, leaves the filter exactly as ``cutoff_hz``
        sets it.

        Args:
            cutoff: The stream, mono or stereo, or None to disconnect it.

        Raises:
            TypeError: An input other than ``cutoff`` was named.
            ValueError: The stream is not mono or stereo.
        """
    def clear(self) -> None:
        """Empty the integrators. This stops a tone the loop is sustaining."""
    def deinit(self) -> None:
        """Release the filter and let go of its source. Every later use
        raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


DYN_COMPRESS: int
"""A mode: turn down what is above the threshold, by ``ratio``. This is 0."""
DYN_LIMIT: int
"""A mode: stop the level at the threshold. This is 1."""
DYN_EXPAND: int
"""A mode: turn down what is below the threshold, by ``ratio``. This is 2."""
DYN_GATE: int
"""A mode: shut off what is below the threshold. This is 3."""
DYN_TRANSIENT: int
"""A mode: reshape the start and the body of notes, by ``attack_gain_db`` and
``sustain_gain_db``. This is 4."""


class Dynamics:
    """A compressor, limiter, expander, gate or transient shaper.

    The mode is the one positional argument; everything else is a keyword.

    Args:
        mode: One of `DYN_COMPRESS`, `DYN_LIMIT`, `DYN_EXPAND`, `DYN_GATE`
            and `DYN_TRANSIENT`. The default is `DYN_COMPRESS`.
        sample_rate: Frames per second. The default is 48000.
        channel_count: 1 or 2. The default is 2.
        threshold_db: The level in dB where the effect starts, for
            every mode. The default is -24.
        ratio: The compression or expansion ratio, 1 or more (lower
            values are 1). The default is 4.
        knee_db: The width of the soft knee around the threshold, in
            dB, 0 or more. The default is 6.
        makeup_db: Gain added after the effect, in dB. A change walks
            to its new value over 20 ms. The default is 0.
        attack_ms: How fast the detector follows a rise, in
            milliseconds. The default is 10.
        release_ms: How fast the detector follows a fall, in
            milliseconds. The default is 120.
        attack_gain_db: `DYN_TRANSIENT` only: the gain in dB for the
            start of a note. The default is 0.
        sustain_gain_db: `DYN_TRANSIENT` only: the gain in dB for the
            body of a note. The default is 0.
        sidechain_hz: A high-pass corner in Hz on the signal the
            detector hears, so low notes do not pump the gain. 0 or
            less is off, the default.
        lookahead_ms: How far ahead of the output the detector looks,
            in milliseconds, 0 to 50. It adds that much latency. The
            default is 0.
        true_peak: How the detector finds peaks between samples. 0 or
            False reads the samples; 1 or True estimates the peak with
            a half-band filter; 2 or more reconstructs it at four
            times the rate. The default is 0.
        transient_fast_attack_ms: `DYN_TRANSIENT`: the fast envelope's
            attack time, in milliseconds. The default is 1.
        transient_fast_release_ms: `DYN_TRANSIENT`: the fast
            envelope's release time, in milliseconds. The default is
            50.
        transient_slow_attack_ms: `DYN_TRANSIENT`: the slow envelope's
            attack time, in milliseconds. The default is 25.
        transient_slow_release_ms: `DYN_TRANSIENT`: the slow
            envelope's release time, in milliseconds. The default is
            300.
        detector: What the detector measures: ``'peak'`` or ``'rms'``,
            or 0 or 1 for the same. The default is ``'peak'``.
        rms_ms: The averaging window of the RMS detector, in
            milliseconds. The default is 10.
        feedback_detector: Have the detector read the previous output
            frame instead of the input, the feedback arrangement of
            classic hardware compressors. The default is off.
        sidechain_lp_hz: A low-pass corner in Hz on the signal the
            detector hears, which with ``sidechain_hz`` makes a band.
            0 or less is off, the default.
        sidechain_poles: How steep the key band's filters are: 1 pole
            (6 dB an octave) or 2 (12). The default is 1.
        key_listen: Put the detector's signal on the output instead of
            the audio, as a gate's Key Listen switch does. The default
            is off.
        depth_db: The floor `DYN_EXPAND` and `DYN_GATE` pull the level
            down to, in dB, zero or below. A positive value, the
            default, leaves it unset: -60 dB for the expander and -80
            dB for the gate.
        hold_ms: `DYN_GATE`: how long the gate holds open after the
            level falls below the threshold, in milliseconds, which
            makes the gate's envelope four-stage. 0 is no hold, the
            default.
        hysteresis_db: `DYN_GATE`: the gap in dB between the level
            that opens the gate and the one that closes it. The
            default is 0.
        relative_threshold: Drive the gain computer by the key band's
            level minus the full-band level, so a fixed spectral
            balance gets the same reduction wherever it sits in the
            level range. The default is off.
        program_attack: Scale the attack by how far the level
            overshoots the envelope, so a bigger overshoot is caught
            faster. The default is off.
        transient_dual: `DYN_TRANSIENT`: apply the attack and sustain
            gains together, the sustain section reading its own,
            slower pair of envelopes. The default is off.
        sustain_fast_attack_ms: `DYN_TRANSIENT`, with
            ``transient_dual``: the sustain section's fast attack, in
            milliseconds. The default is 1.
        sustain_fast_release_ms: `DYN_TRANSIENT`, with
            ``transient_dual``: the sustain section's fast release, in
            milliseconds. The default is 200.
        sustain_slow_attack_ms: `DYN_TRANSIENT`, with
            ``transient_dual``: the sustain section's slow attack, in
            milliseconds. The default is 25.
        sustain_slow_release_ms: `DYN_TRANSIENT`, with
            ``transient_dual``: the sustain section's slow release, in
            milliseconds. The default is 1200.
        slow_hold_ms: `DYN_TRANSIENT`: how long the slow envelope
            holds its peak before it releases, in milliseconds. 0 is
            no hold, the default.
        gain_smooth_ms: Smooth the computed gain with a one-pole
            filter of this time, in milliseconds. 0 or less is off,
            the default.
        feedback_gain_corrected: With ``feedback_detector`` in
            `DYN_COMPRESS`, make the loop land on the ratio you asked
            for. Off, the loop reduces its own input and settles near
            2:1 whatever the ratio. The default is off.

    Raises:
        ValueError: ``channel_count`` is not 1 or 2, or ``detector`` is not
            ``'peak'`` or ``'rms'``.
        TypeError: An unknown option was given.
    """

    def __init__(
        self,
        mode: int = 0,
        /,
        *,
        sample_rate: int = 48000,
        channel_count: int = 2,
        threshold_db: float = ...,
        ratio: float = ...,
        knee_db: float = ...,
        makeup_db: float = ...,
        attack_ms: float = ...,
        release_ms: float = ...,
        attack_gain_db: float = ...,
        sustain_gain_db: float = ...,
        sidechain_hz: float = ...,
        lookahead_ms: float = ...,
        true_peak: float = ...,
        transient_fast_attack_ms: float = ...,
        transient_fast_release_ms: float = ...,
        transient_slow_attack_ms: float = ...,
        transient_slow_release_ms: float = ...,
        detector: str | float = ...,
        rms_ms: float = ...,
        feedback_detector: bool = ...,
        sidechain_lp_hz: float = ...,
        sidechain_poles: float = ...,
        key_listen: bool = ...,
        depth_db: float = ...,
        hold_ms: float = ...,
        hysteresis_db: float = ...,
        relative_threshold: bool = ...,
        program_attack: bool = ...,
        transient_dual: bool = ...,
        sustain_fast_attack_ms: float = ...,
        sustain_fast_release_ms: float = ...,
        sustain_slow_attack_ms: float = ...,
        sustain_slow_release_ms: float = ...,
        slow_hold_ms: float = ...,
        gain_smooth_ms: float = ...,
        feedback_gain_corrected: bool = ...,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    def stop(self) -> None:
        """Let go of the source. The node keeps handing out silence, and what
        it holds (a tail, a held level) carries on from there."""
    @property
    def playing(self) -> bool:
        """Whether a source is playing."""
    def play(self, source: _AudioSample, /) -> None:
        """Set the stream to process, replacing the last one."""
    def key(self, source: _AudioSample | None, /) -> None:
        """Set the key signal the detector listens to instead of the stream
        itself, or None to go back to the stream. The key has to match the
        stream's channel count."""
    def set(
        self,
        *,
        sample_rate: int = ...,
        channel_count: int = ...,
        threshold_db: float = ...,
        ratio: float = ...,
        knee_db: float = ...,
        makeup_db: float = ...,
        attack_ms: float = ...,
        release_ms: float = ...,
        attack_gain_db: float = ...,
        sustain_gain_db: float = ...,
        sidechain_hz: float = ...,
        lookahead_ms: float = ...,
        true_peak: float = ...,
        transient_fast_attack_ms: float = ...,
        transient_fast_release_ms: float = ...,
        transient_slow_attack_ms: float = ...,
        transient_slow_release_ms: float = ...,
        detector: str | float = ...,
        rms_ms: float = ...,
        feedback_detector: bool = ...,
        sidechain_lp_hz: float = ...,
        sidechain_poles: float = ...,
        key_listen: bool = ...,
        depth_db: float = ...,
        hold_ms: float = ...,
        hysteresis_db: float = ...,
        relative_threshold: bool = ...,
        program_attack: bool = ...,
        transient_dual: bool = ...,
        sustain_fast_attack_ms: float = ...,
        sustain_fast_release_ms: float = ...,
        sustain_slow_attack_ms: float = ...,
        sustain_slow_release_ms: float = ...,
        slow_hold_ms: float = ...,
        gain_smooth_ms: float = ...,
        feedback_gain_corrected: bool = ...,
    ) -> None:
        """Change options while the node plays.

        Takes the same options as the constructor. All of them change together
        or not at all, and a change to ``lookahead_ms`` or ``channel_count``
        allocates what it needs before anything changes.

        Raises:
            ValueError: As for the constructor.
            TypeError: An unknown option was given.
        """
    def gain_reduction_db(self) -> float:
        """How much the node is turning the level down now, in dB, for a meter."""
    def deinit(self) -> None:
        """Release the node. Later calls other than `deinit` raise
        `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...
