# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Route, combine and convert audio streams."""

from types import TracebackType
from typing import Final, Protocol, Self

__version__: str
"""The audiodsp package version."""
__revision__: str
"""The source revision used to build audiodsp."""


GET_BUFFER_DONE: Final = 0
"""This is the last block."""
GET_BUFFER_MORE_DATA: Final = 1
"""More blocks follow."""
GET_BUFFER_ERROR: Final = 2
"""The read failed and there is no block."""


class _AudioSample(Protocol):
    @property
    def sample_rate(self) -> int: ...
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...

class _MixerVoice(Protocol):
    @property
    def playing(self) -> bool: ...
    level: float | object
    panning: float | object
    loop: bool
    def play(self, sample: _AudioSample, *, loop: bool = False) -> None: ...
    def stop(self, voice: int = 0) -> None: ...
    def end(self) -> None: ...

class Mixer:
    """Mix sources with the same arguments and voices as `audiomixer.Mixer`.

    Set `level_ramp` to smooth each voice's level and panning changes.
    """

    def __init__(
        self,
        *,
        voice_count: int = 2,
        buffer_size: int = 1024,
        channel_count: int = 2,
        bits_per_sample: int = 16,
        samples_signed: bool = True,
        sample_rate: int = 8000,
    ) -> None: ...
    level_ramp: int
    """Frames per level or pan change, from 0 (the default) to 16777216.
    At 0 the mixer waits for a zero crossing. A positive value gives a
    linear ramp, one step per stereo frame or pair of mono frames. The
    first level plays without a ramp. A new move starts at the current level."""
    @property
    def voice(self) -> tuple[_MixerVoice, ...]: ...
    @property
    def playing(self) -> bool: ...
    sample_rate: int
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...
    def play(self, sample: _AudioSample, *, voice: int = 0, loop: bool = False) -> Self: ...
    def stop_voice(self, voice: int = 0) -> None: ...
    def deinit(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class Splitter:
    """Fans one source out to parallel branches.

    The splitter reads the source once and keeps the audio in a ring of 8192
    frames, so the taps may be read at different paces, but a tap that falls
    further behind than the ring holds loses audio. Every tap exists from the
    start, because audio nobody has read yet is dropped.

    Args:
        source: The stream to read, mono or stereo.
        taps: How many taps to make, 1 to 4.

    Raises:
        ValueError: ``taps`` is out of range, or the source has more than two
            channels.
    """

    def __init__(self, source: _AudioSample, taps: int = 2) -> None: ...
    def tap(self, index: int, /) -> SplitterTap:
        """Return one of the taps.

        Raises:
            ValueError: ``index`` is not below the number of taps, or the
                splitter was deinitialised.
        """
    def clear(self) -> None:
        """Drop the audio that is buffered and unread, so every tap starts on
        the source's next frames. Use it after the source was read some other
        way, so the taps do not come back on stale audio."""
    def deinit(self) -> None:
        """Release the splitter and its taps, and let go of the source. Every
        later use raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class SplitterTap:
    """One branch of a `Splitter`: the same audio, as an audio sample.

    Make taps with `Splitter.tap`; they take no arguments of their own. The
    format is the source's, as signed 16-bit audio.
    """

    sample_rate: int
    """Frames per second, from the source."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    def deinit(self) -> None:
        """Release this tap. Every later use raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class MidSide:
    """Scales the difference between the left and right channels.

    At a width of 1.0 the output is the input exactly, so the node can stay in
    a chain that does not use it. A mono node copies its input, since a mono
    signal has no difference to scale. The node keeps no state and adds no
    latency.

    It also suits the drive classes. A nonlinearity applied to a stereo pair
    intermodulates its channels, so a saturator that wants to keep its image
    drives the mid and leaves the side alone.

    Args:
        source: The stream to process, or None to set it later with `play`.
            Its channel count must match this node's.
        width: 0.0 collapses the signal to mono, 1.0 leaves it as it is and
            2.0 doubles the difference. Values outside 0.0 to 2.0 are
            clamped. The default is 1.0.
        sample_rate: Frames per second.
        channel_count: 1 or 2.

    Raises:
        ValueError: ``channel_count`` is not 1 or 2, or the source's channel
            count differs.
    """

    def __init__(
        self,
        source: _AudioSample | None = None,
        width: float | None = None,
        sample_rate: int = 48000,
        channel_count: int = 2,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    def play(self, source: _AudioSample, /) -> None:
        """Replace the stream being processed.

        Raises:
            ValueError: The stream's channel count differs from this node's.
        """
    def set(self, *, width: float = ...) -> None:
        """Change an option while the node plays.

        Args:
            width: As for the constructor.

        Raises:
            TypeError: An option other than ``width`` was given.
        """
    def deinit(self) -> None:
        """Release the node and let go of its source. Every later use raises
        `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class Port:
    """A wire whose source can be changed while it plays.

    A port hands back its source's audio untouched and without copying it, and
    takes its format from the source it is made with. Hand a port to a player
    once, then `play` a different source into it to change what is heard,
    without touching the player.

    Args:
        source: The stream to pass through. It cannot be None.

    Raises:
        TypeError: ``source`` is not an audio sample.
        ValueError: ``source`` is None or was deinitialised.
    """

    def __init__(self, source: _AudioSample) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits, from the source."""
    @property
    def channel_count(self) -> int:
        """Number of channels, from the source."""
    @property
    def source(self) -> _AudioSample:
        """The stream the port is passing through now."""
    def play(self, sample: _AudioSample, *, loop: bool = False, after: int = 0) -> None:
        """Point the port at a different source. It takes effect between
        blocks, and the player does not need to stop.

        Args:
            sample: The stream to pass through from now on.
            loop: Ignored. It is accepted so a call written for another audio
                object works here.
            after: Frames to keep playing the current source first. The port
                switches at the start of the first pull after that many
                frames have played, which gives a level the old source is
                walking time to land. Until then `source` is still the old
                one, and another `play` replaces the switch that was waiting.
                A port nothing has pulled since it was pointed at what it
                plays switches at once, and so does ``after=0``.

        Raises:
            TypeError: ``sample`` is not an audio sample.
            ValueError: ``sample`` is None, ``after`` is negative, or the
                source's sample rate, channel count, bit depth or signedness
                differs from the port's.
        """
    def deinit(self) -> None:
        """Let go of the source and release the port; the source itself is
        not released. Every later use raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


class Multiply:
    """Multiplies a stream by a modulator, sample by sample.

    The output is the source blended toward the source times the modulator:
    ``mix`` 1.0 is the full product and 0.0 is the source untouched. With no
    modulator, or after the modulator has run dry, the source passes through
    unchanged rather than going silent. With no source, the node outputs
    silence and never reports itself finished.

    The source and the modulator must have this node's channel count. Output
    is 16-bit signed.

    Args:
        source: The stream to modulate, or None to set it later with `play`.
        modulator: The stream to multiply by, or None to set it later with
            `modulate`. A short looping table such as a sine in a
            `RawSample` is the usual choice.
        mix: Wet amount from 0.0 to 1.0, clamped. The default is 1.0.
        sample_rate: Frames per second.
        channel_count: 1 or 2.

    Raises:
        ValueError: ``channel_count`` is not 1 or 2, or a stream's channel
            count differs from it.
    """

    def __init__(
        self,
        source: _AudioSample | None = None,
        modulator: _AudioSample | None = None,
        mix: float | None = None,
        sample_rate: int = 48000,
        channel_count: int = 2,
    ) -> None: ...
    @property
    def sample_rate(self) -> int:
        """Frames per second."""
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
        """Replace the stream being modulated.

        Raises:
            ValueError: The stream's channel count differs from this node's.
        """
    def modulate(self, modulator: _AudioSample, /) -> None:
        """Replace the stream that multiplies the source.

        Raises:
            ValueError: The stream's channel count differs from this node's.
        """
    def set(self, *, mix: float = ...) -> None:
        """Change an option while the node plays.

        A move of ``mix`` on a playing node walks to the new value in a
        straight line over 20 ms instead of stepping, so it doesn't click.
        Before the first pull, or after a reset, it lands at once.

        Args:
            mix: Wet amount from 0.0 to 1.0, clamped.

        Raises:
            TypeError: An option other than ``mix`` was given.
        """
    def deinit(self) -> None:
        """Release the node and let go of its source and modulator. Every
        later use raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class SubOctave:
    """An analog-style octave divider.

    A Schmitt trigger watches the source for rising edges and two flip-flops
    halve the count, so the output is a square wave one or two octaves below
    the input's pitch, blended with the dry signal by ``mix``. It works best
    on a single note: filter a chord to its fundamental first.

    Args:
        source: The stream to divide, or None to set it later with `play`.
            Its channel count must match this node's.
        order: 1 for one octave down, 2 for two. Any value of 2 or more
            means 2.
        mix: How much of the divided signal replaces the dry signal, 0.0 to
            1.0, clamped. The default is 1.0.
        threshold: How far from zero the comparator's two thresholds sit, as
            a fraction of full scale, 0.0 to 1.0, clamped. Signal between
            them leaves the comparator where it is. 0.0 is a bare
            zero-crossing detector.
        hold_ms: Milliseconds after an accepted edge during which another is
            ignored, to keep noise from counting twice. Negative values mean 0.
        sample_rate: Frames per second, 1 or more.
        channel_count: 1 or 2.

    Raises:
        ValueError: ``channel_count`` is not 1 or 2, ``sample_rate`` is below
            1, or the source's channel count differs.
    """

    def __init__(
        self,
        source: _AudioSample | None = None,
        order: float | None = None,
        mix: float | None = None,
        threshold: float | None = None,
        hold_ms: float | None = None,
        sample_rate: int = 48000,
        channel_count: int = 2,
    ) -> None: ...
    @property
    def sample_rate(self) -> int:
        """Frames per second."""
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
        """Replace the stream being divided.

        Raises:
            ValueError: The stream's channel count differs from this node's.
        """
    def set(
        self,
        *,
        order: float = ...,
        mix: float = ...,
        threshold: float = ...,
        hold_ms: float = ...,
    ) -> None:
        """Change options while the node plays. The count keeps running, so a
        change never flips the output's polarity.

        Args:
            order: As for the constructor.
            mix: As for the constructor.
            threshold: As for the constructor.
            hold_ms: As for the constructor.

        Raises:
            TypeError: An unknown option was given.
        """
    def clear(self) -> None:
        """Reset the comparator and the dividers to where a new node starts."""
    def deinit(self) -> None:
        """Release the node and let go of its source. Every later use raises
        `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

def get_buffer(
    sample: _AudioSample,
    single_channel_output: bool = False,
    audio_channel: int = 0,
    /,
) -> tuple[int, memoryview | None]:
    """Read the next block of audio, optionally selecting one channel.

    Pass True for ``single_channel_output`` to request channel 0 or 1.

    Returns:
        ``(status, block)``. For `GET_BUFFER_DONE` and `GET_BUFFER_MORE_DATA`,
        the block is a copy you can keep across reads. Its `memoryview`
        indexes unsigned bytes even for signed or 16-bit audio. If a write
        accepts ``n`` bytes, retry with ``block[n:]``. For `GET_BUFFER_ERROR`
        the block is None.
    """

def reset_buffer(
    sample: _AudioSample,
    single_channel_output: bool = False,
    audio_channel: int = 0,
    /,
) -> None:
    """Reset the sample with the same channel selection as `get_buffer`."""

def get_structure(sample: _AudioSample, /) -> tuple[int, int, int, int]:
    """Return ``(single_buffer, samples_signed, max_buffer_length, spacing)``.

    The first two values say whether the source uses one buffer and whether
    its samples are signed. The maximum length counts bytes. The spacing
    between successive samples in the full block is 1.
    """

def remix_s16(
    source: bytes | bytearray | memoryview,
    src_channels: int,
    dst_channels: int,
    dest: bytearray | memoryview | None = None,
    /,
) -> bytearray | memoryview:
    """Convert interleaved 16-bit audio between mono and stereo.

    Args:
        source: Signed 16-bit samples, a whole number of frames.
        src_channels: The source's channel count, 1 or 2.
        dst_channels: The channel count wanted, 1 or 2.
        dest: A buffer to write into, at least as long as the result.
            Leave it out to get a new `bytearray`.

    Returns:
        ``dest``, or the new `bytearray` when ``dest`` was left out.

    Raises:
        ValueError: A channel count is not 1 or 2, ``source`` is not a whole
            number of frames, or ``dest`` is too small.
    """

def cast_into(dst: bytearray | memoryview, src: object, scale: float = 32767.0) -> None:
    """Convert a block of floats into 16-bit samples without allocating.

    Each value is multiplied by ``scale``, rounded half away from zero and
    saturated to the 16-bit range.

    Args:
        dst: Where to write: a buffer of signed 16-bit samples, as many as
            ``src`` has floats.
        src: A buffer of 32-bit or 64-bit floats, such as an `array.array`
            of type ``'f'`` or ``'d'``.
        scale: What a value of 1.0 becomes.

    Raises:
        TypeError: ``dst`` is not a 16-bit buffer or ``src`` is not floats.
        ValueError: ``dst`` and ``src`` hold a different number of samples.
    """


class I2SOut:
    """Play a sample through an I2S driver on builds that supply one.

    Choose the peripheral with ``port`` and the master clock ratio with
    ``main_clock_fs``. Use ``data_in`` to share clocks with a microphone.
    On a desktop, ``sink`` selects a file or playback device.
    """

    def __init__(
        self,
        bit_clock: object,
        word_select: object,
        data: object,
        *,
        main_clock: object = None,
        left_justified: bool = False,
        external_clock: bool = False,
        port: int = -1,
        sample_rate: int = 48000,
        main_clock_fs: int = 256,
        sink: str | None = None,
        data_in: object = None,
    ) -> None: ...
    @property
    def playing(self) -> bool: ...
    @property
    def paused(self) -> bool: ...
    @property
    def status(self) -> bytearray:
        """The live status words of the pump playing this sample."""
    @property
    def pump_frame_bytes(self) -> int:
        """Bytes per frame after conversion, or zero before playback."""
    def play(self, sample: _AudioSample, *, loop: bool = False) -> None: ...
    def retarget(self, sample: _AudioSample, /, *, loop: bool = False) -> None:
        """Switch to a sample of the same format without stopping playback."""
    def stop(self) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def starved(self) -> int:
        """Return the bytes of silence played due to underruns."""
    def sink_timeouts(self) -> int:
        """Return the number of blocks the sink refused."""
    def deinit(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


class AudioOut:
    """Play through a DAC on builds that supply one.

    Set ``buffer_ms`` to choose how much audio the ring holds. Zero uses
    the driver's default. Playback controls and counters match `I2SOut`.
    """

    def __init__(
        self,
        left_channel: object,
        *,
        right_channel: object = None,
        quiescent_value: int = 0x8000,
        sample_rate: int = 22050,
        buffer_ms: int = 0,
    ) -> None: ...
    @property
    def playing(self) -> bool: ...
    @property
    def paused(self) -> bool: ...
    @property
    def status(self) -> bytearray: ...
    @property
    def pump_frame_bytes(self) -> int: ...
    def play(self, sample: _AudioSample, *, loop: bool = False) -> None: ...
    def retarget(self, sample: _AudioSample, /, *, loop: bool = False) -> None: ...
    def stop(self) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def starved(self) -> int: ...
    def sink_timeouts(self) -> int: ...
    def deinit(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


class I2SIn:
    """Record or play a live sample on builds with I2S capture.

    Select a peripheral with ``port`` and a master clock ratio with
    ``main_clock_fs``. Set ``take`` to 0 for left, 1 for right, 2 for their
    average or 3 for stereo. On a desktop, ``source`` supplies wire frames.
    """

    def __init__(
        self,
        bit_clock: object,
        word_select: object,
        data: object,
        *,
        main_clock: object = None,
        sample_rate: int = 16000,
        bit_depth: int = 16,
        output_bit_depth: int | None = None,
        mono: bool = True,
        left_justified: bool = False,
        samples_signed: bool = True,
        external_clock: bool = False,
        port: int = -1,
        main_clock_fs: int = 256,
        source: bytes | bytearray | memoryview | None = None,
        take: int | None = None,
    ) -> None: ...
    @property
    def sample_rate(self) -> int: ...
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...
    @property
    def bit_depth(self) -> int: ...
    @property
    def samples_signed(self) -> bool: ...
    @property
    def overflow(self) -> bool:
        """Whether the ring has dropped samples since the previous read."""
    def record(self, destination: object, destination_length: int, /) -> int:
        """Fill a buffer and return the number of samples written."""
    def deinit(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...
