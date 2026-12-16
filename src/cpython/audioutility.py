# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Route, combine and convert audio streams.

Route audio: fan one stream out to parallel branches, or move it between
the channels.

`Splitter` comes from micropython-vst3's `vstaudio` engine, where the effects
library's exciters, Haas wideners and multiband splits are built on it.
`MidSide` is audiodsp's own and has no ancestor anywhere: it turns a stereo
pair into its mono sum and its difference, scales the difference, and rebuilds
the pair, which is how a stereo drive keeps its image and the only way this
palette collapses a pair to mono or pushes its sides out.

    split = audioutility.Splitter(source, taps=3)
    low.play(split.tap(0))
    mid.play(split.tap(1))
    high.play(split.tap(2))
    mixer.play(low, voice=0) ...

Every tap reads the same stream at its own pace over a shared ring. Whichever
one is pulled first refills the ring; the others read what it wrote. A branch
that nobody reads must not wedge the ring, so writing past a laggard's cursor
drags it forward: that branch skips ahead rather than stalling the graph.

Arithmetic on audio streams: one multiplied by another, and one divided
down in frequency.

`Multiply` is audiodsp's own too. Nothing else in the palette multiplies two
*streams*: `synthio` rings a note against an oscillator, which cannot reach a microphone, a sampler, or the output of
another effect, and an LFO-driven parameter updates once per block (about
187 Hz at 48 kHz) where a ring modulator wants hundreds of hertz.

    carrier = audiocore.RawSample(one_cycle_of_sine, sample_rate=48000,
                                  channel_count=2)
    node = audioutility.Multiply(source, carrier, mix=1.0)
    audio_out.play(node)

The two inputs fail in opposite directions, deliberately. A source that runs
dry gives silence, as every other effect here does; a modulator that is absent
or has stopped lets the signal through untouched, because multiplying by
nothing and multiplying by zero must not mean the same thing.

`SubOctave` is the other kind of arithmetic on one stream: a comparator into a
chain of flip-flops, which is the Boss OC-2's front end and every analog
divider's. It inverts every other cycle of the signal, so the result has twice
the period, the input's own timbre, and no latency at all:

    node = audioutility.SubOctave(source, order=1, mix=1.0)
    audio_out.play(node)

`audiodelays.PitchShift` also goes down an octave, but granularly - windowed
grains, a comb, and a buffer per instance. A divider is none of that, and does
not sound like it.

`remix_s16` is not a graph node. It is the buffer primitive a push path needs
when the producer is stereo and the wire is mono (or the reverse): interleaved
native-endian s16, 1↔2, optional writable destination so a caller can reuse
scratch. `audiomixer.Mixer` cannot do this — its sources must already match
`channel_count`.

`cast_into` is not a node either. It turns a float block into the int16
buffer a `RawSample` plays, in place, so a host that keeps its blocks in
float (numpy, ulab) can feed a node every block without a temporary.
"""

import _audiodsp
from audiocore import (
    _max_buffer_length, _signed, _single_buffer,
    _GET_BUFFER_DONE as GET_BUFFER_DONE,
    _GET_BUFFER_ERROR as GET_BUFFER_ERROR,
    _GET_BUFFER_MORE_DATA as GET_BUFFER_MORE_DATA,
    _AudioSample, _borrow, _get_bytes, _reset_channels,
    get_structure as _get_structure,
    _raise_deinited_error,
)
from audiomixer import Mixer as _Mixer, _LEVEL_RAMP_MAX

__version__ = _audiodsp.__version__
__revision__ = _audiodsp.__revision__


def get_buffer(sample, single_channel_output=False, audio_channel=0, /):
    """Read a block as an owned byte view, or return None with GET_BUFFER_ERROR."""
    status, data = _get_bytes(sample, single_channel_output, audio_channel)
    return status, None if status == GET_BUFFER_ERROR else data


def reset_buffer(sample, single_channel_output=False, audio_channel=0, /):
    """Reset the sample with the same channel selection as `get_buffer`."""
    _reset_channels(sample, single_channel_output, audio_channel)


def get_structure(sample, /):
    """Return the buffer mode, signedness, maximum byte length and sample spacing."""
    return _get_structure(sample)


MAX_TAPS = 4
CHUNK_FRAMES = _audiodsp.SPLITTER_CHUNK_FRAMES
#: How many frames the shared ring holds. A source may hand back more
#: than this in one go; the Splitter writes it in ring-sized pieces
#: rather than lapping its own readers. audiodsp#87.
RING_FRAMES = _audiodsp.SPLITTER_RING_FRAMES

_SILENCE = bytes(CHUNK_FRAMES * 4)


class SplitterTap(_AudioSample):
    """One branch's view of a Splitter's ring. Built by the Splitter."""

    def __init__(self, owner, index, sample_rate, channel_count):
        self._owner = owner
        self._index = index
        self.sample_rate = sample_rate
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = CHUNK_FRAMES * 2 * channel_count
        self._deinited = False

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        # `_check()` first, then deliberately nothing. The cursors belong to
        # the Splitter and the other taps are still reading against them;
        # rewinding one branch mid-stream would desynchronise the rest. But a
        # *released* tap must refuse rather than quietly succeed: the guard on
        # this target lives in each `_reset_buffer`/`_get_buffer`, because
        # `audiocore`'s released-node guard lets underscore names through, and
        # a body of bare `pass` was the one that never asked. On the native
        # builds `audiosample_reset_buffer` guards this for every type at
        # once.
        self._check()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        owner = self._owner
        if owner._ring.starved(self._index):
            owner._pull()
        data = owner._ring.take(self._index)
        if not data:
            # Still nothing: the source is dry, or another tap has already
            # read past what one pull could supply. The Splitter's shared
            # block of silence, zeroed again, as the native hands out its
            # `silence`: a tap's own buffer is not touched by it.
            silence = owner._silence
            silence[:] = bytes(len(silence))
            return GET_BUFFER_MORE_DATA, memoryview(silence)[
                :CHUNK_FRAMES * 2 * self.channel_count]
        if self.channel_count == 1:
            # A mono tap copies its frames out of the stereo ring into one
            # buffer of its own (`tap->mono`) and hands that out, so the
            # next pull of this tap rewrites what a borrower still holds:
            # a mixer voice primed from the tap mixes the later block, as on
            # every native build. A fresh copy here mixed the earlier one
            # (audiodsp#178).
            return GET_BUFFER_MORE_DATA, self._publish(data)
        # Not published: the ring IS a stereo tap's storage, exactly as the
        # native hands back `&state.ring[start * 2]`, and a second take
        # lands on the next region rather than rewriting this one.
        return GET_BUFFER_MORE_DATA, memoryview(data)


class Splitter:
    def __init__(self, source, taps=2):
        taps = int(taps)
        if taps < 1 or taps > MAX_TAPS:
            raise ValueError("taps must be 1..4")
        self._source = source
        self.channel_count = int(source.channel_count)
        if self.channel_count not in (1, 2):
            raise ValueError("source channel_count must be 1 or 2")
        self._ring = _audiodsp.SplitterRing(
            taps=taps, channel_count=self.channel_count)
        self._tap_count = taps
        # Every tap exists from the start, whether or not anything asks for
        # it: the ring drops what an unread tap never collects, so a branch
        # built late would begin mid-stream rather than at the beginning.
        self._taps = tuple(SplitterTap(self, index, source.sample_rate,
                                       self.channel_count)
                           for index in range(taps))
        self._deinited = False
        #: The block of silence every tap hands out when it has nothing,
        #: shared as the native Splitter's `silence` is.
        self._silence = bytearray(CHUNK_FRAMES * 4)
        #: What one pull from the source did not fit in the ring, offered
        #: before the source is asked again. audiodsp#87.
        self._pending = b""

    def tap(self, index, /):
        if self._deinited:
            _raise_deinited_error()
        index = int(index)
        if index < 0 or index >= self._tap_count:
            raise ValueError("tap index out of range")
        return self._taps[index]

    def deinit(self):
        """Release the branch.

        Not `_AudioSample.deinit`: a Splitter is not a sample, it hands out
        taps, so it keeps its own flag. It releases the upstream chain by
        dropping the source, and it releases every tap, because the ring the
        taps read belongs to this object - a tap outliving it would be
        reading a ring nothing refills. The ring itself goes when the last
        reference to this object does; there is no separate allocation to
        hand back.
        """
        if self._deinited:
            return
        self._deinited = True
        for tap in self._taps:
            tap.deinit()
        self._taps = ()
        self._source = None
        self._ring = None
        self._pending = b""

    def clear(self):
        """Let go of what this holds and nobody has read.

        The frames in the ring and the rest of the last source buffer it
        could not fit are dropped, and every tap starts on the source's next
        frames. Nothing is read from the source and it is not reset. This is
        for a graph that stopped being pulled while the host read the source
        directly, an effect's bypass: without it, the taps come back on audio
        from before the pause, and the stream runs late by as much.
        """
        if self._deinited:
            _raise_deinited_error()
        self._ring.clear()
        self._pending = b""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.deinit()

    def _pull(self):
        if self._deinited or self._source is None:
            return
        # WHAT THE LAST PULL COULD NOT FIT COMES FIRST. A source hands back
        # what it has -- a RawSample over a 9600-frame table returns all 9600
        # in one call -- and the ring holds 8192. Writing the lot laps every
        # cursor including the one about to read, so the head is destroyed
        # unseen and the stream has a seam at 8192. `write` takes one ring's
        # worth and says how much; this holds the rest, and the source is not
        # asked again until it is gone. audiodsp#87.
        if not self._pending:
            result, data = _get_bytes(self._source)
            if result == GET_BUFFER_ERROR:
                return
            self._pending = bytes(data)
            if len(self._pending) % (2 * self.channel_count):
                # Not whole frames: dropped, as the native node drops it,
                # rather than kept and refused on every later pull.
                self._pending = b""
            if not self._pending:
                return
        taken = self._ring.write(self._pending)
        self._pending = self._pending[taken * 2 * self.channel_count:]


MIDSIDE_FRAMES = _audiodsp.MIDSIDE_FRAMES


class MidSide(_AudioSample):
    """Scale the difference between the channels, leaving the sum alone.

    ``width=0`` collapses the pair to mono, ``1`` passes it through
    untouched, ``2`` doubles the sides. The identity at ``width=1`` is
    exact - the output bytes are the input bytes, for every int16 pair -
    so the node costs nothing to leave in a chain that is not using it.
    """

    def __init__(self, source=None, width=None, sample_rate=48000,
                 channel_count=2):
        width = 1.0 if width is None else width
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = MIDSIDE_FRAMES * 2 * channel_count
        self._deinited = False
        self._source = source
        self._width = 1.0
        self._pending = b""
        self._apply({"width": width})

    def _apply(self, options):
        for name, value in options.items():
            if name != "width":
                raise TypeError("unknown MidSide option %r" % (name,))
            self._width = min(2.0, max(0.0, float(value)))

    def set(self, **options):
        """Change settings mid-stream."""
        self._check()
        self._apply(options)

    def play(self, source, /):
        """Set the source the matrix reads from."""
        self._check()
        self._source = source
        self._pending = b""

    # No public stop() or `playing`: the native node has neither, and the
    # twin's surface is the native one.
    def _release(self):
        self._source = None
        self._pending = b""

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # Nothing to clear: the matrix carries no state between frames. The
        # frames already taken from the source are kept, the rule
        # CircuitPython's effects follow for a host reset: the source was not
        # reset, so dropping them would skip that much of it.

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        width = 2 * self.channel_count
        while produced < MIDSIDE_FRAMES:
            if not self._pending:
                if self._source is None:
                    break
                result, data = _get_bytes(self._source)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    break
                self._pending = data[:len(data) // width * width]
            run = min(MIDSIDE_FRAMES - produced, len(self._pending) // width)
            output += _audiodsp.midside_s16(
                self._pending[:run * width], self._width, self.channel_count)
            self._pending = self._pending[run * width:]
            produced += run
        # A starved chain gets silence rather than a short block: this node
        # sits in the middle of a live graph and never reports itself
        # finished.
        if produced == 0:
            return GET_BUFFER_MORE_DATA, self._publish(
                bytes(MIDSIDE_FRAMES * 2 * self.channel_count))
        return GET_BUFFER_MORE_DATA, self._publish(output)


class Port(_AudioSample):
    """A wire whose identity never changes.

    Everything downstream of an effect takes its output once -- a rack when
    it builds its chain, a mixer voice when it is told to play, a C pump when
    it adopts a tail -- and about twenty classes in `audioeffects` replace
    the node they handed out when a Mix macro reaches 0 or leaves it. So a
    component ends in a Port and hands THAT out; re-pointing it with `play()`
    is how the component changes what it plays, and the object the consumer
    is holding is the same object forever.

    It moves no bytes: the pull hands back the source's own buffer, length
    and result unchanged.
    """

    def __init__(self, source):
        if source is None:
            raise ValueError("a Port needs a source")
        self._deinited = False
        self._source = source
        self._switch_to = None
        self._switch_left = 0
        self._pulled = False
        self._adopt(source)

    def _adopt(self, sample):
        # The port hands back the SOURCE's buffer rather than one of its own,
        # so `max_buffer_length` has to be the source's. `play()` refuses a
        # source whose rate, depth, channel count or signedness differ, so the
        # other four move only here, at construction.
        self.sample_rate = int(sample.sample_rate)
        self.bits_per_sample = int(sample.bits_per_sample)
        self.channel_count = int(sample.channel_count)
        self.samples_signed = bool(_signed(sample))
        self.single_buffer = bool(_single_buffer(sample))
        self.max_buffer_length = int(_max_buffer_length(sample))

    @property
    def source(self):
        """What the port is playing.

        For a caller that needs to tell "pointed at the component's own tail"
        from "pointed straight at the borrowed source" -- a rack's `reset()`
        is the one in the tree that does.
        """
        self._check()
        return self._source

    def play(self, sample, *, loop=False, after=0):
        """Re-point the port. On the native build this is the swap the pump
        lock protects; here there is no pump, so it is one store.

        With `after` a number of frames, the port plays what it plays now
        for that many more frames and switches at the start of the next
        pull: time for a level the old sample is walking to land before the
        new one takes over. Until that pull, `source` is still the old one,
        and a `play()` replaces the switch that was waiting. A port nothing
        has pulled since it was pointed at what it plays now switches at
        once: that has not started, so there is nothing to finish. Pointed
        at the same sample again, the port has not started anything new."""
        self._check()
        if sample is None:
            raise ValueError("a Port needs a sample")
        after = int(after)
        if after < 0:
            raise ValueError("after must be 0 or more")
        if _signed(sample) != self.samples_signed:
            raise ValueError("The sample's samples_signed does not match")
        for field in ("sample_rate", "bits_per_sample", "channel_count"):
            if getattr(sample, field) != getattr(self, field):
                raise ValueError("The sample's %s does not match" % field)
        if after and self._pulled:
            self._switch_to = sample
            self._switch_left = after
            return
        self._switch_to = None
        self._switch_left = 0
        self._switch(sample)

    def _switch(self, sample):
        if sample is not self._source:
            # The same source again goes on playing the same stream, so
            # whether it has started stands.
            self._pulled = False
        self._source = sample
        self.single_buffer = bool(_single_buffer(sample))
        self.max_buffer_length = int(_max_buffer_length(sample))

    def _release(self):
        # Releasing a port releases the reference, not the graph: the nodes
        # behind it belong to the class that built them.
        self._source = None
        self._switch_to = None
        self._switch_left = 0

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # Forwarded, and it has to be: before the port a consumer held the
        # tail node itself and `MixerVoice.play()` rewound THAT, so a port
        # that swallowed the rewind would start a playback with the last take
        # still in the delay lines -- the one thing a pass-through may not do.
        if self._source is not None:
            reset_buffer(self._source, single_channel_output, audio_channel)

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        if self._source is None:
            return GET_BUFFER_ERROR, memoryview(b"")
        first = not single_channel_output or audio_channel == 0
        if first and self._switch_to is not None and not self._switch_left:
            waiting = self._switch_to
            self._switch_to = None
            self._switch(waiting)
        # `_borrow`, not `get_buffer`: the native hands back the source's own
        # pointer, so a copy here would make this target's borrowers see a
        # snapshot the native ones do not. See `audiocore._AudioSample._publish`.
        result, data = _borrow(self._source, single_channel_output,
                               audio_channel)
        self._pulled = True
        if first and self._switch_to is not None:
            width = self.bits_per_sample // 8
            if not single_channel_output:
                width *= self.channel_count
            frames = getattr(data, "nbytes", len(data)) // width
            self._switch_left -= min(frames, self._switch_left)
        return result, data


FRAMES = _audiodsp.MULTIPLY_FRAMES
SUBOCTAVE_FRAMES = _audiodsp.SUBOCTAVE_FRAMES


def remix_s16(source, src_channels, dst_channels, dest=None, /):
    """Convert interleaved s16 native-endian PCM between 1 and 2 channels.

    Stereo→mono is (L+R)/2. Mono→stereo duplicates the sample. Same channel
    counts copy. Pass a writable ``dest`` to fill in place; otherwise a new
    ``bytes`` is returned.
    """
    return _audiodsp.remix_s16(source, int(src_channels), int(dst_channels),
                              dest)


def cast_into(dst, src, scale=32767.0):
    """Write ``src * scale`` into ``dst`` as int16, allocating nothing.

    ``src`` is float32 or float64 (a numpy array, an ``array('f')`` or
    ``array('d')``, anything with that buffer); ``dst`` is int16, or the bytes
    of int16 samples, as many as ``src`` has. Each sample is rounded half away
    from zero and clamped to -32768..32767, and NaN becomes 0. The product is
    taken at the source's width, so it is the number ``src * scale`` would
    have made.
    """
    _audiodsp.cast_into(dst, src, float(scale))


#: Option name -> the native configure() slot, in the order
#: shared/audiodsp_suboctave.h declares them, which is the order the
#: MicroPython bindings list them in too.
_SUBOCTAVE_OPTIONS = {
    "order": 0,
    "mix": 1,
    "threshold": 2,
    "hold_ms": 3,
}


class Multiply(_AudioSample):
    def __init__(self, source=None, modulator=None, mix=None,
                 sample_rate=48000, channel_count=2):
        mix = 1.0 if mix is None else mix
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self._deinited = False
        self._source = source
        self._modulator = modulator
        self._mix = 1.0
        # A move of `mix` walks over 20 ms in the shared kernel, which keeps
        # where the walk stands here between runs; zeroed is no walk.
        self._ramp = bytearray(_audiodsp.MULTIPLY_STATE_BYTES)
        self._ramp_frames = (self.sample_rate * 20 + 500) // 1000
        self._pending_source = b""
        self._pending_modulator = b""
        self._apply({"mix": mix})

    def _apply(self, options):
        for name, value in options.items():
            if name != "mix":
                raise TypeError("unknown Multiply option %r" % (name,))
            self._mix = min(1.0, max(0.0, float(value)))

    def set(self, **options):
        """Change settings mid-stream."""
        self._check()
        self._apply(options)

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        """Set the signal - the input that gets multiplied."""
        self._check()
        self._source = source
        self._pending_source = b""

    def modulate(self, modulator, /):
        """Set what to multiply it by."""
        self._check()
        self._modulator = modulator
        self._pending_modulator = b""

    def stop(self):
        self._source = None
        self._pending_source = b""

    def _release(self):
        self.stop()

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # The product holds nothing between frames; only a walk of `mix` in
        # progress is cleared, so the next block lands at `mix` as it
        # stands. The frames already taken from the source and from the
        # modulator are kept, the rule CircuitPython's effects follow for a
        # host reset: neither input was reset, so dropping them would skip
        # that much of it and shift the modulator against the source.
        self._ramp[:] = bytes(len(self._ramp))

    def _pull(self, sample):
        result, data = _get_bytes(sample)
        data = bytes(data)
        width = 2 * self.channel_count
        if result == GET_BUFFER_ERROR or len(data) < width:
            return b""
        return data[:len(data) // width * width]

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        while produced < FRAMES:
            if not self._pending_source:
                if self._source is None:
                    break
                self._pending_source = self._pull(self._source)
                if not self._pending_source:
                    break
            if not self._pending_modulator and self._modulator is not None:
                # A modulator is normally a short looping table, which hands
                # back its whole length every time it is asked; one that has
                # genuinely stopped leaves the signal alone rather than
                # muting it.
                self._pending_modulator = self._pull(self._modulator)
            width = 2 * self.channel_count
            run = min(FRAMES - produced, len(self._pending_source) // width)
            if self._pending_modulator:
                run = min(run, len(self._pending_modulator) // width)
                output += _audiodsp.multiply_s16(
                    self._pending_source[:run * width],
                    self._pending_modulator[:run * width], self._mix,
                    self.channel_count, self._ramp, self._ramp_frames)
                self._pending_modulator = self._pending_modulator[run * width:]
            else:
                output += self._pending_source[:run * width]
            self._pending_source = self._pending_source[run * width:]
            produced += run
        # A starved chain gets silence rather than a short block: this node
        # sits in the middle of a live graph and never reports itself finished.
        if produced == 0:
            return GET_BUFFER_MORE_DATA, self._publish(
                bytes(FRAMES * 2 * self.channel_count))
        return GET_BUFFER_MORE_DATA, self._publish(output)


class SubOctave(_AudioSample):
    # The four options default to None rather than to their values, and an
    # option that is None is simply not configured. The defaults live in one
    # place -- shared/audiodsp_suboctave.c's config_init -- for all four
    # targets, so they cannot drift apart between the runtimes the way a
    # number repeated in each binding would. They are order 1, mix 1.0,
    # threshold 0.01 and hold_ms 1.0.
    def __init__(self, source=None, order=None, mix=None, threshold=None,
                 hold_ms=None, sample_rate=48000, channel_count=2):
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = SUBOCTAVE_FRAMES * 2 * channel_count
        self._deinited = False
        self._source = source
        self._pending = b""
        self._state = _audiodsp.SubOctaveState(
            sample_rate=self.sample_rate, channel_count=channel_count)
        asked = {"order": order, "mix": mix, "threshold": threshold,
                 "hold_ms": hold_ms}
        self._apply({name: value for name, value in asked.items()
                     if value is not None})
        self._state.finish()

    def _apply(self, options):
        for name, value in options.items():
            slot = _SUBOCTAVE_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown SubOctave option %r" % (name,))
            self._state.configure(slot, float(value))

    def set(self, **options):
        """Change settings mid-stream. The count keeps running: changing the
        mix must not flip the output's polarity under the player."""
        self._check()
        self._apply(options)

    def clear(self):
        """Back to the pass-through polarity, comparator and lockout clear."""
        self._check()
        self._state.reset()

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        """Set the signal to divide."""
        self._check()
        self._source = source
        self._pending = b""

    def stop(self):
        self._source = None
        self._pending = b""

    def _release(self):
        self.stop()

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset clears what this node holds of its own and keeps the
        # source frames it has already taken, the rule CircuitPython's effects
        # follow and the one clear() always had: the source was not reset, so
        # dropping them would skip that much of it.
        # The divider holds no audio, so unlike a delay this drops nothing
        # anybody can hear; what it stops is a restarted chain beginning on
        # the inverted half of the count.
        self._state.reset()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        width = 2 * self.channel_count
        while produced < SUBOCTAVE_FRAMES:
            if not self._pending:
                if self._source is None:
                    break
                result, data = _get_bytes(self._source)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    break
                self._pending = data[:len(data) // width * width]
            run = min(SUBOCTAVE_FRAMES - produced, len(self._pending) // width)
            output += self._state.process(self._pending[:run * width])
            self._pending = self._pending[run * width:]
            produced += run
        # A starved chain gets silence rather than a short block: this node
        # sits in the middle of a live graph and never reports itself
        # finished.
        if produced == 0:
            return GET_BUFFER_MORE_DATA, self._publish(
                bytes(SUBOCTAVE_FRAMES * 2 * self.channel_count))
        return GET_BUFFER_MORE_DATA, self._publish(output)


class Mixer(_Mixer):
    """Mix voices with a frame count for level and pan changes."""

    @property
    def level_ramp(self):
        """Frames for a level or pan change. Zero waits for a zero crossing."""
        self._check()
        return self._level_ramp

    @level_ramp.setter
    def level_ramp(self, frames):
        self._check()
        frames = int(frames)
        if not 0 <= frames <= _LEVEL_RAMP_MAX:
            raise ValueError("level_ramp must be %d-%d" % (0, _LEVEL_RAMP_MAX))
        self._level_ramp = frames


__all__ = (
    "GET_BUFFER_DONE",
    "GET_BUFFER_MORE_DATA",
    "GET_BUFFER_ERROR",
    "get_buffer",
    "reset_buffer",
    "get_structure",
    "Mixer",
    "MidSide",
    "Port",
    "Splitter",
    "SplitterTap",
    "Multiply",
    "SubOctave",
    "cast_into",
    "remix_s16",
)
