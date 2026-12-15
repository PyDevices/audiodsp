# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Add delay, reverberation and impulse responses to audio."""

from types import TracebackType
from typing import Protocol, Self, Sequence

_BlockInput = float | object | None

__version__: str
"""The audiodsp package version."""
__revision__: str
"""The source revision used to build audiodsp."""


class _AudioSample(Protocol):
    @property
    def sample_rate(self) -> int: ...
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...

class Flanger:
    """Sweep a short delay with the same controls as `audiodelays.Flanger`.

    Set `mix_ramp` to smooth changes in the balance between dry and delayed audio.
    """

    def __init__(
        self,
        *,
        max_delay_ms: int = 10,
        min_delay_ms: _BlockInput = ...,
        rate: _BlockInput = ...,
        depth: _BlockInput = ...,
        feedback: _BlockInput = ...,
        mix: _BlockInput = ...,
        invert: bool = False,
        buffer_size: int = 512,
        sample_rate: int = 8000,
        bits_per_sample: int = 16,
        samples_signed: bool = True,
        channel_count: int = 1,
    ) -> None: ...
    min_delay_ms: _BlockInput
    rate: _BlockInput
    depth: _BlockInput
    feedback: _BlockInput
    mix: _BlockInput
    mix_ramp: int
    """Frames per linear change of `mix`, from 0 to 96000. At 0 (the default)
    a change takes effect on the next block. The first block after construction
    or reset always uses the current mix immediately."""
    invert: bool
    sample_rate: int
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...
    @property
    def lfo_value(self) -> float: ...
    @property
    def playing(self) -> bool: ...
    def play(self, sample: _AudioSample, *, loop: bool = False) -> Self: ...
    def stop(self) -> None: ...
    def deinit(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class FeedbackDelay:
    """A delay with a processed feedback loop.

    Every argument is a keyword. ``sample_rate``, ``max_delay_ms`` and
    ``channel_count`` size the delay line and the audio, so they can only be
    given here; every other option can be changed with `set`. A keyword that
    is not one of these raises `TypeError`.

    Args:
        sample_rate: Frames per second. The default is 48000.
        max_delay_ms: The longest delay in milliseconds, above 0. It sizes the
            line. The default is 250.
        channel_count: 1 or 2. The default is 2.
        delay_ms: The delay in milliseconds, clamped to the line. The default
            is half of ``max_delay_ms``. Give this or ``delay_frames``, not
            both.
        delay_frames: The delay in frames, read exactly that many frames back.
            At 44.1 and 22.05 kHz some whole frames have no ``delay_ms`` that
            lands on them, so a lossless repeat at those rates needs this.
        feedback: How much of each repeat feeds back, 0.0 to 0.99 (clamped).
            The default is 0.4.
        mix: The wet level, 0.0 to 2.0, clamped. The dry stays at unity until
            1.0, as for `audiodelays.Echo`, so 0.3 is the dry plus 30 percent
            wet and 2.0 is the wet alone. The default is 0.3.
        damping_hz: A low-pass in the loop at this corner, in Hz, that darkens
            each repeat. 0 takes the filter out, the default.
        cut_hz: A high-pass in the loop at this corner, in Hz, that thins each
            repeat. 0 takes the filter out, the default.
        wow_hz: The rate of the delay-time wobble, in Hz. 0 is none, the
            default.
        wow_depth_ms: How far the wobble moves the delay, 0 to 1000
            milliseconds. A change ramps over ``wow_depth_ramp_ms``. The
            default is 0.
        wow_depth_ramp_ms: How long a change of ``wow_depth_ms`` takes to land,
            0 to 60000 milliseconds. The default is 20.
        wow_shape: One period of the wobble as int16 Q15 samples, a
            power-of-two count from 2 to 4096, or None for the built-in sine.
            The default is None.
        wow_am_depth: How far the wobble also dips the wet gain, 0.0 to 1.0.
            It never boosts. The default is 0.
        cross_feed: How much of each repeat goes to the other channel, 0.0 to
            1.0. The default is 0.
        loop_drive: The soft-clip in the loop, 0.0 to 1.0. The default is 0.
        input_pan: Where the input goes: -1.0 sends both channels into the left
            line, 1.0 into the right, 0.0 leaves each on its own. Hard over
            sends the average of the two channels. With ``cross_feed`` it makes
            a ping-pong. The default is 0.
        delay_slew: How fast the read head walks to a new ``delay_ms``, in
            seconds of delay per second, 0 to 64. 0 jumps, the default.
        loop_semitones: How far each pass through the loop shifts the pitch,
            -24 to 24 semitones, clamped. 0 is off, the default.
        loop_window_ms: The crossfade window of the loop's pitch shifter, 1 to
            250 milliseconds, clamped. The default is 25.

    Raises:
        ValueError: ``max_delay_ms`` is not above 0, ``channel_count`` is not
            1 or 2, or ``wow_shape`` is not a power-of-two count from 2 to
            4096 int16 samples.
        TypeError: An unknown option was given, or both ``delay_ms`` and
            ``delay_frames``.
    """

    def __init__(
        self,
        *,
        sample_rate: int = 48000,
        max_delay_ms: float = 250.0,
        channel_count: int = 2,
        delay_ms: float = ...,
        delay_frames: float = ...,
        feedback: float = 0.4,
        mix: float = 0.3,
        damping_hz: float = 0.0,
        cut_hz: float = 0.0,
        wow_hz: float = 0.0,
        wow_depth_ms: float = 0.0,
        wow_depth_ramp_ms: float = 20.0,
        wow_shape: bytes | bytearray | memoryview | None = None,
        wow_am_depth: float = 0.0,
        cross_feed: float = 0.0,
        loop_drive: float = 0.0,
        input_pan: float = 0.0,
        delay_slew: float = 0.0,
        loop_semitones: float = 0.0,
        loop_window_ms: float = 25.0,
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
        """Set the stream to delay, replacing the last one."""
    def set(
        self,
        *,
        delay_ms: float = ...,
        delay_frames: float = ...,
        feedback: float = ...,
        mix: float = ...,
        damping_hz: float = ...,
        cut_hz: float = ...,
        wow_hz: float = ...,
        wow_depth_ms: float = ...,
        wow_depth_ramp_ms: float = ...,
        wow_shape: bytes | bytearray | memoryview | None = ...,
        wow_am_depth: float = ...,
        cross_feed: float = ...,
        loop_drive: float = ...,
        input_pan: float = ...,
        delay_slew: float = ...,
        loop_semitones: float = ...,
        loop_window_ms: float = ...,
    ) -> None:
        """Change options while the node plays, with the meanings and ranges
        of the constructor's. All of them change together or not at all, so a
        bad keyword leaves the node as it was.

        Raises:
            ValueError: ``wow_shape`` is not a power-of-two count from 2 to
                4096 int16 samples.
            TypeError: An unknown option was given, or both ``delay_ms`` and
                ``delay_frames``. ``sample_rate``, ``max_delay_ms`` and
                ``channel_count`` are ignored here, not applied.
        """
    def clear(self) -> None:
        """Empty the line and every filter, which stops a ringing tail."""
    def deinit(self) -> None:
        """Release the node. Later calls other than `deinit` raise
        `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


class Tank:
    """A plate reverberator, played like any audio sample.

    Construction fixes the allocation: ``sample_rate``, ``channel_count`` and
    ``max_predelay_ms``. It also takes the network, ``delays`` and ``taps``.
    `set` moves every other option while the node plays and without emptying
    the lines; giving it ``delays`` or ``taps`` cuts a new network, which
    does empty them.
    Every filter is out of the path at zero, so a ``Tank()`` given nothing
    else is that network with nothing added to it.

    There is no latency from dry to wet. The tail reaches exact zero rather
    than sitting at one least significant bit, because every line write is a
    magnitude truncation, which is the standard cure for the limit cycles of
    a recirculating fixed-point network. When the source ends, the tail rings
    out on silence to that zero and the node rests, so a source played into
    it afterwards meets an empty plate. `audiospace.FeedbackDelay` and
    `audiospace.Convolver` do the same.

    ``delays`` is twelve line lengths in frames: the four input diffusers,
    then each tank half's modulated all-pass, delay, all-pass and delay. Each
    is at least 4. ``taps`` is four values per tap: the output channel (0 or
    1), the line (0 to 11), the offset in frames within that line and the
    gain, with at most 32 taps. Both default to Dattorro's published table,
    scaled from 29761 Hz to ``sample_rate``.

    Every argument is a keyword.

    Args:
        sample_rate: Frames per second, 1 or more. The default is 48000.
        channel_count: 1 or 2. The default is 2.
        max_predelay_ms: The longest pre-delay `predelay_ms` can ask for, in
            milliseconds, 0 or more. It sets how much memory the pre-delay
            line takes. The default is 200.
        delays: The twelve line lengths, in frames.
        taps: The output taps, a flat sequence of four numbers a tap.
        decay: How much of the tail comes round again, 0.0 to 0.999,
            clamped. The default is 0.5.
        diffusion: The all-pass coefficient of the diffusers, 0.0 to 0.9,
            clamped. The default is 0.75.
        damping_hz: A low-pass in the tank's loop, in Hz. 0, the default,
            is out of the path.
        bandwidth_hz: A low-pass on the input, in Hz. 0, the default, is out
            of the path.
        low_cut_hz: A high-pass on the input, in Hz. 0, the default, is out
            of the path.
        predelay_ms: Delay before the reverb, in milliseconds, held between
            0 and ``max_predelay_ms``. The default is 0.
        mod_depth_ms: How far the modulated all-passes move, in
            milliseconds, 0 to 100, clamped. The default is 0.
        mod_rate_hz: How fast they move, 0 to 100 Hz, clamped. The default
            is 0.
        drive: A saturation on the input, 0.0 to 1.0, clamped. The default
            is 0.
        width: The stereo width of the wet signal, 0.0 to 2.0, clamped. The
            default is 1.
        tone_db: A tilt of the wet signal, bright to dark, -24 to 24 dB,
            clamped: half the change up at the top and the same down at the
            bottom, pivoting at 1 kHz. A balance control, not a trim. The
            default is 0.
        mix: How much of the reverb is added, 0.0 to 2.0, clamped. It
            follows `audiodelays.Echo`: the dry signal stays at unity until
            1, and from there it fades out. The default is 0.3.

    Raises:
        ValueError: ``sample_rate`` is less than 1, ``channel_count`` is not
            1 or 2, ``max_predelay_ms`` is negative, ``delays`` is not
            twelve lengths of at least 4 frames that fit, or ``taps`` is not
            whole taps naming a channel, a line and an offset that exist.
        TypeError: An unknown option was given.
        MemoryError: The lines do not fit.
    """

    def __init__(
        self,
        *,
        sample_rate: int = 48000,
        channel_count: int = 2,
        max_predelay_ms: float = 200.0,
        delays: Sequence[int] | None = None,
        taps: Sequence[float] | None = None,
        decay: float = 0.5,
        diffusion: float = 0.75,
        damping_hz: float = 0.0,
        bandwidth_hz: float = 0.0,
        low_cut_hz: float = 0.0,
        predelay_ms: float = 0.0,
        mod_depth_ms: float = 0.0,
        mod_rate_hz: float = 0.0,
        drive: float = 0.0,
        width: float = 1.0,
        tone_db: float = 0.0,
        mix: float = 0.3,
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
        """Set the stream to reverberate, replacing the last one."""
    def set(
        self,
        *,
        delays: Sequence[int] = ...,
        taps: Sequence[float] = ...,
        decay: float = ...,
        diffusion: float = ...,
        damping_hz: float = ...,
        bandwidth_hz: float = ...,
        low_cut_hz: float = ...,
        predelay_ms: float = ...,
        mod_depth_ms: float = ...,
        mod_rate_hz: float = ...,
        drive: float = ...,
        width: float = ...,
        tone_db: float = ...,
        mix: float = ...,
    ) -> None:
        """Change options while the tank plays, without emptying the lines.

        Giving ``delays`` or ``taps`` cuts a new network, which does empty
        every line and filter. All the options given change together or not
        at all.

        Args:
            delays: As for the constructor.
            taps: As for the constructor.
            decay: As for the constructor.
            diffusion: As for the constructor.
            damping_hz: As for the constructor.
            bandwidth_hz: As for the constructor.
            low_cut_hz: As for the constructor.
            predelay_ms: As for the constructor.
            mod_depth_ms: As for the constructor.
            mod_rate_hz: As for the constructor.
            drive: As for the constructor.
            width: As for the constructor.
            tone_db: As for the constructor.
            mix: As for the constructor.

        Raises:
            TypeError: An unknown option was given, or one of
                ``sample_rate``, ``channel_count`` or ``max_predelay_ms``,
                which are fixed when the node is made.
            ValueError: ``delays`` or ``taps`` are not valid, as for the
                constructor.
        """
    def clear(self) -> None:
        """Empty every line and every filter."""
    def deinit(self) -> None:
        """Release the node and let go of its source. Every later use
        raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


FRAMES: int
"""Frames in one block, and the size of one partition: 256."""
MAX_PARTITIONS: int
"""The most partitions an impulse can take: 512, so impulses up to
``MAX_PARTITIONS * FRAMES`` frames long."""


class Convolver:
    """Convolves a stream with an impulse response, played like any audio
    sample.

    The tail keeps ringing after the source ends, so a room rings out. A
    convolver with nothing loaded passes its input through. The capacity for
    the impulse is fixed when the convolver is made, because something
    downstream may already be pulling from it: size it with ``max_taps``, or
    give an ``impulse`` to size it from.

    Args:
        impulse: Optional. The impulse response, as signed 16-bit samples,
            interleaved when ``impulse_channels`` is 2. If given, it is
            loaded now.
        impulse_channels: Channels in ``impulse``: 1, which is shared by both
            audio channels, or 2, which gives each channel its own.
        sample_rate: Frames per second.
        max_taps: The longest impulse, in frames, that `load` and `synthesize`
            can later bring. The default is the length of ``impulse``, or 4096
            frames when there is none. A longer ``impulse`` raises it.
        ir_channels: Channels the stored impulse has, 1 or 2. The default is
            ``impulse_channels``.
        gain: A linear gain on ``impulse`` as it is loaded. The default is 1.0.
        mix: Wet and dry balance, 0.0 to 1.0, clamped, where the dry stays at
            unity until 0.5 and the wet is already at full level there, as
            in `audiofreeverb`. The default is 0.5.
        channel_count: Audio channels, 1 or 2.
        wet_gain: A linear gain on the wet signal alone, 0.0 to 4.0, clamped.
            The default is 1.0.

    Raises:
        ValueError: A channel count is out of range, ``impulse`` is not a
            whole number of 16-bit frames, or the impulse is too long.
    """

    def __init__(
        self,
        impulse: bytes | bytearray | memoryview | None = None,
        impulse_channels: int = 1,
        sample_rate: int = 48000,
        max_taps: int = 0,
        ir_channels: int = 0,
        gain: float | None = None,
        mix: float | None = None,
        channel_count: int = 2,
        wet_gain: float | None = None,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of audio channels: 1 or 2."""
    @property
    def taps(self) -> int:
        """The length of the loaded impulse in frames, rounded up to a whole
        number of partitions. 0 when nothing is loaded."""
    @property
    def latency(self) -> int:
        """Frames of delay the convolver adds: `FRAMES` once an impulse is
        loaded, 0 before, since an empty convolver passes its input through."""
    @property
    def room_peak_gain(self) -> float:
        """The most the last `synthesize` room brings a low full-scale input
        back, as a linear gain, before ``wet_gain``. A dark room gathers its
        energy low and reads high. 0.0 after `load` or before any
        `synthesize`."""
    def stop(self) -> None:
        """Let go of the source. The node keeps handing out silence, and what
        it holds (a tail, a held level) carries on from there."""
    @property
    def playing(self) -> bool:
        """Whether a source is playing."""
    def play(self, source: _AudioSample, /) -> None:
        """Set the stream to convolve, replacing the last one.

        Raises:
            ValueError: The stream's channel count differs from this node's.
        """
    def set(self, *, mix: float = ..., wet_gain: float = ...) -> None:
        """Change options while the node plays.

        Args:
            mix: As for the constructor.
            wet_gain: As for the constructor.

        Raises:
            TypeError: An unknown option was given.
        """
    def load(self, impulse: bytes | bytearray | memoryview, channels: int = 1, gain: float | None = None) -> None:
        """Load an impulse response while the node plays.

        Audio in flight is kept: the block being played crossfades from the
        old impulse to the new one, with no frame dropped or repeated. An empty
        impulse unloads it.

        Args:
            impulse: Signed 16-bit samples, interleaved when ``channels`` is 2.
            channels: Channels in ``impulse``, 1 or 2.
            gain: A linear gain applied as it is loaded. The default is 1.0.

        Raises:
            ValueError: ``channels`` is out of range, ``impulse`` is not a
                whole number of frames, or it is longer than ``max_taps``.
        """
    def synthesize(
        self,
        decay: float | None = None,
        damping_hz: float | None = None,
        predelay_ms: float | None = None,
        diffusion_ms: float | None = None,
        seed: int = 1,
    ) -> None:
        """Load a synthesized room: decaying noise, normalised to unit energy.
        The same arguments always give the same room, bit for bit, on every
        interpreter.

        Args:
            decay: The time the room takes to fall by 60 dB, in seconds. The
                default is 2.0.
            damping_hz: Rolls the tail's top off as it decays, in Hz. The
                default is 0.0, which leaves it bright.
            predelay_ms: Silence before the room starts, in milliseconds. The
                default is 0.0.
            diffusion_ms: Fades the tail in over this many milliseconds
                rather than starting it at full amplitude, so the room does
                not sound like a burst of noise. The default is 0.0.
            seed: Chooses the noise. Different seeds are different rooms.
        """
    def room_peak_gain_for(
        self,
        decay: float | None = None,
        damping_hz: float | None = None,
        predelay_ms: float | None = None,
        diffusion_ms: float | None = None,
        seed: int = 1,
    ) -> float:
        """The `room_peak_gain` that `synthesize` would give for the same
        arguments, worked out without loading anything. Set the wet level from
        it before calling `synthesize`, so the audio in flight fades to the
        new room at its new level.
        """
    def clear(self) -> None:
        """Empty the convolver's memory of past audio, so the room stops
        ringing."""
    def deinit(self) -> None:
        """Release the convolver and let go of its source. Every later use
        raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...
