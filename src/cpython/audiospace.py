# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Add delay, reverberation and impulse responses to audio.

A delay with a filter, a soft-clip and a cross-feed inside its feedback
loop.

Not a CircuitPython module, and not from micropython-vst3's engine either --
audiodsp adds it. `audiodelays.Echo` exists upstream and its feedback path is
`echo * decay` and nothing else, so everything a delay is actually *called*
falls out of what this module puts in that path:

    tape = audiospace.FeedbackDelay(
        sample_rate=48000, max_delay_ms=600, delay_ms=340, feedback=0.45,
        mix=0.28, damping_hz=3200, cut_hz=180, wow_hz=0.7,
        wow_depth_ms=1.4, loop_drive=0.35)
    tape.play(source)
    audio_out.play(tape)

`damping_hz` and `cut_hz` are one-pole filters *in* the loop, so each repeat
loses a little more top and bottom than the last - which is what makes tape
sound like tape rather than like a delay with a tone control after it.
`loop_drive` softens each pass the same way. `wow_hz`/`wow_depth_ms` modulate
the delay per sample, so the repeats get the doppler an LFO at block rate
cannot reach. `wow_hz=0` lets the oscillator finish its swing to the next zero
crossing and parks the read head at centre, so the echo never sticks off
pitch. `cross_feed` sends each channel's repeats into the other
channel's line, and `input_pan` steers the *input* to one line only: hard
over with full cross-feed is a real ping-pong, where the first repeat is on
one side alone.

A `damping_hz` or `cut_hz` of 0 takes that filter out. While it is out, the
low-pass's state follows the signal and the high-pass's rests at zero, so
putting either back in starts from what is playing rather than from what it
held when it went out. A `wow_depth_ms` changed on a playing node ramps to
the new depth in a straight line over `wow_depth_ramp_ms` (20 ms unless set,
at least a frame) instead of jumping, so turning it glides rather than
clicks; a depth that is not moving renders exactly as before. A new
`wow_depth_ramp_ms` takes the next depth move, not one under way.

Four more options, every one of them off by default, so a node built the way
it was before them renders the same bytes:

`wow_shape` replaces the built-in sine with one period of your own, as int16
Q15 samples whose count is a power of two from 2 to 4096. A bucket brigade's
delay is its line length over its clock, so a triangle on the clock is a
*reciprocal* on the delay and no sine can be it - with a table the law is
Python's to bake and C only looks it up:

    from array import array
    period = 64
    clock = array("h", [(i * 65534) // period - 32767 for i in range(period)])
    small_clone = audiospace.FeedbackDelay(
        sample_rate=48000, max_delay_ms=30, delay_ms=6.5, mix=1.0,
        wow_hz=0.5, wow_depth_ms=2.5, wow_shape=clock)

`wow_shape=None` puts the sine back. The table is *borrowed*, not copied:
keep a reference to it for as long as the node is alive. A new table on a
node whose wow is swinging does not land on the next frame, which would move
the read head by the depth times the difference between the tables, a pitch
blip: the depth ramps to zero over `wow_depth_ramp_ms`, the table changes
there, and the depth ramps back. At zero depth it changes at once.

`delay_slew` walks the read head to a new `delay_ms` instead of jumping to
it, in delay-seconds per second - the same number at any sample rate. 0 (the
default) is the jump this node has always made. 1.0 is the read head standing
still while the write head runs, which is an octave up for exactly as long as
the move lasts; the pitch is constant while it travels and there is no
discontinuity at either end, which is both the varispeed an Echoplex makes
and the reason a delay-time knob can be click-free.

`wow_am_depth` (0..1) puts the wow oscillator on the wet gain as well as on
the delay. It dips to `1 - depth` and returns to unity, never boosts, and it
is on the output only - the feedback path is untouched.

`loop_semitones` (-24..+24) pitch-shifts the line read *inside* the loop, so
every pass rises again: +12 gives a repeat an octave up, then two, then
three, which is what a shimmer is. Two taps half a `loop_window_ms` window
apart are crossfaded, so the window trades grain rate against smear; it
defaults to 25 ms and is capped at a quarter of the line. Shifting up, what
goes into the line is low-passed first (fourth order, at 0.7 of the frequency
the next pass would carry to Nyquist), so a climb fades out at the top of the
band instead of folding back past Nyquist as tones outside its series.
Shifting down, and at 0, nothing is filtered. Each tap is placed, when it
fades back in, within half a window of where the window puts it, where the
next 16 ms it reads best match the other tap's, so the two cross in phase and
a held note or chord plays its shifted pitch rather than cancelling at the
splice.

A shifted loop repeats half a window later than an unshifted one - the two
taps' gains sum to one, so their weighted mean read is `delay_ms +
loop_window_ms / 2` at every point of the cycle, give or take the splice's
move on held material. Measured at 48 kHz with
`delay_ms=200`: 212.49 ms with the default window, 229.98 ms with a 60 ms
one, 200.00 ms with the shift off. So turning `loop_semitones` on for the
first time mid-stream steps the read by that half window; set it when you
build the node if that matters. After that, `loop_semitones=0` doesn't step
back: the crossfade finishes its turn to the point where one tap carries all
the gain and stays there, so the loop stops shifting and goes on repeating
half a window late, and a new `loop_semitones` carries on from that point.
`clear()` and a reset go back to the unshifted read.

`delay_frames` gives the delay in frames instead of milliseconds, and the line
is read exactly that far back. Milliseconds become frames in single precision,
and at 44.1 and 22.05 kHz some whole frames have no `delay_ms` that lands on
them: the read sits a fraction of a frame off, and every repeat comes back a
little softer than the feedback alone would make it. A whole `delay_frames`
always lands:

    exact = audiospace.FeedbackDelay(
        sample_rate=44100, max_delay_ms=600, delay_frames=16457,
        feedback=0.99, mix=1.0)

It is the same setting as `delay_ms`, so `delay_slew` glides to it too. Give
one or the other: naming both in one call raises `TypeError`.

A class of ours rather than arguments on `Echo`, deliberately: an argument added
to audiodsp's copy of a CircuitPython module would not exist on a stock board,
so an effect written against it would silently be a different effect there.
This either installs whole or is absent and says so on import.

An algorithmic reverberation tank whose topology comes from Python.

Not a CircuitPython module, and not from micropython-vst3's engine either --
audiodsp adds it. `audiofreeverb.Freeverb` is the only reverberator upstream
has, and its line lengths are constants inside a CircuitPython-ported binding:
one topology, no modulated taps, no dispersive input chain, nothing to re-cut
per character. `audiospace.Tank` is Dattorro's plate network with the line
lengths and the output taps handed in::

    plate = audiospace.Tank(
        sample_rate=48000, max_predelay_ms=200, decay=0.7, diffusion=0.75,
        bandwidth_hz=9000, damping_hz=4500, mod_rate_hz=1.0,
        mod_depth_ms=0.27, mix=0.35)
    plate.play(source)
    audio_out.play(plate)

The signal path is Dattorro's: predelay, a one-pole `bandwidth_hz` band limit,
an optional `low_cut_hz` and `drive`, four Schroeder all-passes, then a tank of
two halves that feed each other. Each half is a *modulated* all-pass (a
fractional read wobbling by `mod_depth_ms` at `mod_rate_hz`, which is what
breaks a static plate's picket-fence ringing), a delay, a one-pole `damping_hz`
in the loop, the `decay` multiply, a second all-pass and another delay. The
stereo comes back out of the tap table, then `width`, `tone_db` and `mix`.

`delays` is twelve line lengths in frames, in this order::

    0..3    the four input diffusers
    4..7    tank half A: modulated all-pass, delay, all-pass, delay
    8..11   tank half B: the same four

`taps` is four values per tap -- channel, line index, offset in frames, gain --
and at most 32 of them. Either can be re-cut later with `set()`, which empties
the network and keeps the source where it is. Both default to Dattorro's own published table, scaled
from 29761 Hz to whatever `sample_rate` says. His figures, for a class that
wants to scale or re-cut them itself:

    lines   142 107 379 277 | 672 4453 1800 3720 | 908 4217 2656 3163
    left    +.6 line9[266] +.6 line9[2974] -.6 line10[1913] +.6 line11[1996]
            -.6 line5[1990] -.6 line6[187] -.6 line7[1066]
    right   +.6 line5[353] +.6 line5[3627] -.6 line6[1228] +.6 line7[2673]
            -.6 line9[2111] -.6 line10[335] -.6 line11[121]

Every filter is off at zero -- `damping_hz`, `bandwidth_hz`, `low_cut_hz`,
`mod_rate_hz`, `mod_depth_ms`, `drive`, `tone_db`, `predelay_ms` -- so a bare
`Tank()` is that network with nothing added to it. `mix` follows
`audiodelays.Echo`'s 0..2 convention, dry at unity until 1, the same one
`audiospace.FeedbackDelay` adopted, so a rack built out of several of these
nodes has one meaning for the word.

A class of ours rather than arguments on `Freeverb`, deliberately: an argument
added to audiodsp's copy of a CircuitPython module would not exist on a stock
board, so an effect written against it would silently be a different effect
there. This either installs whole or is absent and says so on import.

Convolution: an impulse response applied properly, rather than imitated.

Not a CircuitPython module, and not from micropython-vst3's engine either --
audiodsp adds it. It is the one effect on the catalogue the others cannot
approximate. A plate emulation is a network of delays that *sounds like* a
plate; a convolution of a plate's recorded impulse *is* that plate. The same
node is a hall, a guitar cabinet, a spring tank or a telephone, depending only
on which impulse it was handed::

    cab = audiospace.Convolver(impulse=taps, max_taps=2048, mix=1.0)
    cab.play(source)
    audio_out.play(cab)

or, with no file to load::

    hall = audiospace.Convolver(max_taps=48000, ir_channels=2)
    hall.synthesize(decay=2.4, damping_hz=4000, predelay_ms=25,
                    diffusion_ms=12, seed=4)
    hall.set(mix=0.35)

`wet_gain` (0 to 4, default 1.0) scales the wet path alone, after the
impulse and `synthesize`'s unit-energy normalisation: it moves a room's level
without touching the dry or the mix law. NaN and anything below 0 are 0; at
1.0 the node renders exactly what it renders without it.

`impulse` is int16 frames, interleaved if `impulse_channels` is 2. `max_taps`
sizes the convolver and cannot grow afterwards -- see the module docstring in
shared/audiodsp_convolve.h for what a partition costs, because on a
microcontroller that number decides whether an impulse fits at all.

**The output lags the input by `latency` frames** (one partition, 5.3 ms at
48 kHz). A block cannot be transformed before it is complete, and removing
that would mean a non-uniform partitioning scheme worth roughly triple the
code -- which matters only when monitoring a live player. A convolver with no
impulse loaded passes its input through with no latency at all: an impulse
that has not arrived is a missing setting, not a null room.
"""

import _audiodsp
from audiocore import (
    _GET_BUFFER_DONE as GET_BUFFER_DONE,
    _GET_BUFFER_ERROR as GET_BUFFER_ERROR,
    _GET_BUFFER_MORE_DATA as GET_BUFFER_MORE_DATA,
    _AudioSample, _get_bytes,
)
from audiodelays import Flanger as _Flanger, _FLANGER_MIX_RAMP_MAX

__version__ = _audiodsp.__version__
__revision__ = _audiodsp.__revision__


FRAMES = _audiodsp.FEEDBACK_DELAY_FRAMES

#: Option name -> the native configure() slot. Kept in the order
#: shared/audiodsp_feedback_delay.h declares, which is the order the
#: MicroPython bindings list them in too.
_ECHO_OPTIONS = {
    "delay_ms": 0,
    "feedback": 1,
    "mix": 2,
    "damping_hz": 3,
    "cut_hz": 4,
    "wow_hz": 5,
    "wow_depth_ms": 6,
    "cross_feed": 7,
    "loop_drive": 8,
    "input_pan": 9,
    "delay_slew": 10,
    "wow_am_depth": 11,
    "loop_semitones": 12,
    "loop_window_ms": 13,
    "delay_frames": 14,
    "wow_depth_ramp_ms": 15,
}


class FeedbackDelay(_AudioSample):
    def __init__(self, *, sample_rate=48000, max_delay_ms=250.0, **options):
        channel_count = int(options.pop("channel_count", 2))
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        options.pop("sample_rate", None)
        options.pop("max_delay_ms", None)
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self._deinited = False
        self._source = None
        self._pending = b""
        self._source_done = False
        if max_delay_ms <= 0:
            raise ValueError("max_delay_ms must be positive")
        self._state = _audiodsp.FeedbackDelayState(
            sample_rate=self.sample_rate, max_delay_ms=float(max_delay_ms),
            channel_count=channel_count)
        # The default delay is half the line rather than all of it, so a
        # caller who sizes the line and says nothing else still hears repeats.
        self._apply(options)
        self._state.finish()

    def _apply(self, options):
        # One setting in two units: a call naming both would be decided by
        # keyword order.
        if "delay_ms" in options and "delay_frames" in options:
            raise TypeError("give delay_ms or delay_frames, not both")
        for name, value in options.items():
            # wow_shape is a buffer, not a number, so it does not go through
            # configure()'s float table.
            if name == "wow_shape":
                self._state.set_wow_shape(value)
                continue
            slot = _ECHO_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown FeedbackDelay option %r" % (name,))
            self._state.configure(slot, float(value))

    def set(self, **options):
        """Change settings mid-stream. The line and the filters keep their
        contents; only what the loop does to them changes."""
        self._check()
        self._apply(options)

    def clear(self):
        """Empty the line and the loop filters."""
        self._check()
        self._state.reset()

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        self._check()
        self._source = source
        self._pending = b""
        self._source_done = False

    def stop(self):
        self._source = None
        self._pending = b""
        self._source_done = False

    def _release(self):
        self.stop()
        # The line goes with the node, not with the object: a class that
        # keeps a reference to a released node should not go on holding it.
        self._state = None

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset clears what this node holds of its own and keeps the
        # source frames it has already taken, the rule CircuitPython's effects
        # follow and the one clear() always had: the source was not reset, so
        # dropping them would skip that much of it.
        # Unlike audiotone.Dynamics, all of its own state goes. A delay's whole
        # state is audible: a chain restarted with the old repeats still in
        # the line plays the previous take over the new one.
        self._state.reset()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        width = 2 * self.channel_count
        while produced < FRAMES:
            if not self._pending:
                # The buffer that came with GET_BUFFER_DONE was the source's
                # last. Let go of it, as audiodelays' effects do, and ring the
                # repeats out on silence below (audiodsp#180).
                if self._source_done:
                    self._source = None
                    self._source_done = False
                if self._source is None:
                    break
                result, data = _get_bytes(self._source)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    # A source that ends with nothing in hand is done with
                    # too. One that has nothing this time is asked again
                    # next block.
                    if result == GET_BUFFER_DONE:
                        self._source = None
                    break
                self._pending = data[:len(data) // width * width]
                self._source_done = result == GET_BUFFER_DONE
            run = min(FRAMES - produced, len(self._pending) // width)
            output += self._state.process(self._pending[:run * width])
            self._pending = self._pending[run * width:]
            produced += run
        # Whatever the source did not fill is rendered from silence, so the
        # block is always full and the repeats ring out after the source ends
        # instead of freezing until it comes back (audiodsp#180). Once it has
        # ended, the node rests and silence costs nothing. A node in the
        # middle of a live graph never reports itself finished.
        if produced < FRAMES:
            output += self._state.process_silence(FRAMES - produced)
        return GET_BUFFER_MORE_DATA, self._publish(output)


#: Delay lines the network owns, and the length `delays` must have.
LINES = _audiodsp.TANK_LINES
#: Output taps the tap table may carry, four values each.
MAX_TAPS = _audiodsp.TANK_MAX_TAPS

#: Option name -> the native configure() slot. Kept in the order
#: shared/audiodsp_tank.h declares, which is the order the MicroPython bindings
#: list them in too.
_VERB_OPTIONS = {
    "decay": 0,
    "diffusion": 1,
    "damping_hz": 2,
    "bandwidth_hz": 3,
    "low_cut_hz": 4,
    "predelay_ms": 5,
    "mod_depth_ms": 6,
    "mod_rate_hz": 7,
    "drive": 8,
    "width": 9,
    "tone_db": 10,
    "mix": 11,
}

#: Keywords that shape the allocation rather than setting an option. The first
#: three are constructor-only, and `set()` refuses them rather than silently
#: ignoring them; `delays` and `taps` in `set()` re-cut the network in place.
_SHAPE = ("sample_rate", "channel_count", "max_predelay_ms", "delays", "taps")
_FIXED = ("sample_rate", "channel_count", "max_predelay_ms")


class Tank(_AudioSample):
    def __init__(self, *, sample_rate=48000, max_predelay_ms=200.0, delays=None,
                 taps=None, **options):
        channel_count = int(options.pop("channel_count", 2))
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        for name in _SHAPE:
            options.pop(name, None)
        if max_predelay_ms < 0:
            raise ValueError("max_predelay_ms must not be negative")
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self._deinited = False
        self._source = None
        self._pending = b""
        self._source_done = False
        self._state = _audiodsp.TankState(
            sample_rate=self.sample_rate,
            max_predelay_ms=float(max_predelay_ms),
            channel_count=channel_count,
            delays=None if delays is None else [float(v) for v in delays],
            taps=None if taps is None else [float(v) for v in taps])
        self._apply(options)
        self._state.finish()

    def _apply(self, options):
        for name, value in options.items():
            slot = _VERB_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown Tank option %r" % (name,))
            self._state.configure(slot, float(value))

    def set(self, **options):
        """Change settings mid-stream. The lines keep their contents; only what
        the network does to them changes.

        `delays` and `taps` are the exception: either one re-cuts the network
        in place, and every line and filter starts empty, exactly as a newly
        built tank's would. The source, and any source frames the tank has
        pulled and not yet played, stay where they are, so the dry does not
        skip (audiodsp#169). A class that changes a reverb's size or character
        used to need a new node for it, and the frames went with the old one.
        `sample_rate`, `channel_count` and `max_predelay_ms` are fixed at
        construction."""
        self._check()
        for name in _FIXED:
            if name in options:
                raise TypeError("%r is fixed at construction" % (name,))
        delays = options.pop("delays", None)
        taps = options.pop("taps", None)
        for name in options:
            if name not in _VERB_OPTIONS:
                raise TypeError("unknown Tank option %r" % (name,))
        if delays is not None or taps is not None:
            self._state.recut(
                None if delays is None else [float(v) for v in delays],
                None if taps is None else [float(v) for v in taps])
        self._apply(options)
        self._state.finish()

    def clear(self):
        """Empty every line and every filter."""
        self._check()
        self._state.reset()

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        self._check()
        self._source = source
        self._pending = b""
        self._source_done = False

    def stop(self):
        self._source = None
        self._pending = b""
        self._source_done = False

    def _release(self):
        self.stop()
        # The lines go with the node, not with the object: a class that keeps
        # a reference to a released tank should not go on holding them.
        self._state = None

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset clears what this node holds of its own and keeps the
        # source frames it has already taken, the rule CircuitPython's effects
        # follow and the one clear() always had: the source was not reset, so
        # dropping them would skip that much of it.
        # Unlike audiotone.Dynamics, all of its own state goes. A reverberation tail
        # is entirely state: a chain restarted with the old tail still in the
        # lines plays the previous take underneath the new one.
        self._state.reset()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        width = 2 * self.channel_count
        while produced < FRAMES:
            if not self._pending:
                # The buffer that came with GET_BUFFER_DONE was the source's
                # last. Let go of it, as audiodelays' effects do, and ring the
                # tail out on silence below (audiodsp#180).
                if self._source_done:
                    self._source = None
                    self._source_done = False
                if self._source is None:
                    break
                result, data = _get_bytes(self._source)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    # A source that ends with nothing in hand is done with
                    # too. One that has nothing this time is asked again
                    # next block.
                    if result == GET_BUFFER_DONE:
                        self._source = None
                    break
                self._pending = data[:len(data) // width * width]
                self._source_done = result == GET_BUFFER_DONE
            run = min(FRAMES - produced, len(self._pending) // width)
            output += self._state.process(self._pending[:run * width])
            self._pending = self._pending[run * width:]
            produced += run
        # Whatever the source did not fill is rendered from silence, so the
        # block is always full and the tail rings out after the source ends
        # instead of freezing until it comes back (audiodsp#180). Once it has
        # ended, the node rests and silence costs nothing. A node in the
        # middle of a live graph never reports itself finished.
        if produced < FRAMES:
            output += self._state.process_silence(FRAMES - produced)
        return GET_BUFFER_MORE_DATA, self._publish(output)


MAX_PARTITIONS = _audiodsp.CONVOLVE_MAX_PARTITIONS

_CONVOLVE_OPTIONS = {"mix": 0, "wet_gain": 1}


def _frames_of(impulse, channels):
    data = bytes(impulse)
    if len(data) % (2 * channels):
        raise ValueError("impulse length must be whole int16 frames")
    return data, len(data) // (2 * channels)


class Convolver(_AudioSample):
    def __init__(self, impulse=None, impulse_channels=1, sample_rate=48000,
                 max_taps=0, ir_channels=0, gain=None, mix=None,
                 channel_count=2, wet_gain=None):
        gain = 1.0 if gain is None else gain
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        if impulse_channels not in (1, 2):
            raise ValueError("impulse_channels must be 1 or 2")
        taps = b""
        tap_frames = 0
        if impulse is not None:
            taps, tap_frames = _frames_of(impulse, impulse_channels)

        # Capacity comes from `max_taps` when given, from the impulse when
        # not, and otherwise from a default that is a cabinet rather than a
        # hall: a convolver sized for a second of reverb costs a megabyte, and
        # nobody should get that by leaving an argument out.
        if not max_taps:
            max_taps = tap_frames or 4096
        max_taps = max(max_taps, tap_frames)
        partitions = (max_taps + FRAMES - 1) // FRAMES
        if partitions > MAX_PARTITIONS:
            raise ValueError("impulse is too long")
        if not ir_channels:
            ir_channels = impulse_channels
        if ir_channels not in (1, 2):
            raise ValueError("ir_channels must be 1 or 2")

        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self._deinited = False
        self._source = None
        self._pending = b""
        self._source_done = False
        self._max_taps = partitions * FRAMES
        self._state = _audiodsp.ConvolverState(
            sample_rate=self.sample_rate, partitions=partitions,
            ir_channels=ir_channels, channel_count=channel_count)
        if mix is not None:
            self._state.configure(0, float(mix))
        if wet_gain is not None:
            self._state.configure(1, float(wet_gain))
        if tap_frames:
            self._state.load(taps, impulse_channels, float(gain))

    def _apply(self, options):
        for name, value in options.items():
            slot = _CONVOLVE_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown Convolver option %r" % (name,))
            self._state.configure(slot, float(value))

    def set(self, **options):
        """Change settings mid-stream: `mix` and `wet_gain`. Everything
        else about a convolver is the impulse, which `load` and `synthesize`
        replace. Either acts from the block after the one in flight."""
        self._check()
        self._apply(options)

    def load(self, impulse, channels=1, gain=None):
        """Replace the impulse. Deliberately does not grow the convolver to
        fit -- the capacity was chosen at construction and something
        downstream may already be pulling, so an impulse longer than the room
        made for it is a sizing mistake worth hearing about.

        On a convolver already carrying an impulse, the audio in flight is
        kept, as `synthesize` keeps it: no frame is dropped or repeated, the
        block being played out crossfades from the old impulse to the new,
        and from the next block on the new impulse rings on the history as
        if it had always been loaded, so a set of cabinets or rooms can be
        stepped through while audio plays. A convolver with nothing loaded
        starts its one-partition latency from empty here, and an empty
        impulse unloads it back to that passthrough."""
        gain = 1.0 if gain is None else gain
        self._check()
        if channels not in (1, 2):
            raise ValueError("channels must be 1 or 2")
        taps, frames = _frames_of(impulse, channels)
        if frames > self._max_taps:
            raise ValueError("impulse is longer than max_taps")
        self._state.load(taps, channels, float(gain))

    def synthesize(self, decay=None, damping_hz=None, predelay_ms=None,
                   diffusion_ms=None, seed=1):
        """Build a decaying-noise impulse in place, filling the whole
        capacity, so a reverb is available without a file to load.

        `decay` is the -60 dB time in seconds; `damping_hz` rolls the tail's
        top off (0 leaves it bright); `predelay_ms` is silence before anything
        arrives; `diffusion_ms` fades the tail in rather than starting it at
        full amplitude, which is what stops a synthetic impulse reading as a
        burst of noise. `seed` picks the room -- two seeds are two different
        halls of the same size, and with `ir_channels=2` the two channels get
        different noise under one envelope, which is one room in stereo rather
        than two rooms. Each side is normalised to unit energy on its own, so
        the room sits in the middle whatever the arguments (audiodsp#164).

        On a convolver already carrying an impulse, the audio in flight is
        kept: no frame is dropped or repeated, the block being played out
        crossfades from the old room to the new, and from the next block on
        the new room rings on the history as if it had always been loaded
        (audiodsp#163). A convolver with nothing loaded starts its
        one-partition latency from empty here, as it always has."""
        decay = 2.0 if decay is None else decay
        damping_hz = 0.0 if damping_hz is None else damping_hz
        predelay_ms = 0.0 if predelay_ms is None else predelay_ms
        diffusion_ms = 0.0 if diffusion_ms is None else diffusion_ms
        self._check()
        self._state.synthesize(float(decay), float(damping_hz),
                               float(predelay_ms), float(diffusion_ms),
                               int(seed) & 0xFFFFFFFF)

    def room_peak_gain_for(self, decay=None, damping_hz=None, predelay_ms=None,
                           diffusion_ms=None, seed=1):
        """The `room_peak_gain` `synthesize` would read for the same
        arguments, without building the room: read off its taps alone, so a
        level can be set before `synthesize` and the block in flight fades to
        the new room at its new level."""
        decay = 2.0 if decay is None else decay
        damping_hz = 0.0 if damping_hz is None else damping_hz
        predelay_ms = 0.0 if predelay_ms is None else predelay_ms
        diffusion_ms = 0.0 if diffusion_ms is None else diffusion_ms
        self._check()
        return self._state.room_peak(float(decay), float(damping_hz),
                                     float(predelay_ms), float(diffusion_ms),
                                     int(seed) & 0xFFFFFFFF)

    def clear(self):
        """Drop the history and the block in flight. The impulse stays: that
        is a setting, not audio."""
        self._check()
        self._state.reset()

    @property
    def taps(self):
        """Frames of impulse currently loaded, rounded up to a partition.
        Zero means the convolver is passing its input through."""
        return self._state.taps()

    @property
    def room_peak_gain(self):
        """The most the room the last `synthesize` built brings a low
        full-scale input back, as a linear gain, the worse of its two sides:
        the largest of its step response's magnitude and the steady-state
        peak of a full-scale square from 40 to 160 Hz in eighth-octave steps.
        At unit energy, before `wet_gain`. 0.0 before any `synthesize` and
        after a `load`, which bring their own level."""
        self._check()
        return self._state.peak_gain()

    @property
    def latency(self):
        """Frames the output trails the input by: one partition once an
        impulse is loaded, and **zero when none is**, because an unloaded
        convolver passes its input through. It used to answer one partition
        either way, which told a class that compensates to compensate for a
        delay that was not there (audiodsp#44)."""
        return FRAMES if self._state.taps() else 0

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        self._check()
        self._source = source
        self._pending = b""
        self._source_done = False

    def stop(self):
        self._source = None
        self._pending = b""
        self._source_done = False

    def _release(self):
        self.stop()
        # The line goes with the node, not with the object: a class that
        # keeps a reference to a released node should not go on holding it.
        self._state = None

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset clears what this node holds of its own and keeps the
        # source frames it has already taken, the rule CircuitPython's effects
        # follow and the one clear() always had: the source was not reset, so
        # dropping them would skip that much of it.
        # The history goes; the impulse stays. One is audio in flight and the
        # other is a setting -- reloading a room because playback restarted
        # would be both wrong and expensive.
        self._state.reset()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        width = 2 * self.channel_count
        while produced < FRAMES:
            if not self._pending:
                # The buffer that came with GET_BUFFER_DONE was the source's
                # last. Let go of it, as audiodelays' effects do, and ring the
                # room out on silence below (audiodsp#180).
                if self._source_done:
                    self._source = None
                    self._source_done = False
                if self._source is None:
                    break
                result, data = _get_bytes(self._source)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    # A source that ends with nothing in hand is done with
                    # too. One that has nothing this time is asked again
                    # next block.
                    if result == GET_BUFFER_DONE:
                        self._source = None
                    break
                self._pending = data[:len(data) // width * width]
                self._source_done = result == GET_BUFFER_DONE
            run = min(FRAMES - produced, len(self._pending) // width)
            output += self._state.process(self._pending[:run * width])
            self._pending = self._pending[run * width:]
            produced += run
        # Whatever the source did not fill is rendered from silence, so the
        # block is always full and the room rings out after the source ends
        # instead of freezing until it comes back (audiodsp#180). Once it has
        # ended, the node rests and silence costs nothing. A node in the
        # middle of a live graph never reports itself finished.
        if produced < FRAMES:
            output += self._state.process_silence(FRAMES - produced)
        return GET_BUFFER_MORE_DATA, self._publish(output)


class Flanger(_Flanger):
    """Sweep a delay with a frame count for changes to the wet/dry mix."""

    @property
    def mix_ramp(self):
        """Frames for a mix change. Zero applies it at the next block."""
        return self._mix_ramp

    @mix_ramp.setter
    def mix_ramp(self, frames):
        frames = int(frames)
        if not 0 <= frames <= _FLANGER_MIX_RAMP_MAX:
            raise ValueError("mix_ramp must be %d-%d"
                             % (0, _FLANGER_MIX_RAMP_MAX))
        self._mix_ramp = frames


__all__ = (
    "Flanger",
    "FeedbackDelay",
    "Tank",
    "Convolver",
)
