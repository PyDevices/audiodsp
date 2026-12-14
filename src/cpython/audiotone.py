# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Filter, shape and control the dynamics of audio.

A biquad and a first-order all-pass cascade that reach exact zero.

Not a CircuitPython module, and not from micropython-vst3's engine either --
audiodsp adds it. `audiofilters.Filter` (over `synthio.Biquad`) and
`audiofilters.Phaser` already do these two jobs, and both are ported
CircuitPython whose arithmetic is integer:

- `synthio.Biquad`'s recursion keeps its output memory in Q12 sample units
  and rounds to nearest, with no dither and no leak, so it can land on a
  state that reproduces itself. Fed silence after a burst, a `LowPass` at
  100 Hz holds +1 LSB, a `LowPass` at 40 Hz q=8 holds -4 LSB and the
  `Phaser` defaults hold -4 LSB -- measured to 3000 blocks, 32 seconds of
  audio, and they never decay (audiodsp#23).
- `audiofilters.Phaser` has the same defect in its own kernel: its all-pass
  memory is `int16_t` in plain sample units, so it settles on a non-zero
  word and holds it. It also clamps `feedback` to 0.1..0.9, so the
  feedback-free topology every script phaser uses is not reachable and the
  notches stop about 17 dB short of a null.

Neither is modified -- audiodsp's rule for ported code is extend, never
modify, because an argument on this port's copy of a CircuitPython module
would not exist on a stock board. This module is the extension:

    eq = audiotone.Biquad(mode=audiotone.PEAKING_EQ, frequency=3200,
                            Q=1.2, gain_db=-4.0, sample_rate=48000)
    eq.play(source)

    phase = audiotone.AllPass(stages=4, frequency=sweep, feedback=0.0,
                                mix=0.5, sample_rate=48000)
    phase.play(eq)

`buffer_size` is the size in bytes of each block handed out, as on the
CircuitPython effects: a host running 64-frame blocks passes
`buffer_size=64 * 2 * channel_count` and the filter keeps pace with it, with
no latency and coefficients that can move every 64 frames. It defaults to 256
frames, which is also the most it can be. The filter is per sample, so the
audio is the same at any size.

`frequency`, `Q`, `gain_db`, `feedback` and `mix` all accept a synthio
`BlockInput` -- an `LFO`, a `Math`, or a plain number -- read once per
processed chunk, exactly as `audiofilters.Filter` reads its own.

A `Biquad` whose `frequency`, `Q`, `gain_db` or `mode` changes while it is
playing walks to the new filter over about 20 ms rather than stepping, so a
jump in one call does not ring its old memory through the new section at
full scale (audiocomponents#162). A `mix` move on either node walks to
the new blend in a straight line over 20 ms.

Two things this does that the ported nodes cannot:

- **Silence in, silence out.** State is `float`, and any state word below
  1e-20 is written as exact zero, so a tail decays to zero and stays there.
- **`feedback=0.0` is zero**, and negative feedback is allowed. At zero an
  `AllPass` cascade at `mix=0.5` is the script phaser's equal sum, and its
  notches are true nulls.

And one convenience: `AllPass`'s `frequency` really is the frequency at
which one stage's phase passes -90 degrees, because the coefficient is the
bilinear `(tan(pi f / fs) - 1) / (tan(pi f / fs) + 1)`.
`audiofilters.Phaser` uses the small-angle form of that, which lands the
break high enough to matter, so its class has to pre-warp in Python.

A table-driven waveshaper that does its shaping above the sample rate.

Not a CircuitPython module, and not from micropython-vst3's engine either --
audiodsp adds it. `audiofilters.Distortion` exists upstream and runs one of
four fixed curves at the base rate; this one takes the curve as data and
oversamples:

    from array import array
    import audiotone

    # a soft knee at +-0.6, computed once, on the desktop
    points = 2048
    curve = array("h")
    for i in range(points):
        x = -1.0 + 2.0 * i / (points - 1)
        y = x if abs(x) <= 0.6 else (x / abs(x)) * (
            0.6 + 0.4 * (1.0 - 2.718281828 ** (-3.0 * (abs(x) - 0.6) / 0.4)))
        curve.append(max(-32768, min(32767, int(round(y * 32767)))))

    drive = audiotone.Waveshaper(
        sample_rate=48000, curve=curve, oversample=4,
        pre_gain=8.0, post_gain=0.5, mix=1.0)
    drive.play(source)
    audio_out.play(drive)

The curve is where the circuit lives: diodes in a feedback loop, diodes to
ground, a biased germanium pair are each a different shape, and none of them
is one of `Distortion`'s four. It is computed once, on CPython, and shipped
as data -- never rebuilt on the target, whose float is single-precision
where the desktop's is double, so a table built on a board would be a
different table.

`pre_gain` is the drive knob: gain into one normalised curve, rather than a
curve rebuilt on every knob move. `bias` moves the operating point. A bias
that has to move *per sample* is a second stream summed in front of this
node -- `audiomixer.Mixer` adds sample by sample -- not an argument here.

`oversample` (a power of two up to `_audiodsp.SHAPER_MAX_OVERSAMPLE`,
16 by default) is how far above the sample rate the shaping
happens, between a matched pair of polyphase all-pass half-bands. It is the
whole reason this module exists: a nonlinearity makes harmonics above
Nyquist and they fold back onto the signal, and nothing else in audiodsp
resamples at all.

A curve that reaches the rails has a cost on the way back down, though: the
band-limited version of a full-scale clipped edge does not fit in int16.
The decimator rings about a third past the rails on an edge like that --
at the base rate, after the oversampling is already done, where no factor
of it reaches -- and `post_gain` is what decides whether that overshoot
then clips. Keep `post_gain * max(abs(curve))` at or below `CLIP_HEADROOM`
(about 0.74 of full scale) for a curve that reaches the rails, and put the
rest of the wanted level on a mixer voice after this node rather than on
this knob. Measured table: `docs/dev/upstream-record.md`, "`audiotone`"
(audiodsp#99).

`hysteresis` is off by default and is the one thing a table cannot do: give
the curve a memory, so a slow triangle in and out traces two different paths
and encloses an area. At zero the node is a static table, sample for sample.

A new module rather than arguments on `Distortion`, deliberately: an argument
added to audiodsp's copy of a CircuitPython module would not exist on a stock
board, so an effect written against it would silently be a different effect
there. This either installs whole or is absent and says so on import.

`SampleHold` is the module's other node and the same argument again, one
layer down: the waveshaper quantises the value, the hold quantises the time,
and neither belongs bolted onto a module CircuitPython ships. See its
docstring.

A transistor ladder filter: four one-pole stages round a feedback loop
with an odd saturator inside the loop.

Not a CircuitPython module, and not from micropython-vst3's engine either --
audiodsp adds it. `audiofilters.Filter` reproduces a resonant low-pass, and
this is not a better one: it is the thing a cascade of biquads cannot be,
because a biquad cascade is linear and a ladder's character is what its
feedback loop's nonlinearity does.

    ladder = audiotone.Ladder(
        sample_rate=48000, cutoff_hz=800, resonance=3.6, drive=2.5)
    ladder.play(source)
    audio_out.play(ladder)

`resonance` is the classic 0..4 feedback: at 4 the loop sustains a tone of
its own, at the cutoff, from silence, and the saturator inside the loop is
what stops that tone growing without bound. Below 4 it is a resonant
low-pass whose peak sharpens as the number rises. `drive` is a linear gain
into the loop, so how hard the saturator is hit -- and therefore how much of
the growl there is -- follows the input level, the way it does in the
circuit. `poles` taps the output from the first, second, third or fourth
stage (6, 12, 18 or 24 dB an octave); the feedback is always the fourth, so
the resonance is the same filter's at every tap. `passband_comp` gives back
the passband the feedback subtracts, 0 for none (the default, which is what
the circuit does) and 1 for all of it. `oversample` runs the loop at twice
the rate so the harmonics the saturator makes fold back less; it is on by
default, because half the cost is the wrong saving on the one node whose job
is to distort. `mix` is a plain crossfade, 0 a wire and 1 the filter.

`cutoff` is an audio input that moves the cutoff every sample, which is what
filter FM at an audio rate needs: `set(cutoff_hz=...)` moves it once a block,
and a cutoff swept by an audio-rate signal that way buzzes at the block rate.
Connect it with `modulate(cutoff=source)` or in the constructor. Only its
first channel is read, as a fraction `v` of full scale (-1..1), and the
cutoff is `cutoff_hz * 2 ** (v * cutoff_octaves)`, clamped to the same band
`cutoff_hz` is. `cutoff_octaves` defaults to 10, the same scale as
`audiovoices`'s pitch input. An input that is not connected, or runs
dry, counts as zero, and zero is the filter exactly as `cutoff_hz` sets it.

    ladder.modulate(cutoff=lfo)
    ladder.set(cutoff_octaves=2.0)

`buffer_size` is the size in bytes of each block handed out, as on the
CircuitPython effects: a host running 64-frame blocks passes
`buffer_size=64 * 2 * channel_count` and the filter keeps pace with it, with
no latency and a cutoff that can move every 64 frames. It defaults to 256
frames, which is also the most it can be. The filter is the same at any size.

A module of its own rather than arguments on `audiofilters.Filter`,
deliberately: an argument added to audiodsp's copy of a CircuitPython module
would not exist on a stock board, so an effect written against it would
silently be a different effect there. This either installs whole or is absent
and says so on import.

Envelope-follower dynamics processing: compression, limiting, downward
expansion, gating and transient shaping.

Unlike the rest of this package, `audiotone` is not a CircuitPython module.
It comes from micropython-vst3's `vstaudio` engine, which grew it for its
effects library, and it is provided here for MicroPython, CPython and patched
CircuitPython alike.

    node = audiotone.Dynamics(
        audiotone.DYN_COMPRESS, sample_rate=48000,
        threshold_db=-24, ratio=4, knee_db=6, attack_ms=10, release_ms=120)
    node.play(source)          # any audiosample: 16-bit signed stereo
    audio_out.play(node)

`sidechain_hz` high-passes the detector without touching the audio, which is
how the de-essers in the effects library are built. `gain_reduction_db()`
reports what the last processed frame was reduced by, for a meter.

`lookahead_ms` holds the audio back while the detector reads ahead of it, so
the gain is already down by the time the peak arrives - the difference
between a brickwall limiter that catches transients and one that overshoots
them. It is latency the whole chain pays, capped at 50 ms, and it costs a
buffer that is allocated only if asked for. `true_peak=True` adds the peak
*between* samples to what the detector sees, which is where an inter-sample
over hides. Both default off: a Dynamics built without them is the node
exactly as it was.

Twenty-one further options came with the effect classes, every one of them
default-off and every one of them a fixed trait of a named circuit that
tuning the shipped knobs cannot reach. See docs/dev/upstream-record.md for the
measurements; briefly:

* ``detector="rms"`` with ``rms_ms`` averages a mean square instead of
  rectifying a peak, so a sine and a square of equal RMS get the same gain.
* ``feedback_detector=True`` reads the frame the node last put out rather
  than this frame's input - the side chain tapped after the gain cell, as a
  1176, an LA-2A and a Fairchild all do. ``key(sample)`` feeds the detector
  from a different stream entirely, and ``key_listen=True`` puts the
  detector's own signal on the output.
* ``true_peak=2`` replaces the half-band estimate with a 4x polyphase
  reconstruction - four phases of twelve taps, BS.1770 Annex 2's shape,
  though not its coefficients - which reads a worst-phase tone within
  0.26 dB where the estimate under-reads by 1.24 dB at a quarter of the
  sample rate.
* ``sidechain_lp_hz`` puts the top on the key band ``sidechain_hz`` opened
  the bottom of, and ``sidechain_poles=2`` cascades a second pole through
  both, taking the skirt from 6 to 12 dB/octave.
* ``depth_db`` replaces the expander's fixed -60 dB and the gate's fixed
  -80 dB floors. Positive means unset, because a depth is an attenuation.
* ``hold_ms`` (with ``hysteresis_db``) swaps the gate's memoryless gain
  computer for a closed/attack/hold/decay machine: once the attack starts it
  runs to full open whatever the key does next, and holds there.
* ``relative_threshold=True`` drives the gain computer with the side-chained
  level minus the full-band level, so a fixed spectral balance gets the same
  reduction wherever it sits in the level range.
* ``program_attack=True`` scales the attack coefficient by the overshoot, so
  20 dB over is caught about three times faster than 10 dB over.
* ``transient_fast_attack_ms``, ``transient_fast_release_ms``,
  ``transient_slow_attack_ms`` and ``transient_slow_release_ms`` expose the
  transient shaper's four detector time constants, which were literals.
  ``slow_hold_ms`` makes the slow envelope a peak-hold, and
  ``transient_dual=True`` runs a second, slower pair
  (``sustain_fast_attack_ms`` and its three siblings) for the sustain
  section so both differences apply at once instead of one being selected.
"""

import _audiodsp
from audiocore import (
    GET_BUFFER_DONE, GET_BUFFER_ERROR, GET_BUFFER_MORE_DATA, _AudioSample, _sample_method, get_buffer, reset_buffer,
)

__version__ = _audiodsp.__version__
__revision__ = _audiodsp.__revision__


FRAMES = _audiodsp.FILTER_F32_FRAMES
MAX_STAGES = _audiodsp.FILTER_F32_MAX_STAGES

#: Filter shapes, numbered exactly as `synthio.FilterMode` numbers them, so
#: `mode=synthio.FilterMode.NOTCH.value` and `mode=audiotone.NOTCH` are the
#: same request.
LOW_PASS = 0
HIGH_PASS = 1
BAND_PASS = 2
NOTCH = 3
PEAKING_EQ = 4
LOW_SHELF = 5
HIGH_SHELF = 6

MODES = (LOW_PASS, HIGH_PASS, BAND_PASS, NOTCH, PEAKING_EQ, LOW_SHELF,
         HIGH_SHELF)

#: Option name -> the native configure() slot, in the order
#: shared/audiodsp_filter_f32.h declares them, which is the order the
#: MicroPython bindings list them in too.
_BIQUAD_OPTIONS = ("mode", "frequency", "Q", "gain_db", "mix")
_ALLPASS_OPTIONS = ("frequency", "feedback", "mix")


def _value(value):
    """Resolve a synthio BlockInput, or pass a plain number through.

    The same helper audiofilters.py uses, and for the same reason: the
    MicroPython bindings call synthio_block_slot_get_limited() at exactly
    this point in the loop, so both targets read a block once per chunk and
    neither evaluates one inside the sample loop.
    """
    evaluator = getattr(value, "_evaluate", None)
    if evaluator is not None:
        from synthio import _CLOCK
        return float(evaluator(_CLOCK.tick))
    return float(value.value if hasattr(value, "value") else value)


def _biquad_frames_for(buffer_size, channel_count):
    """Frames per block for a `buffer_size` in bytes, as the CircuitPython
    effects take it; None is the default block."""
    if buffer_size is None:
        return FRAMES
    width = 2 * channel_count
    buffer_size = int(buffer_size)
    if buffer_size < width or buffer_size % width or \
            buffer_size > FRAMES * width:
        raise ValueError(
            "buffer_size must be whole frames, from one to %d" % FRAMES)
    return buffer_size // width


class _Node(_AudioSample):
    """The pull loop both classes share.

    Deliberately the same shape as `audiospace.FeedbackDelay`'s: fetch a
    source block, process it in runs of at most FRAMES frames, and hand a
    starved chain silence rather than a short block, because this sits in
    the middle of a live graph and never reports itself finished.
    """

    _options = ()

    def _init_format(self, sample_rate, channel_count, buffer_size=None):
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        if int(sample_rate) < 1:
            raise ValueError("sample_rate must be at least 1")
        self._frames = _biquad_frames_for(buffer_size, channel_count)
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = self._frames * 2 * channel_count
        self._deinited = False
        self._source = None
        self._pending = b""

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        self._check()
        self._source = source
        self._pending = b""

    def stop(self):
        self._source = None
        self._pending = b""

    def _release(self):
        self.stop()

    def clear(self):
        """Zero the recursion. A filter's state is audible: a chain restarted
        with the previous take still in it plays that take's tail over the
        new one."""
        self._check()
        self._state.reset()

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset clears what this node holds of its own and keeps the
        # source frames it has already taken, the rule CircuitPython's effects
        # follow and the one clear() always had: the source was not reset, so
        # dropping them would skip that much of it.
        self._state.reset()

    def _refresh(self):
        """Read every block input once and hand the values to the kernel.

        The kernel clamps, not this: doing it in one place is what keeps the
        four targets identical.
        """
        for slot, name in enumerate(self._options):
            self._state.configure(slot, _value(getattr(self, name)))
        self._state.finish()

    def _apply_blocks(self, frames):
        """Advance the block layer by one chunk, then read it.

        Same point in the loop `audiofilters/Filter.c` reads its own, and the
        MicroPython twin ticks and reads in exactly this order.
        """
        from synthio import _advance_blocks
        _advance_blocks(self.sample_rate, frames)
        self._refresh()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        width = 2 * self.channel_count
        output = bytearray()
        produced = 0
        frames = self._frames
        while produced < frames:
            if not self._pending:
                if self._source is None:
                    break
                result, data = get_buffer(self._source, False, 0)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    break
                self._pending = data[:len(data) // width * width]
            run = min(frames - produced, len(self._pending) // width)
            self._apply_blocks(run)
            output += self._state.process(self._pending[:run * width])
            self._pending = self._pending[run * width:]
            produced += run
        if produced == 0:
            return GET_BUFFER_MORE_DATA, self._publish(bytes(frames * width))
        return GET_BUFFER_MORE_DATA, self._publish(output)


class Biquad(_Node):
    """One RBJ section, float state, exact-zero tail."""

    _options = _BIQUAD_OPTIONS

    def __init__(self, *, mode=LOW_PASS, frequency=1000.0, Q=None,
                 gain_db=0.0, mix=1.0, sample_rate=48000, channel_count=2,
                 buffer_size=None):
        Q = 0.7071067811865475 if Q is None else Q
        self._init_format(sample_rate, channel_count, buffer_size)
        self.mode = mode
        self.frequency = frequency
        self.Q = Q
        self.gain_db = gain_db
        self.mix = mix
        self._state = _audiodsp.BiquadF32State(
            sample_rate=self.sample_rate, channel_count=self.channel_count)

    @property
    def mode(self):
        return self._mode

    @mode.setter
    def mode(self, value):
        # Not a BlockInput: it selects the algebra, not a value in it, and a
        # mode that could arrive mid-block would mean recomputing the whole
        # coefficient set from a number nobody chose.
        value = int(value)
        if value not in MODES:
            raise ValueError("mode must be one of audiotone.MODES")
        self._mode = value

    @property
    def coefficients(self):
        """`(b0, b1, b2, a1, a2)`, normalized, at the settings in force.

        Reads the block inputs but does not advance them, so looking at this
        does not move an LFO along.
        """
        self._refresh()
        return self._state.coefficients()


class AllPass(_Node):
    """A first-order all-pass cascade with unclamped feedback.

    `stages` is fixed at construction, because it sizes the state. `mix` is a
    crossfade: 0 is a wire, 0.5 is the equal sum of dry and cascade that the
    script phasers make -- and where the notches are deepest -- and 1 is the
    bare cascade, which is magnitude-flat and so sounds like nothing.
    """

    _options = _ALLPASS_OPTIONS

    def __init__(self, *, stages=4, frequency=1000.0, feedback=0.0, mix=1.0,
                 sample_rate=48000, channel_count=2, buffer_size=None):
        stages = int(stages)
        if stages < 1 or stages > MAX_STAGES:
            raise ValueError("stages must be between 1 and %d" % MAX_STAGES)
        self._init_format(sample_rate, channel_count, buffer_size)
        self._stages = stages
        self.frequency = frequency
        self.feedback = feedback
        self.mix = mix
        self._state = _audiodsp.AllPassF32State(
            sample_rate=self.sample_rate, channel_count=self.channel_count,
            stages=stages)

    @property
    def stages(self):
        return self._stages

    @property
    def coefficient(self):
        """The all-pass coefficient at the frequency in force.

        Reads the block inputs but does not advance them, so looking at this
        does not move an LFO along.
        """
        self._refresh()
        return self._state.coefficient()


MAX_OVERSAMPLE = _audiodsp.SHAPER_MAX_OVERSAMPLE

#: `SampleHold`'s own block size and the largest `num` a ratio may name.
HOLD_FRAMES = _audiodsp.SAMPLEHOLD_FRAMES
MAX_HOLD_RATIO = _audiodsp.SAMPLEHOLD_MAX_RATIO

#: Option name -> the native configure() slot. Kept in the order
#: shared/audiodsp_shaper.h declares, which is the order the MicroPython
#: bindings list them in too. Append only, never renumber.
_SHAPER_OPTIONS = {
    "pre_gain": 0,
    "bias": 1,
    "post_gain": 2,
    "mix": 3,
    "hysteresis": 4,
    "hysteresis_width": 5,
    "hysteresis_bias": 6,
}

#: Group delay of the whole up/shape/down chain, in samples at the base rate,
#: per oversampling factor. Measured on the built extension rather than
#: derived: a 200 Hz..5 kHz sine in, the output's phase against the input's,
#: at 48 kHz (tools/design_halfband.py holds the filter design the numbers
#: come out of). It is flat across the audio band to within a hundredth of a
#: sample, and the magnitude response over 200 Hz..18 kHz is flat to within
#: 0.001 dB. A component reporting `latency_samples` should report the entry
#: for the factor it built with -- it is small, but it is not zero.
GROUP_DELAY_SAMPLES = {1: 0.0, 2: 2.2, 4: 3.3, 8: 3.9}

#: Above roughly this fraction of full scale, `post_gain` on a curve that
#: reaches the rails re-clips the decimator's own overshoot at the base
#: rate rather than anything the oversampling can still fix -- see the
#: docstring above and docs/dev/upstream-record.md's `audiotone` section for
#: the measured table (audiodsp#99). Documentation only, the same as
#: `GROUP_DELAY_SAMPLES` above it: neither the MicroPython usermod's module
#: globals (`src/audiotone/module.c`) nor the CircuitPython spike's
#: (`shared-bindings/audiotone/__init__.c`) export anything past
#: `__version__`/`__revision__` and the two types, so there is no second
#: target yet for this figure to agree with.
CLIP_HEADROOM = 0.74


class Waveshaper(_AudioSample):
    def __init__(self, *, sample_rate=48000, curve=None, oversample=4,
                 **options):
        channel_count = int(options.pop("channel_count", 2))
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        # Powers of two only, and no higher than the state carries: rounding
        # a stray 3 down to 2 would be a different effect than the caller
        # asked for, quietly. The extension range-checks against its own
        # AUDIODSP_SHAPER_MAX_OVERSAMPLE and raises the same message, so a
        # port that lowered the ceiling is not contradicted here.
        oversample = int(options.pop("oversample", oversample))
        if oversample < 1 or oversample & (oversample - 1):
            raise ValueError("oversample must be a power of two, 1 to %d"
                             % (_audiodsp.SHAPER_MAX_OVERSAMPLE,))
        if curve is None:
            raise ValueError("curve is required")
        options.pop("sample_rate", None)
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self.oversample = oversample
        self._deinited = False
        self._source = None
        self._pending = b""
        self._state = _audiodsp.WaveshaperState(
            sample_rate=self.sample_rate, oversample=oversample,
            channel_count=channel_count)
        self._state.load_curve(bytes(memoryview(curve).cast("B")))
        self._apply(options)

    def _apply(self, options):
        for name, value in options.items():
            if name == "curve":
                self._state.load_curve(bytes(memoryview(value).cast("B")))
                continue
            slot = _SHAPER_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown Waveshaper option %r" % (name,))
            self._state.configure(slot, float(value))
        self._state.finish()

    def set(self, **options):
        """Change settings mid-stream. The half-band memories and the play
        position keep their contents; only what the node does to them
        changes."""
        self._check()
        self._apply(options)

    def clear(self):
        """Empty the half-band memories and the play position. That is the
        whole of this node's state: it has no delay line."""
        self._check()
        self._state.reset()

    def recentre(self):
        """Put the play operator where silence would hold it without its
        memory - the operating point - once the input has been exactly zero
        for a whole block, and say whether it did. The decimator's memories
        move with it, so the output is the curve at the operating point from
        the next sample; under signal it does nothing and returns False. A
        class that blocks DC after this node uses it so a gain or curve move
        in silence plays nothing: the operator's held position otherwise
        answers silence with a constant the blocker has taken out, and the
        move steps it."""
        self._check()
        return self._state.recentre()

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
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
        self._state.reset()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        while produced < FRAMES:
            if not self._pending:
                if self._source is None:
                    break
                result, data = get_buffer(self._source, False, 0)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < 2 * self.channel_count:
                    break
                width = 2 * self.channel_count
                self._pending = data[:len(data) // width * width]
            width = 2 * self.channel_count
            run = min(FRAMES - produced, len(self._pending) // width)
            output += self._state.process(self._pending[:run * width])
            self._pending = self._pending[run * width:]
            produced += run
        # A starved chain gets silence rather than a short block: this node
        # sits in the middle of a live graph and never reports itself
        # finished. It has no tail of its own -- no delay line, no
        # reverberation -- so silence in really is silence out, once the
        # half-bands have rung down.
        if produced == 0:
            return GET_BUFFER_MORE_DATA, self._publish(
                bytes(FRAMES * 2 * self.channel_count))
        return GET_BUFFER_MORE_DATA, self._publish(output)


class SampleHold(_AudioSample):
    """A zero-order hold at an exact rational ratio: `num` frames carry
    `den` new values.

        hold = audiotone.SampleHold(source, num=48000, den=26040)

    One source frame in, one frame out, at the source's own sample rate,
    channel count and bit depth -- so this is a rate *reducer*, not a
    resampler, and the block after it is the length the block before it was.
    The value changes only when the accumulator wraps, and the accumulator is
    the exact remainder of `n * den` modulo `num`, so 26040 Hz at 48 kHz
    (reduced, 217/400) refreshes 217 times in every 400 frames forever.

    **Why it exists.** The palette's sample-and-hold was a pair of
    `audiospeed.SpeedChanger` nodes, down by the hold ratio and up by its
    reciprocal, and the pair cannot be made reciprocal: that rate is 16.16
    fixed point, so it inverts exactly only at powers of two. Measured on the
    shipped 26 040 Hz hold, the product of the two rates was
    0.9999947184696794 at 48 kHz -- one sample late per 189 339 frames -- and
    1.0000107865780592 at 44.1 kHz, one sample early per 92 708. At Mix 0.5 a
    steady 12 kHz tone swung 10.74 dB over a twelve-second render: a slow
    flange on a setting nobody was touching (audiodsp#97). Counting cannot
    drift, so this counts.

    **`num`/`den` rather than a rate in hertz**, because the rounding has to
    be the caller's. A class with a `rate_hz` knob decides how to land it on a
    pair -- `num=sample_rate, den=round(rate_hz)` is exact and is what the
    node then reports back, reduced -- and it is the class that should say
    which hold rate it actually got.

    **Latency is 0.** A refresh latches the frame it is looking at and emits
    it in the same frame, so `num == den` is a wire byte for byte. What a hold
    displaces is an event landing on a frame it drops: that arrives on the
    next kept frame, up to `ceil(num/den) - 1` frames later, which is the
    effect rather than a delay of this node.

    `set(num, den)` moves the ratio mid-stream, re-arming the accumulator when
    the reduced pair actually changes and doing nothing at all when it does
    not. `play(sample)` re-sources, in the format fixed at construction.
    `clear()` arms the accumulator and forgets the held frame, which is the
    whole of this node's state.
    """

    def __init__(self, source, num=1, den=1):
        if source is None:
            raise ValueError("source is required")
        num = int(num)
        den = int(den)
        if num < 1 or den < 1 or den > num or num > MAX_HOLD_RATIO:
            raise ValueError("num and den must be whole, den <= num (a hold "
                             "cannot invent frames)")
        self.sample_rate = int(source.sample_rate)
        self.bits_per_sample = int(source.bits_per_sample)
        self.channel_count = int(source.channel_count)
        self.samples_signed = bool(source.samples_signed)
        self.single_buffer = False
        frame_bytes = self.bits_per_sample // 8 * self.channel_count
        if frame_bytes < 1 or frame_bytes > 4:
            raise ValueError("source frames must be 1 or 2 channels of 8- or "
                             "16-bit audio")
        self._frame_bytes = frame_bytes
        self.max_buffer_length = HOLD_FRAMES * frame_bytes
        self._deinited = False
        self._source = source
        self._pending = b""
        self._source_done = False
        self._exhausted = False
        self._state = _audiodsp.SampleHoldState(num=num, den=den)
        self._num, self._den = self._state.ratio()

    @property
    def num(self):
        self._check()
        return self._num

    @property
    def den(self):
        self._check()
        return self._den

    @property
    def latency(self):
        """0, at every ratio. See the class docstring for what a hold
        displaces instead, and whose job it is to report that."""
        self._check()
        return 0

    def set(self, num, den):
        """Change the ratio mid-stream. The pair moves together or not at
        all: half a new ratio is exactly the transient state the exact
        accumulator exists to rule out."""
        self._check()
        num = int(num)
        den = int(den)
        if num < 1 or den < 1 or den > num or num > MAX_HOLD_RATIO:
            raise ValueError("num and den must be whole, den <= num (a hold "
                             "cannot invent frames)")
        self._state.configure(num, den)
        self._num, self._den = self._state.ratio()

    def clear(self):
        """Arm the accumulator and forget the held frame. That is the whole
        of this node's state: it has no delay line and no filter."""
        self._check()
        self._state.reset()

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        self._check()
        if (int(source.bits_per_sample) != self.bits_per_sample or
                int(source.channel_count) != self.channel_count):
            raise ValueError("source format does not match the one this node "
                             "was built with")
        self._source = source
        self._pending = b""
        self._source_done = False
        self._exhausted = False
        self._state.reset()

    def stop(self):
        self._source = None
        self._pending = b""
        self._exhausted = True

    def _release(self):
        self.stop()
        self._state.reset()

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        if self._source is not None:
            reset_buffer(self._source, False, 0)
        self._pending = b""
        self._source_done = False
        self._exhausted = False
        self._state.reset()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        width = self._frame_bytes
        output = bytearray()
        produced = 0
        while produced < HOLD_FRAMES:
            if not self._pending:
                if (self._source is None or self._exhausted or
                        self._source_done):
                    self._exhausted = True
                    break
                result, data = get_buffer(self._source, False, 0)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    self._exhausted = True
                    break
                self._pending = data[:len(data) // width * width]
                self._source_done = result == GET_BUFFER_DONE
            run = min(HOLD_FRAMES - produced, len(self._pending) // width)
            output += self._state.process(self._pending[:run * width], width)
            self._pending = self._pending[run * width:]
            produced += run
        # One frame in, one frame out, and the source's own ending. A node
        # that manufactured silence here would move where a chain ends, and
        # the pair of `SpeedChanger`s this replaces did not.
        if produced == 0 or self._exhausted:
            return GET_BUFFER_DONE, self._publish(output)
        return GET_BUFFER_MORE_DATA, self._publish(output)


#: Option name -> the native configure() slot. Kept in the order
#: shared/audiodsp_ladder.h declares, which is the order the MicroPython
#: bindings list them in too.
_LADDER_OPTIONS = {
    "cutoff_hz": 0,
    "resonance": 1,
    "drive": 2,
    "poles": 3,
    "passband_comp": 4,
    "oversample": 5,
    "mix": 6,
    "cutoff_octaves": 7,
    "ramp_ms": 8,
}

#: The inputs `modulate()` connects.
_INPUTS = ("cutoff",)


def _ladder_frames_for(buffer_size, channel_count):
    """Frames per block for a `buffer_size` in bytes, as the CircuitPython
    effects take it; None is the default block."""
    if buffer_size is None:
        return FRAMES
    width = 2 * channel_count
    buffer_size = int(buffer_size)
    if buffer_size < width or buffer_size % width or \
            buffer_size > FRAMES * width:
        raise ValueError(
            "buffer_size must be whole frames, from one to %d" % FRAMES)
    return buffer_size // width


class Ladder(_AudioSample):
    def __init__(self, *, sample_rate=48000, cutoff=None, **options):
        channel_count = int(options.pop("channel_count", 2))
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        options.pop("sample_rate", None)
        self._frames = _ladder_frames_for(options.pop("buffer_size", None),
                                   channel_count)
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = self._frames * 2 * channel_count
        self._deinited = False
        self._source = None
        self._pending = b""
        self._cutoff = None
        self._cutoff_channels = 1
        self._cutoff_pending = b""
        self._state = _audiodsp.LadderState(
            sample_rate=self.sample_rate, channel_count=channel_count)
        self._apply(options)
        self._state.finish()
        self._connect({"cutoff": cutoff})

    def _apply(self, options):
        for name, value in options.items():
            slot = _LADDER_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown Ladder option %r" % (name,))
            self._state.configure(slot, float(value))

    def _connect(self, inputs):
        if "cutoff" not in inputs:
            return
        sample = inputs["cutoff"]
        channels = 1
        if sample is not None:
            # Not an audio source -- a number meant for `cutoff_hz`, say --
            # is a TypeError, as it is on the native builds.
            _sample_method(sample, "_get_buffer")
            channels = int(getattr(sample, "channel_count", 1))
            if channels not in (1, 2):
                raise ValueError("an input must be mono or stereo")
        self._cutoff = sample
        self._cutoff_channels = channels
        self._cutoff_pending = b""

    def modulate(self, **inputs):
        """Connect inputs by name: `cutoff`. None disconnects it; an input
        not named is left as it is."""
        self._check()
        for name in inputs:
            if name not in _INPUTS:
                raise TypeError("unknown Ladder input %r" % (name,))
        self._connect(inputs)

    def set(self, **options):
        """Change settings mid-stream. The integrators keep their charge;
        only what the loop does to them changes. This is the call a macro
        rides on, once a block."""
        self._check()
        self._apply(options)

    def clear(self):
        """Empty the integrators and the solver's history, which also stops a
        self-oscillation."""
        self._check()
        self._state.reset()

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        self._check()
        self._source = source
        self._pending = b""

    def stop(self):
        self._source = None
        self._pending = b""

    def _release(self):
        self.stop()
        self._cutoff = None
        self._cutoff_pending = b""

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset clears what this node holds of its own and keeps the
        # source frames it has already taken, the rule CircuitPython's effects
        # follow and the one clear() always had: the source was not reset, so
        # dropping them would skip that much of it.
        # Like audiospace and unlike audiotone, all of its own state goes: a
        # self-oscillating filter restarted with its integrators still
        # charged carries the previous take's tone into the new one.
        self._state.reset()

    def _take_cutoff(self):
        # An input that has run dry counts as zero for this run.
        result, data = get_buffer(self._cutoff, False, 0)
        width = 2 * self._cutoff_channels
        data = bytes(data)
        if result == GET_BUFFER_ERROR or len(data) < width:
            return b""
        return data[:len(data) // width * width]

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        width = 2 * self.channel_count
        frames = self._frames
        while produced < frames:
            if not self._pending:
                if self._source is None:
                    break
                result, data = get_buffer(self._source, False, 0)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    break
                self._pending = data[:len(data) // width * width]
            run = min(frames - produced, len(self._pending) // width)
            cutoff = None
            if self._cutoff is not None:
                if not self._cutoff_pending:
                    self._cutoff_pending = self._take_cutoff()
                if self._cutoff_pending:
                    step = 2 * self._cutoff_channels
                    run = min(run, len(self._cutoff_pending) // step)
                    cutoff = self._cutoff_pending[:run * step]
                    self._cutoff_pending = self._cutoff_pending[run * step:]
            if cutoff is None:
                output += self._state.process(self._pending[:run * width])
            else:
                output += self._state.process_cutoff(
                    self._pending[:run * width], cutoff,
                    self._cutoff_channels)
            self._pending = self._pending[run * width:]
            produced += run
        # A starved chain gets silence rather than a short block: this node
        # sits in the middle of a live graph and never reports itself
        # finished. A self-oscillation stops with the source: the loop is
        # only advanced by frames that arrive.
        if produced == 0:
            return GET_BUFFER_MORE_DATA, self._publish(
                bytes(frames * 2 * self.channel_count))
        return GET_BUFFER_MORE_DATA, self._publish(output)


DYN_COMPRESS = 0
DYN_LIMIT = 1
DYN_EXPAND = 2
DYN_GATE = 3
DYN_TRANSIENT = 4

#: Option name -> the native configure() slot. Kept in the order
#: shared/audiodsp_dynamics.h declares, which is the order the MicroPython
#: bindings list them in too.
_DYNAMICS_OPTIONS = {
    "threshold_db": 0,
    "ratio": 1,
    "knee_db": 2,
    "makeup_db": 3,
    "attack_ms": 4,
    "release_ms": 5,
    "attack_gain_db": 6,
    "sustain_gain_db": 7,
    "sidechain_hz": 8,
    "lookahead_ms": 9,
    "true_peak": 10,
    # Options added for the effect classes. New names go on the end; these numbers
    # are the C enum's, and the C enum only ever grows.
    "transient_fast_attack_ms": 11,
    "transient_fast_release_ms": 12,
    "transient_slow_attack_ms": 13,
    "transient_slow_release_ms": 14,
    "detector": 15,
    "rms_ms": 16,
    "feedback_detector": 17,
    "sidechain_lp_hz": 18,
    "sidechain_poles": 19,
    "key_listen": 20,
    "depth_db": 21,
    "hold_ms": 22,
    "hysteresis_db": 23,
    "relative_threshold": 24,
    "program_attack": 25,
    "transient_dual": 26,
    "sustain_fast_attack_ms": 27,
    "sustain_fast_release_ms": 28,
    "sustain_slow_attack_ms": 29,
    "sustain_slow_release_ms": 30,
    "slow_hold_ms": 31,
    "gain_smooth_ms": 32,
    "feedback_gain_corrected": 33,
}

#: `detector=` reads better as a word than as a number, and the C option is a
#: float like every other, so the word is mapped here.
_DETECTORS = {"peak": 0.0, "rms": 1.0}


class Dynamics(_AudioSample):
    def __init__(self, mode=DYN_COMPRESS, /, **options):
        sample_rate = int(options.pop("sample_rate", 48000))
        channel_count = int(options.pop("channel_count", 2))
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        self.sample_rate = sample_rate
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self._deinited = False
        self._source = None
        self._pending = b""
        self._key_source = None
        self._key_pending = b""
        self._state = _audiodsp.DynamicsState(mode=int(mode),
                                             sample_rate=sample_rate,
                                             channel_count=channel_count)
        self._apply(options)
        # Only now do the unset attack/release times fall back to their
        # defaults - see shared/audiodsp_dynamics.h for why that is a separate
        # step rather than part of the initial state.
        self._state.finish()

    def _apply(self, options):
        rate = options.pop("sample_rate", None)
        if rate is not None:
            # First, whatever order the caller wrote them: the millisecond
            # options are converted against it.
            self.sample_rate = int(rate)
            self._state.set_sample_rate(self.sample_rate)
        for name, value in options.items():
            slot = _DYNAMICS_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown Dynamics option %r" % (name,))
            if name == "detector" and isinstance(value, str):
                if value not in _DETECTORS:
                    raise ValueError("detector must be 'peak' or 'rms', not "
                                     "%r" % (value,))
                value = _DETECTORS[value]
            # `true_peak` used to be forced through bool() here. It is a level
            # now (0, 1 or 2), and True still lands on 1.
            self._state.configure(slot, float(value))

    def set(self, **options):
        """Change settings mid-stream. The detector keeps its memory."""
        self._check()
        self._apply(options)

    def gain_reduction_db(self):
        """Gain applied to the most recent frame, in dB (negative = cut)."""
        return self._state.gain_reduction_db

    @property
    def playing(self):
        return self._source is not None

    def play(self, source, /):
        self._check()
        self._source = source
        self._pending = b""

    def key(self, source, /):
        """Feed the detector from `sample` instead of from the audio.

        The gain still lands on whatever `play()` is playing. Pass None to go
        back to reading the audio. A key that runs dry starves the node the
        same way an absent source does: silence, never a short block.
        """
        self._check()
        self._key_source = source
        self._key_pending = b""

    def stop(self):
        self._source = None
        self._pending = b""
        self._key_pending = b""

    def _release(self):
        self.stop()

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset clears what this node holds of its own and keeps the
        # source frames it has already taken, the rule CircuitPython's effects
        # follow and the one clear() always had: the source was not reset, so
        # dropping them would skip that much of it.
        # `_state.reset()` is `audiodsp_dynamics_reset` in the shared C, so
        # this target and the two native ones drop the same things: every
        # thing the detector remembers, including the side-chain filter
        # memory and the reported gain reduction, which used to survive
        # (audiodsp#56). What is kept is configuration.
        self._state.reset()

    def _take_key(self, wanted):
        """As many key bytes as are on hand, pulling more if the source has
        them. Short means the key ran dry."""
        while len(self._key_pending) < wanted:
            result, data = get_buffer(self._key_source, False, 0)
            data = bytes(data)
            if result == GET_BUFFER_ERROR or not data:
                break
            self._key_pending += data
        taken = self._key_pending[:wanted]
        self._key_pending = self._key_pending[len(taken):]
        return taken

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        while produced < FRAMES:
            if not self._pending:
                if self._source is None:
                    break
                result, data = get_buffer(self._source, False, 0)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < 2 * self.channel_count:
                    break
                width = 2 * self.channel_count
                self._pending = data[:len(data) // width * width]
            width = 2 * self.channel_count
            run = min(FRAMES - produced, len(self._pending) // width)
            key = b""
            if self._key_source is not None:
                key = self._take_key(run * width)
                run = len(key) // width
                if run == 0:
                    break
                key = key[:run * width]
            block = self._pending[:run * width]
            output += (self._state.process(block, key) if key
                       else self._state.process(block))
            self._pending = self._pending[run * width:]
            produced += run
        # A starved chain gets silence rather than a short block: this node
        # sits in the middle of a live graph and never reports itself finished.
        if produced == 0:
            return GET_BUFFER_MORE_DATA, self._publish(
                bytes(FRAMES * 2 * self.channel_count))
        return GET_BUFFER_MORE_DATA, self._publish(output)


__all__ = (
    "AllPass",
    "Biquad",
    "LOW_PASS",
    "HIGH_PASS",
    "BAND_PASS",
    "NOTCH",
    "PEAKING_EQ",
    "LOW_SHELF",
    "HIGH_SHELF",
    "MODES",
    "SampleHold",
    "Waveshaper",
    "Ladder",
    "Dynamics",
    "DYN_COMPRESS",
    "DYN_LIMIT",
    "DYN_EXPAND",
    "DYN_GATE",
    "DYN_TRANSIENT",
)
