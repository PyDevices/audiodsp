# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""CircuitPython-compatible audio sample sources for CPython."""

import wave as _wave

import _audiodsp

__version__ = _audiodsp.__version__
__revision__ = _audiodsp.__revision__

_GET_BUFFER_DONE = 0
_GET_BUFFER_MORE_DATA = 1
_GET_BUFFER_ERROR = 2


#: What a released node raises, on **every** target: CircuitPython's own
#: `ValueError`, with CircuitPython's own message. It comes from
#: `shared-bindings/util.c`, which `src/cp_compat/util.c` ports verbatim for the
#: native builds; `_audiodsp`'s guard (`rawsample_raise_status`) and this shim
#: now match it rather than raising `RuntimeError`.
#:
#: The exception type is the one thing about a released node that portable user
#: code can actually catch, and the parity gates cannot see it because they
#: compare rendered bytes. A `try/except ValueError` around a teardown path has
#: to work the same on a board and on this target. audiodsp#73.
_DEINITED_MESSAGE = ("Object has been deinitialized and can no longer be used. "
                    "Create a new object.")


def _raise_deinited_error():
    raise ValueError(_DEINITED_MESSAGE)


def _released_getattribute(self, name):
    if not name.startswith("_") and name != "deinit":
        namespace = object.__getattribute__(self, "__dict__")
        if namespace.get("_deinited", False):
            _raise_deinited_error()
    return object.__getattribute__(self, name)


def _released_class(cls):
    """The subclass a released `cls` instance moves into: `cls` with the guard.

    Made once per class and kept in that class's own namespace, so a subclass
    never finds its parent's copy. It has the parent's names and no slots of
    its own, so moving an instance in and out of it changes nothing else.
    """
    released = cls.__dict__.get("_audiocore_released_cls")
    if released is None:
        released = type(cls)(cls.__name__, (cls,), {
            "__slots__": (),
            "__module__": cls.__module__,
            "__qualname__": cls.__qualname__,
            "__getattribute__": _released_getattribute,
            "_audiocore_live_cls": cls,
        })
        type.__setattr__(cls, "_audiocore_released_cls", released)
    return released


def _set_released(sample, released):
    cls = type(sample)
    live = cls.__dict__.get("_audiocore_live_cls")
    if released and live is None:
        sample.__class__ = _released_class(cls)
    elif not released and live is not None:
        sample.__class__ = live


class _AudioSample:
    __slots__ = ("bits_per_sample", "channel_count", "__dict__", "__weakref__")

    # A released node refuses every public name but `deinit` (see
    # `_DEINITED_MESSAGE`). The guard is a `__getattribute__`, and a Python
    # `__getattribute__` costs a function call on every attribute read, which
    # was half the time of a render. So only a released node carries it:
    # setting `_deinited` to a true value moves the instance into a subclass
    # of its class that has the guard (`_released_class`), and setting it
    # false again moves it back. `_deinited` stays in the instance's
    # `__dict__`, where every reader of it looks.
    @property
    def _deinited(self):
        try:
            return object.__getattribute__(self, "__dict__")["_deinited"]
        except KeyError:
            raise AttributeError("_deinited") from None

    @_deinited.setter
    def _deinited(self, value):
        object.__getattribute__(self, "__dict__")["_deinited"] = value
        _set_released(self, value)

    @_deinited.deleter
    def _deinited(self):
        try:
            del object.__getattribute__(self, "__dict__")["_deinited"]
        except KeyError:
            raise AttributeError("_deinited") from None
        _set_released(self, False)

    def _check(self):
        if getattr(self, "_deinited", False):
            _raise_deinited_error()

    # The setter every native sample shares refuses a rate below 1, as
    # CircuitPython 11's does (b34aa34c19): a rate is a divisor, and the
    # setter could otherwise undo the constructor's own check.
    @property
    def sample_rate(self):
        try:
            return object.__getattribute__(self, "__dict__")["_sample_rate"]
        except KeyError:
            raise AttributeError("sample_rate") from None

    @sample_rate.setter
    def sample_rate(self, value):
        if value < 1:
            raise ValueError("sample_rate must be at least 1")
        self.__dict__["_sample_rate"] = value

    def deinit(self):
        if object.__getattribute__(self, "__dict__").get("_deinited", False):
            return
        self._release()
        self._deinited = True

    def _release(self):
        pass

    def _publish(self, data, slots=1):
        """Hand back the node's OWN output buffer, refilled.

        A native node renders into a buffer that belongs to it -- `int16_t
        buffer[AUDIODSP_..._FRAMES * 2]` in `src/<module>/<Node>.h` -- and
        `audiosample_get_buffer` hands back a pointer to it. A consumer that
        keeps that pointer across calls therefore reads what the node
        rendered LAST, not what it had rendered when the pointer was taken.
        `audiomixer.MixerVoice` is exactly such a consumer: `play()` fetches
        one block and the mix-down reads it later, from the pointer.

        This side used to answer every pull with a fresh `bytes`, so a
        borrowed block was a snapshot and could not be overtaken. A class
        that pulls a node one of its own mixer voices is already holding --
        `audioeffects.rebuilt.Saturation._charge_coupling` settling a
        coupling pole before the first block -- therefore rendered its first
        block differently here than on any native build (audiodsp#89).

        `slots` is how many buffers the native node rotates through: one for
        the nodes audiodsp wrote itself, two for the ported CircuitPython
        effects (`int8_t *buffer[2]`), for `Mixer` (`first_buffer` /
        `second_buffer`) and for the synthesizer.
        """
        buffers = getattr(self, "_out_buffers", None)
        if buffers is None or len(buffers) != slots:
            buffers = [bytearray(len(data)) for _ in range(slots)]
            self._out_buffers = buffers
            self._out_slot = 0
        index = self._out_slot
        self._out_slot = index + 1 if index + 1 < slots else 0
        buffer = buffers[index]
        if len(buffer) != len(data):
            # A node whose block size varies -- `audiospeed.Resampler`,
            # `audiotone.SampleHold` -- takes a new buffer rather than a
            # resize, because a resize raises while a borrower holds a view.
            buffers[index] = buffer = bytearray(len(data))
        buffer[:] = data
        return memoryview(buffer)

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, exc_type, exc, tb, /):
        self.deinit()


RawSample = _audiodsp.RawSample


class WaveFile(_AudioSample):
    @property
    def _structure_buffer_length(self):
        frame_size = self.channel_count * self.bits_per_sample // 8
        return (max(self._block_bytes, frame_size) + 3) & ~3

    def __init__(self, file, buffer=None, /):
        if buffer is not None:
            # The native binding's checks. Each half has to hold whole 32-bit
            # words, so the length is a multiple of 8 (CircuitPython 11,
            # bd9b603c9c).
            size = memoryview(buffer).nbytes
            if not 8 <= size <= 1024:
                raise ValueError("buffer length must be 8-1024")
            if size % 8:
                raise ValueError("Buffer must be a multiple of 8 bytes")
        if isinstance(file, bytes):
            raise OSError("stream operation not supported")
        self._file_owner = file
        self._stream = open(file, "rb") if isinstance(file, str) else file
        self._close_stream = self._stream is not file
        # The header is read from the start of the file wherever the file
        # was left, as the native builds seek there first.
        self._stream.seek(0)
        self._wave = _wave.open(self._stream, "rb")
        self.channel_count = self._wave.getnchannels()
        self.sample_rate = self._wave.getframerate()
        self.bits_per_sample = self._wave.getsampwidth() * 8
        self._samples_signed = self.bits_per_sample != 8
        # The native builds split the buffer in two, one half filling while
        # the other plays, so a block is half of it: 256 bytes when the sample
        # allocates its own (`src/audiocore/WaveFile.c`, `self->len`).
        self._block_bytes = memoryview(buffer).nbytes // 2 if buffer is not None else 256
        self._buffer_owner = buffer
        self._deinited = False
        # Nothing is ready to read until the first reset, as on the native
        # builds and CircuitPython, which count the bytes left only in
        # `reset_buffer`. A player resets a sample before its first pull.
        self._bytes_remaining = 0

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        if single_channel_output and audio_channel == 1:
            return
        self._wave.rewind()
        frame_size = self.channel_count * self.bits_per_sample // 8
        self._bytes_remaining = self._wave.getnframes() * frame_size

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        if self._bytes_remaining == 0:
            return _GET_BUFFER_DONE, memoryview(b"")
        frame_size = self.channel_count * self.bits_per_sample // 8
        frames = min(self._block_bytes, self._bytes_remaining) // frame_size
        data = self._wave.readframes(max(1, frames))
        if not data:
            self._bytes_remaining = 0
            return _GET_BUFFER_ERROR, memoryview(b"")
        self._bytes_remaining = max(0, self._bytes_remaining - len(data))
        if self._bytes_remaining == 0 and len(data) % 4:
            # The last block is padded to a whole 32-bit word with silence,
            # as the native builds pad it.
            silence = b"\x80" if self.bits_per_sample == 8 else b"\x00"
            data += silence * (4 - len(data) % 4)
        result = _GET_BUFFER_DONE if self._bytes_remaining == 0 else _GET_BUFFER_MORE_DATA
        # Two, as `audiocore/WaveFile.h`'s `buffer` / `second_buffer` are.
        return result, self._publish(data, 2)

    def _release(self):
        wave_reader = getattr(self, "_wave", None)
        self._wave = self._buffer_owner = self._file_owner = None
        if wave_reader is not None:
            wave_reader.close()
        if getattr(self, "_close_stream", False) and self._stream is not None:
            self._stream.close()
        self._stream = None


def _sample_method(sample, name):
    method = getattr(sample, name, None)
    if method is None:
        raise TypeError("object does not implement the audiocore sample protocol")
    return method


def reset_buffer(sample, /):
    _reset_channels(sample)


def _reset_channels(sample, single_channel_output=False, audio_channel=0, /):
    _sample_method(sample, "_reset_buffer")(single_channel_output, audio_channel)


def _get_bytes(sample, single_channel_output=False, audio_channel=0, /):
    result, data = _sample_method(sample, "_get_buffer")(single_channel_output, audio_channel)
    if result == _GET_BUFFER_ERROR:
        # Graph readers consume a byte view even on a failed pull.
        return _GET_BUFFER_ERROR, memoryview(b"")
    # The caller can hold this block across the next pull or deinit.
    return int(result), memoryview(bytes(data))


def _signed(sample, *, default=None):
    # Native sources keep the format private. A Python source may supply
    # the original protocol fields directly.
    try:
        return sample._samples_signed
    except AttributeError:
        if default is None:
            return sample.samples_signed
        return getattr(sample, "samples_signed", default)


def _single_buffer(sample):
    if isinstance(sample, RawSample):
        return sample._single_buffer
    return getattr(sample, "single_buffer", False)


def _max_buffer_length(sample):
    if isinstance(sample, RawSample):
        return sample._max_buffer_length
    return getattr(sample, "max_buffer_length", 0)


_NO_BUFFER = object()


def get_buffer(sample, buffer=_NO_BUFFER, /):
    if buffer is not _NO_BUFFER:
        destination = memoryview(buffer).cast("B")
        if destination.readonly:
            raise TypeError("buffer must be writable")
        result, data = _sample_method(sample, "_get_buffer")(False, 0)
        if result == _GET_BUFFER_ERROR:
            return int(result), 0
        data = memoryview(data).cast("B")
        if len(data) > len(destination):
            raise ValueError("buffer too small")
        destination[:len(data)] = data
        return int(result), len(data)
    result, data = _get_bytes(sample)
    if result == _GET_BUFFER_ERROR:
        return result, None
    code = "h" if sample.bits_per_sample == 16 else "b"
    return result, data.cast(code if _signed(sample, default=True) else code.upper())


def _borrow(sample, single_channel_output=False, audio_channel=0):
    """Pull `sample` and keep the buffer it produced, without copying it.

    What one node does to another inside the graph. `audiosample_get_buffer`
    hands the native caller a pointer into the producer's own buffer, so a
    consumer that holds it reads the producer's latest render, not the one it
    asked for -- see `_AudioSample._publish`. `get_buffer()` above is the
    script-facing entry point and copies, on this target and on the native
    builds both; this is the in-graph one and does not.
    """
    result, data = _sample_method(sample, "_get_buffer")(single_channel_output, audio_channel)
    return int(result), memoryview(data).cast("B")


def get_structure(sample, /):
    """Return the buffer mode, signedness, maximum byte length and sample spacing."""
    _sample_method(sample, "_get_buffer")
    return (int(bool(_single_buffer(sample))),
            int(bool(_signed(sample, default=True))),
            int(getattr(sample, "_structure_buffer_length", _max_buffer_length(sample))), 1)


__all__ = ("RawSample", "WaveFile", "get_buffer", "reset_buffer", "get_structure")
