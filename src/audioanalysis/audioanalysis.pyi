# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Measure levels and extract speech features from audio."""

from types import TracebackType
from typing import Self

__version__: str
"""The audiodsp package version."""
__revision__: str
"""The source revision used to build audiodsp."""


FEATURE_SIZE: int
"""Values in one slice: 40."""
SAMPLE_RATE: int
"""The frontend's own rate in Hz: 16000. Audio at this rate is not resampled."""
STEP_MS: int
"""Audio that makes one slice, in milliseconds: 10."""

class Frontend:
    """The feature extractor, with a queue of finished slices.

    Slices wait in the queue until `readinto` takes them. When it is full, the
    oldest are dropped and counted in `stats`.

    Args:
        slices: How many slices the queue holds, 8 to 100000. The default is
            one second of audio.

    Raises:
        ValueError: ``slices`` is out of range.
        MemoryError: The queue does not fit.
    """

    def __init__(self, *, slices: int = 100) -> None: ...
    def feed(self, buffer: bytes | bytearray | memoryview, sample_rate: int, channel_count: int = 1, /) -> int:
        """Run audio through the frontend.

        Args:
            buffer: Interleaved signed 16-bit samples, a whole number of
                frames.
            sample_rate: The audio's rate in Hz, 16000 to 384000.
            channel_count: Channels in the buffer, 1 to 8.

        Returns:
            How many finished slices are waiting.

        Raises:
            ValueError: The rate or channel count is out of range, the buffer
                is not a whole number of frames, the frontend was
                deinitialised, or it is attached to a source (`detach` it
                first).
            MemoryError: The resampler does not fit.
        """
    def attach(self, tap: object, sample_rate: int, /) -> None:
        """Read an `audiopump.Tap` in C, from where it is now.

        The tap is drained each time `readinto` runs, on the reader's thread.
        The tap's channel count is taken from the tap; give the rate it
        runs at.

        Args:
            tap: An `audiopump.Tap`.
            sample_rate: The tap's rate in Hz, 16000 to 384000.

        Raises:
            TypeError: ``tap`` is not an `audiopump.Tap`.
            ValueError: The rate is out of range.
        """
    def detach(self) -> None:
        """Stop reading the attached tap, if there is one."""
    def readinto(self, buffer: bytearray | memoryview, voice: bytearray | memoryview | None = None, /) -> int:
        """Take finished slices as the int8 values a model takes.

        Args:
            buffer: Where to write them. It holds one slice per `FEATURE_SIZE`
                bytes.
            voice: Optional. One byte a slice is written here: 1 when the
                slice holds speech, 0 for silence or steady noise. It limits
                how many slices are taken if it is shorter than ``buffer``
                allows.

        Returns:
            How many whole slices were written.
        """
    def readinto_raw(self, buffer: bytearray | memoryview, voice: bytearray | memoryview | None = None, /) -> int:
        """Take finished slices as the frontend's own unsigned 16-bit values,
        about 0 to 670.

        Args:
            buffer: Where to write them. It holds one slice per
                ``2 * FEATURE_SIZE`` bytes.
            voice: As for `readinto`.

        Returns:
            How many whole slices were written.
        """
    def speaking(self) -> bool:
        """Whether the newest slice holds speech."""
    def reset(self) -> None:
        """Forget all audio and slices, as if just made. An attached tap is
        read from where it is now."""
    def stats(self) -> dict[str, int | bool | str | None]:
        """Counters.

        Returns:
            A dict with ``slices`` (made so far), ``dropped`` (lost to a full
            queue), ``waiting``, ``capacity``, ``rate`` (the input rate in
            Hz), ``resampling`` (whether that rate needs it), ``lapped``
            (times an attached tap overwrote audio before it was read) and
            ``source`` (``"tap"``, or None when nothing is attached).
        """
    def deinit(self) -> None:
        """Free the queue. Later calls other than `deinit` raise `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

def quantize(value: int, /) -> int:
    """The int8 a model takes for one raw frontend value.

    This is ``(value * 256 + 333) // 666 - 128``, which is what `readinto`
    applies to every value.

    Args:
        value: A raw value, 0 to 65535.

    Raises:
        ValueError: ``value`` is out of range.
    """


MAX_BANDS: int
"""The most bands a meter can have: 96."""

class Meter:
    """A spectrum meter.

    Args:
        bands: How many bands, 0 to `MAX_BANDS`. 0 turns the meter off.
        low_hz: The bottom of the lowest band in Hz. The default is 35.
        high_hz: The top of the highest band in Hz, above ``low_hz``. The
            default is 20000.

    Raises:
        ValueError: ``bands`` is out of range, or the band edges are not
            0 < ``low_hz`` < ``high_hz``.
        MemoryError: The meter does not fit.
    """

    def __init__(self, bands: int = 32, *, low_hz: float | None = None, high_hz: float | None = None) -> None: ...
    def configure(self, bands: int, *, low_hz: float | None = None, high_hz: float | None = None) -> None:
        """Change the bands, as for the constructor. ``low_hz`` and ``high_hz``
        go back to 35 and 20000 when left out.

        Raises:
            ValueError: As for the constructor.
        """
    def feed(self, buffer: bytes | bytearray | memoryview, sample_rate: int, channel_count: int = 2, /) -> None:
        """Run audio through the meter.

        Args:
            buffer: Interleaved signed 16-bit samples, a whole number of
                frames.
            sample_rate: The audio's rate in Hz, 1000 to 384000.
            channel_count: Channels in the buffer, 1 to 8.

        Raises:
            ValueError: The rate or channel count is out of range, the buffer
                is not a whole number of frames, the meter was deinitialised,
                or it is attached to a source (`detach` it first).
        """
    def attach(self, tap: object, sample_rate: int, /) -> None:
        """Read an `audiopump.Tap` in C, from where it is now.

        The tap is drained each time `levels` runs, on the reader's thread, so
        the pump pays nothing. The tap's channel count is taken from the tap;
        give the rate it runs at.

        Args:
            tap: An `audiopump.Tap`.
            sample_rate: The tap's rate in Hz, 1000 to 384000.

        Raises:
            TypeError: ``tap`` is not an `audiopump.Tap`.
            ValueError: The rate is out of range.
        """
    def detach(self) -> None:
        """Stop reading the attached tap, if there is one."""
    def levels(self, buffer: bytearray | memoryview | None = None, /) -> tuple[int, bytes | bytearray | memoryview, int, int]:
        """Take the latest reading.

        Args:
            buffer: Optional. Where to write the band levels, so nothing is
                allocated. It is filled with as many bands as fit.

        Returns:
            ``(seq, levels, peak, rms)``. ``seq`` counts analyses, at 60 a
            second of audio, so a reader can tell fresh levels from a stopped
            stream. ``levels`` is ``buffer``, or a new `bytes` holding one
            byte a band, lowest band first. ``peak`` and ``rms`` are bytes on
            the same scale.
        """
    def stats(self) -> dict[str, int | bool | str | None]:
        """Counters.

        Returns:
            A dict with ``enabled``, ``bands``, ``analyses`` (done so far),
            ``feed_us`` (microseconds spent feeding), ``analysis_us``
            (microseconds spent analysing), ``max_analysis_us`` (the longest
            single analysis), ``elapsed_us``, ``lapped`` (times an attached
            tap overwrote audio before it was read) and ``source``
            (``"tap"``, or None when nothing is attached).
        """
    def deinit(self) -> None:
        """Free the meter. Later calls other than `deinit` raise `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

def db_byte(power: float, /) -> int:
    """The byte a power reads as on the meter's scale.

    Args:
        power: Signal power, where 1.0 is a full-scale sine.
    """
