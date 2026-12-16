# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Generate audio from samples, oscillators, resonators and FM voices.

Play recorded notes: N voices, each reading a buffer at its own pitch.

`audiomixer.Mixer` plays sources at their own rate and `synthio` plays
single-cycle waveforms. Neither can take a recorded note, play it a fourth
up, loop a region of it while the key is held and let the rest of it out
when the key lifts. `Sampler` does that, which is what a SoundFont
instrument and every drum machine need:

    sampler = audiovoices.Sampler(voice_count=8, sample_rate=48000)
    audio_out.play(sampler)
    sampler.voice[0].play(piano_c4, rate=44100, pitch=2 ** (5 / 12),
                          loop_start=11000, loop_end=19000,
                          loop_mode=audiovoices.LOOP_UNTIL_RELEASE,
                          attack=0.005, release=0.3)
    ...
    sampler.voice[0].release()

A buffer is mono signed 16-bit: an `array('h')`, a `memoryview` or anything
else with a buffer. `rate` is the buffer's own sample rate (the sampler's
when left out), so the step per output frame is `pitch * rate / sample_rate`
and a 44.1 kHz recording plays at the right speed through a 48 kHz output
without being told anything else.

The three loop modes are SoundFont's `sampleModes`, under their numbers:
`LOOP_NONE` (0) plays to the end and stops, `LOOP_FOREVER` (1) loops
`[loop_start, loop_end)` until `release()` or `stop()`, and
`LOOP_UNTIL_RELEASE` (3) loops while the key is held, then plays on past the
loop to the end of the buffer.

The envelope is a per-voice amplitude DAHDSR, each stage in seconds and
`sustain` a linear level, run per sample in C. `delay` postpones the start
of the sound itself rather than holding a playing sample at zero, so a drum
machine can use it for a flam without a second voice. `level`, `pan` and
`pitch` are live: a change lands at the next block, the first two as a ramp
across it so a fader move is a slope rather than a click.

A voice can also carry what a SoundFont region asks for besides its
amplitude envelope. `cutoff` (Hz) and `resonance` (dB at the cutoff above
DC) set a two-pole resonant low-pass; a cutoff of 19.9 kHz or more with no
resonance and nothing moving it is no filter, and that is the default. The
modulation envelope (`mod_delay`, `mod_attack`, `mod_hold`, `mod_decay`,
`mod_sustain`, `mod_release`) moves pitch by `mod_to_pitch` cents and the
cutoff by `mod_to_cutoff` cents at full scale. The vibrato LFO
(`vibrato_delay`, `vibrato_rate` in Hz, `vibrato_depth` in cents) moves
pitch; the modulation LFO (`lfo_delay`, `lfo_rate`) moves pitch by
`lfo_to_pitch` cents, the cutoff by `lfo_to_cutoff` cents and the level by
`lfo_to_volume` dB at its peak. Both LFOs are triangles that start at zero,
rising, after their delay. `cutoff` and `vibrato_depth` are live too, which
is how a mod wheel reaches a sounding note. These are worked out every 32
frames; a voice that uses none of them costs no more than one that never
heard of them.

Every voice is mixed in one C call per block, in float, and quantised once.
Interpolation is a 4-point Hermite, so a loop at pitch 1.0 is a wire.

A band-limited oscillator whose pitch, FM, pulse width and sync are audio
streams, read sample by sample.

Not a CircuitPython module -- audiodsp adds it. synthio's oscillator is a
wavetable whose pitch moves once per block, with no band limiting, no hard sync
and no linear FM. Everything here acts inside the block:

    osc = audiovoices.Oscillator(
        frequency=110.0, waveform=audiovoices.SAW, fm_depth=200.0)
    osc.modulate(fm=lfo, sync=master)
    audio_out.play(osc)

`waveform` is any sum of `SAW`, `PULSE`, `TRIANGLE` and `SINE`; the waveforms
it names are added. A two-channel oscillator puts `waveform_right` on the right
channel from the same phase, so one node hands out two waveforms that stay in
step. `level` is the output for a waveform's full swing, 1.0 being full scale.

The four inputs are any audio sources; only the first channel of each is read,
as a fraction `v` of full scale (-1..1):

* `pitch`: the frequency is `frequency * 2 ** (v * pitch_octaves)`.
* `fm`: plus `v * fm_depth` Hz, linear. It does not go through zero: a
  frequency below 0.1 Hz is held there.
* `pwm`: the pulse width is `pulse_width + v * pwm_depth`, kept in 0.05..0.95.
* `sync`: each rising zero crossing resets the phase. The crossing is placed
  between the two samples it fell between, so a sync is as clean as an edge.

An input that is not connected, or runs dry, counts as zero. Steps are
band-limited with PolyBLEP and the triangle's corners with PolyBLAMP, which
puts the output one sample behind the phase: that is what lets a sync edge,
which nothing can see coming, still correct the sample before it.

`buffer_size` is the size in bytes of each block handed out, as on the
CircuitPython effects, so a host running small blocks gets them without
latency. It defaults to 256 frames, which is also the most it can be.

A bank of resonators, which is what a struck object is.

Hit a drum head, a marimba bar, a bell or a wine glass and it rings as a sum
of decaying sinusoids at frequencies that are not harmonics of anything. This
node is that sum: N two-pole resonators fed the same excitation, summed in
float, and quantised once on the way out.

    bank = audiovoices.Bank(modes=9, sample_rate=48000, channel_count=1)
    bank.set_modes(((58.0, 0.55, 1.00), (92.4, 0.24, 0.38),
                    (123.9, 0.15, 0.24), (2200.0, 0.010, 0.30)))
    bank.play(stick)        # a short noise burst -- the stick or beater

`set_mode(index, frequency, decay, gain)` takes the decay as a **60 dB time
in seconds** rather than a Q, and `gain` is the peak of that mode's impulse
response, so a modal table read out of a paper goes in as published without
solving for a filter gain first.

Not a mode on `audiotone.Biquad`, and the reason is not the usual one --
`Biquad` is already audiodsp's own, so "an argument here would not exist
on a stock board" does not apply. Three things make it a different node:

- **It sums before the quantiser.** Built instead as N band-passes in
  parallel, every one of them quantises to int16 on the way out, so a mode 40
  dB down is carried in about five bits. Measured on a six-mode 58 Hz kick at
  48 kHz with identical excitation: spectral centroid **4113 Hz** out of
  `Biquad` nodes against **73.8 Hz** summed in float. The first is not a
  duller kick, it is noise wearing a kick's envelope.
- **It is parameterised by decay, not Q.** `Biquad` clamps Q to 60 and
  says why -- an RBJ section's pole radius goes to 1 as Q rises. A 3 kHz
  cymbal partial ringing for three seconds is Q = 4093, sixty-eight times
  that cap.
- **It skips finished modes.** Every state word flushes to *exact* zero, so
  "this mode has stopped" is a test that cannot be wrong by a fraction of an
  LSB, and a kit holding ten drums resident pays only for the ones sounding.

`audioutility.Splitter` also stops at four taps, so the parallel construction
is not expressible past four modes without a tree of splitters and mixers.

Six-operator FM synthesis that plays the classic six-operator voice format.

`Synth` is an audio source with a pool of voices: press and release notes on
it and play it like any other source. `Patch` is one voice, with every
parameter as an attribute, and reads and writes the 155-byte single voice and
the 4104-byte 32-voice bank the format's instruments and editors exchange.

    bank = audiovoices.Patch.bank(open("bank.syx", "rb").read())
    synth = audiovoices.Synth(voices=16, sample_rate=48000, patch=bank[0])
    synth.press(60, 100)

The engine runs in fixed point and renders identically here and on
MicroPython; this file is the CPython binding over the same C kernel.
"""

import _audiodsp
import synthio as _synthio
from audiocore import (
    _GET_BUFFER_ERROR as GET_BUFFER_ERROR,
    _GET_BUFFER_MORE_DATA as GET_BUFFER_MORE_DATA,
    _AudioSample, _get_bytes,
)

__version__ = _audiodsp.__version__
__revision__ = _audiodsp.__revision__


FRAMES = _audiodsp.SAMPLER_FRAMES
MAX_FRAMES = _audiodsp.SAMPLER_MAX_FRAMES
SAMPLER_MAX_VOICES = _audiodsp.SAMPLER_MAX_VOICES
LOOP_NONE = _audiodsp.SAMPLER_LOOP_NONE
LOOP_FOREVER = _audiodsp.SAMPLER_LOOP_FOREVER
LOOP_UNTIL_RELEASE = _audiodsp.SAMPLER_LOOP_UNTIL_RELEASE


class Note(_synthio.Note):
    """Filter one note through a Biquad or a sequence of up to four Biquads."""

    _allow_filter_cascade = True


class Synthesizer(_synthio.Synthesizer):
    """Play up to 64 notes and count presses refused while all slots are held."""

    max_polyphony = 64

    @property
    def refused(self):
        return self._refused


class SamplerVoice:
    """One of a `Sampler`'s voices. Made by the sampler, never directly."""

    def __init__(self, sampler, index):
        self._sampler = sampler
        self._index = index
        self._level = 1.0
        self._pan = 0.0
        self._pitch = 1.0
        self._cutoff = None
        self._vibrato_depth = 0.0

    def play(self, buffer, *, rate=None, pitch=None, loop_start=0,
             loop_end=None, loop_mode=LOOP_NONE, level=None, pan=None,
             delay=None, attack=None, hold=None, decay=None, sustain=None,
             release=None, cutoff=None, resonance=None, mod_delay=None,
             mod_attack=None, mod_hold=None, mod_decay=None, mod_sustain=None,
             mod_release=None, mod_to_pitch=None, mod_to_cutoff=None,
             vibrato_delay=None, vibrato_rate=None, vibrato_depth=None,
             lfo_delay=None, lfo_rate=None, lfo_to_pitch=None,
             lfo_to_cutoff=None, lfo_to_volume=None):
        """Start `buffer` (mono signed 16-bit) on this voice, replacing
        whatever it was playing, which fades out over 5 ms under the new
        note. `loop_end` left out means the end of the buffer. Raises ValueError for a loop that does not fit the buffer or
        a `loop_mode` that is not 0, 1 or 3."""
        # None is the default for each, as on MicroPython, so a caller can
        # pass on a value it was handed without checking it first.
        pitch = 1.0 if pitch is None else pitch
        level = 1.0 if level is None else level
        pan = 0.0 if pan is None else pan
        delay = 0.0 if delay is None else delay
        attack = 0.0 if attack is None else attack
        hold = 0.0 if hold is None else hold
        decay = 0.0 if decay is None else decay
        sustain = 1.0 if sustain is None else sustain
        release = 0.0 if release is None else release
        resonance = 0.0 if resonance is None else resonance
        mod_delay = 0.0 if mod_delay is None else mod_delay
        mod_attack = 0.0 if mod_attack is None else mod_attack
        mod_hold = 0.0 if mod_hold is None else mod_hold
        mod_decay = 0.0 if mod_decay is None else mod_decay
        mod_sustain = 1.0 if mod_sustain is None else mod_sustain
        mod_release = 0.0 if mod_release is None else mod_release
        mod_to_pitch = 0.0 if mod_to_pitch is None else mod_to_pitch
        mod_to_cutoff = 0.0 if mod_to_cutoff is None else mod_to_cutoff
        vibrato_delay = 0.0 if vibrato_delay is None else vibrato_delay
        vibrato_rate = 0.0 if vibrato_rate is None else vibrato_rate
        vibrato_depth = 0.0 if vibrato_depth is None else vibrato_depth
        lfo_delay = 0.0 if lfo_delay is None else lfo_delay
        lfo_rate = 0.0 if lfo_rate is None else lfo_rate
        lfo_to_pitch = 0.0 if lfo_to_pitch is None else lfo_to_pitch
        lfo_to_cutoff = 0.0 if lfo_to_cutoff is None else lfo_to_cutoff
        lfo_to_volume = 0.0 if lfo_to_volume is None else lfo_to_volume
        self._sampler._check()
        self._sampler._state.play(
            self._index, buffer,
            rate=0.0 if rate is None else float(rate), pitch=float(pitch),
            loop_start=int(loop_start),
            loop_end=0 if loop_end is None else int(loop_end),
            loop_mode=int(loop_mode), level=float(level), pan=float(pan),
            delay=float(delay), attack=float(attack), hold=float(hold),
            decay=float(decay), sustain=float(sustain),
            release=float(release),
            cutoff=0.0 if cutoff is None else float(cutoff),
            resonance=float(resonance),
            mod_delay=float(mod_delay),
            mod_attack=float(mod_attack),
            mod_hold=float(mod_hold),
            mod_decay=float(mod_decay),
            mod_sustain=float(mod_sustain),
            mod_release=float(mod_release),
            mod_to_pitch=float(mod_to_pitch),
            mod_to_cutoff=float(mod_to_cutoff),
            vibrato_delay=float(vibrato_delay),
            vibrato_rate=float(vibrato_rate),
            vibrato_depth=float(vibrato_depth),
            lfo_delay=float(lfo_delay),
            lfo_rate=float(lfo_rate),
            lfo_to_pitch=float(lfo_to_pitch),
            lfo_to_cutoff=float(lfo_to_cutoff),
            lfo_to_volume=float(lfo_to_volume),
        )
        self._level = float(level)
        self._cutoff = None if cutoff is None else float(cutoff)
        self._vibrato_depth = float(vibrato_depth)
        self._pan = float(pan)
        self._pitch = float(pitch)

    def release(self):
        """Let the key go: enter the release stage. In `LOOP_UNTIL_RELEASE`
        the voice also stops looping and plays on to the end."""
        self._sampler._check()
        self._sampler._state.release(self._index)

    def stop(self):
        """Stop the voice. It is free at once, and the note fades to
        silence over 5 ms rather than being cut."""
        self._sampler._check()
        self._sampler._state.stop(self._index)

    def deinit(self):
        """Stop the voice and let go of its buffer. A voice has nothing of
        its own to release; this is `stop()`, with no fade, under the name
        every node answers to."""
        if not self._sampler.__dict__.get("_deinited", False):
            self._sampler._state.cut(self._index)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.deinit()

    @property
    def playing(self):
        return self._sampler._state.playing(self._index)

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, value):
        self._sampler._check()
        self._level = float(value)
        self._sampler._state.set_level(self._index, self._level)

    @property
    def pan(self):
        return self._pan

    @pan.setter
    def pan(self, value):
        self._sampler._check()
        self._pan = float(value)
        self._sampler._state.set_pan(self._index, self._pan)

    @property
    def pitch(self):
        return self._pitch

    @pitch.setter
    def pitch(self, value):
        self._sampler._check()
        self._pitch = float(value)
        self._sampler._state.set_pitch(self._index, self._pitch)


    @property
    def cutoff(self):
        """The low-pass cutoff in Hz, None for no filter. Lands at the next
        32 frames; the filter starts from rest if it was off."""
        return self._cutoff

    @cutoff.setter
    def cutoff(self, value):
        self._sampler._check()
        self._cutoff = None if value is None else float(value)
        self._sampler._state.set_cutoff(
            self._index, 0.0 if value is None else self._cutoff)

    @property
    def vibrato_depth(self):
        """The vibrato LFO's depth in cents. Lands at the next 32 frames."""
        return self._vibrato_depth

    @vibrato_depth.setter
    def vibrato_depth(self, value):
        self._sampler._check()
        self._vibrato_depth = float(value)
        self._sampler._state.set_vibrato_depth(self._index,
                                               self._vibrato_depth)


class SampleBuffer(bytearray):
    """`size` zeroed bytes for a sampler's voices to read.

    On a board, the MicroPython build takes them from outside the collected
    heap, so a collection never reads them: a SoundFont arena of bytearrays
    there costs every `gc.collect()` the time to read it all. A memoryview of
    one does not keep it alive on that build, so hold the buffer itself while
    a voice plays from it. Here, a bytearray; `deinit()` empties it.
    """

    def deinit(self):
        try:
            del self[:]
        except BufferError:  # a view still holds it: freed with the last one
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.deinit()


class Sampler(_AudioSample):
    def __init__(self, *, voice_count=8, channel_count=2, sample_rate=48000,
                 buffer_size=0, bits_per_sample=16, samples_signed=True):
        voice_count = int(voice_count)
        if not 1 <= voice_count <= SAMPLER_MAX_VOICES:
            raise ValueError("voice_count must be 1 to %d" % (SAMPLER_MAX_VOICES,))
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        if sample_rate < 1:
            raise ValueError("sample_rate must be at least 1")
        # One output format, the one every other audiodsp node of ours
        # renders. The two arguments are here so a Sampler can stand where a
        # Mixer stood, and they say so if asked for anything else.
        if int(bits_per_sample) != 16 or not samples_signed:
            raise ValueError("Sampler renders signed 16-bit only")
        width = 2 * channel_count
        # 0, the default, and None both choose the size, as on MicroPython.
        if buffer_size is None or buffer_size == 0:
            frames = FRAMES
        else:
            frames = int(buffer_size) // width
            if not 1 <= frames <= MAX_FRAMES:
                raise ValueError("buffer_size must be %d to %d bytes"
                                 % (width, MAX_FRAMES * width))
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.buffer_size = frames * width
        self.max_buffer_length = frames * width
        self._deinited = False
        self._state = _audiodsp.SamplerState(
            sample_rate=self.sample_rate, channel_count=channel_count,
            frames=frames, voice_count=voice_count)
        self.voice = tuple(SamplerVoice(self, index)
                           for index in range(voice_count))

    @property
    def voice_count(self):
        return len(self.voice)

    @property
    def playing(self):
        """True while any voice sounds, a stopped note's fade included."""
        return self._state.sounding() > 0

    def stop(self):
        """Stop every voice at once, each with a voice's 5 ms fade."""
        self._check()
        for voice in self.voice:
            voice.stop()

    def _release(self):
        for index in range(len(self.voice)):
            self._state.cut(index)

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        # A host reset keeps every voice as it is, as audiomixer's does: a
        # sampler has no source to rewind, and a note that was sounding when
        # the output restarted should still be sounding afterwards.
        self._check()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        return GET_BUFFER_MORE_DATA, self._publish(self._state.render())


SAW = 1
PULSE = 2
TRIANGLE = 4
SINE = 8

#: Option name -> the native configure() slot, in the order
#: shared/audiodsp_oscillator.h declares them, which is the order the
#: MicroPython bindings list them in too.
_OSCILLATOR_OPTIONS = {
    "frequency": 0,
    "waveform": 1,
    "waveform_right": 2,
    "pulse_width": 3,
    "level": 4,
    "pitch_octaves": 5,
    "fm_depth": 6,
    "pwm_depth": 7,
}

#: The inputs, in the order the native process() takes them.
_INPUTS = ("pitch", "fm", "pwm", "sync")


def _frames_for(buffer_size, channel_count):
    if buffer_size is None:
        return FRAMES
    width = 2 * channel_count
    buffer_size = int(buffer_size)
    if buffer_size < width or buffer_size % width or \
            buffer_size > FRAMES * width:
        raise ValueError(
            "buffer_size must be whole frames, from one to %d" % FRAMES)
    return buffer_size // width


class Oscillator(_AudioSample):
    def __init__(self, *, sample_rate=48000, channel_count=1, buffer_size=None,
                 pitch=None, fm=None, pwm=None, sync=None, **options):
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self._frames = _frames_for(buffer_size, channel_count)
        self.max_buffer_length = self._frames * 2 * channel_count
        self._deinited = False
        self._inputs = [None] * 4
        self._channels = [1] * 4
        self._pending = [b""] * 4
        self._state = _audiodsp.OscillatorState(
            sample_rate=self.sample_rate, channel_count=channel_count)
        self._apply(options)
        self._state.finish()
        self._connect({"pitch": pitch, "fm": fm, "pwm": pwm, "sync": sync})

    def _apply(self, options):
        for name, value in options.items():
            slot = _OSCILLATOR_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown Oscillator option %r" % (name,))
            self._state.configure(slot, float(value))

    def _connect(self, inputs):
        for name, sample in inputs.items():
            index = _INPUTS.index(name)
            channels = 1
            if sample is not None:
                channels = int(getattr(sample, "channel_count", 1))
                if channels not in (1, 2):
                    raise ValueError("an input must be mono or stereo")
            self._inputs[index] = sample
            self._channels[index] = channels
            self._pending[index] = b""

    def set(self, **options):
        """Change settings mid-stream. The phase carries on; the change
        lands at the next block."""
        self._check()
        self._apply(options)
        self._state.finish()

    def modulate(self, **inputs):
        """Connect inputs by name: `pitch`, `fm`, `pwm`, `sync`. None
        disconnects one; an input not named is left as it is."""
        self._check()
        for name in inputs:
            if name not in _INPUTS:
                raise TypeError("unknown Oscillator input %r" % (name,))
        self._connect(inputs)

    def clear(self):
        """Phase back to zero, with nothing left of the last edge."""
        self._check()
        self._state.reset()

    def _release(self):
        self._inputs = [None] * 4
        self._pending = [b""] * 4

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        # A host reset starts the waveform again from phase zero. The input
        # frames already taken are kept, the rule CircuitPython's effects
        # follow: the inputs were not reset, so dropping them would shift
        # them against each other.
        self._state.reset()

    def _take(self, index):
        result, data = _get_bytes(self._inputs[index])
        width = 2 * self._channels[index]
        data = bytes(data)
        if result == GET_BUFFER_ERROR or len(data) < width:
            return b""
        return data[:len(data) // width * width]

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        output = bytearray()
        produced = 0
        frames = self._frames
        while produced < frames:
            run = frames - produced
            live = [None] * 4
            for index in range(4):
                if self._inputs[index] is None:
                    continue
                if not self._pending[index]:
                    self._pending[index] = self._take(index)
                    if not self._pending[index]:
                        continue
                width = 2 * self._channels[index]
                run = min(run, len(self._pending[index]) // width)
                live[index] = width
            inputs = []
            for index in range(4):
                width = live[index]
                if width is None:
                    inputs.append(None)
                    continue
                inputs.append((self._pending[index][:run * width],
                               self._channels[index]))
                self._pending[index] = self._pending[index][run * width:]
            output += self._state.process(run, tuple(inputs))
            produced += run
        return GET_BUFFER_MORE_DATA, self._publish(output)


MAX_MODES = _audiodsp.MODAL_MAX_MODES

#: Decay bounds in MILLISECONDS, as integers, matching the names the
#: MicroPython module exports. `set_mode` takes seconds as a float; these are
#: exact integer milliseconds, so nothing rounds.
MIN_DECAY_MS = 1
MAX_DECAY_MS = 30000

#: Option name -> the native configure() slot, in the order
#: shared/audiodsp_modal.h declares them, which is the order the MicroPython
#: bindings list them in too.
_MODAL_OPTIONS = {
    "mix": 0,
    "gain": 1,
}


class Bank(_AudioSample):
    def __init__(self, *, sample_rate=48000, modes=8, **options):
        channel_count = int(options.pop("channel_count", 2))
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        options.pop("sample_rate", None)
        options.pop("modes", None)
        modes = int(modes)
        if modes < 1 or modes > MAX_MODES:
            raise ValueError("modes must be 1 to %d" % (MAX_MODES,))
        self.sample_rate = int(sample_rate)
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self._deinited = False
        self._source = None
        self._pending = b""
        self._modes = modes
        self._state = _audiodsp.ModalState(
            sample_rate=self.sample_rate, channel_count=channel_count,
            modes=modes)
        self._apply(options)
        self._state.finish()

    def _apply(self, options):
        for name, value in options.items():
            slot = _MODAL_OPTIONS.get(name)
            if slot is None:
                raise TypeError("unknown Bank option %r" % (name,))
            self._state.configure(slot, float(value))

    def set(self, **options):
        """Change settings mid-stream. Modes that are ringing keep ringing."""
        self._check()
        self._apply(options)

    def set_mode(self, index, frequency, decay, gain, /):
        """One mode, positionally, because that is the order a modal table is
        published in and the order someone reading one will type."""
        self._check()
        index = int(index)
        if index < 0 or index >= self._modes:
            raise IndexError("mode index must be 0 to %d" % (self._modes - 1,))
        self._state.set_mode(index, float(frequency), float(decay),
                             float(gain))

    def set_modes(self, table, /):
        """The whole table in one call. An instrument changing kit mid-bar
        cannot afford a call per mode."""
        self._check()
        rows = list(table)
        if len(rows) > self._modes:
            raise ValueError("table has %d rows, bank holds %d"
                             % (len(rows), self._modes))
        for index, row in enumerate(rows):
            frequency, decay, gain = row
            self._state.set_mode(index, float(frequency), float(decay),
                                 float(gain))
        # Rows the table did not reach are silenced rather than left holding
        # the last kit's partials, so a shorter table is a smaller drum and
        # not a chord of two.
        for index in range(len(rows), self._modes):
            self._state.set_mode(index, 0.0, 0.001, 0.0)

    def clear(self):
        """Stop every mode ringing at once."""
        self._check()
        self._state.reset()

    @property
    def modes(self):
        return self._modes

    @property
    def ringing(self):
        """True while any mode still holds energy. Exact rather than a
        threshold, because a finished mode is flushed to exact zero."""
        self._check()
        return not self._state.silent()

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
        # All of its own state goes, for the delay's reason: a bank restarted
        # with the last take's partials still ringing plays the previous hit
        # over the new one.
        self._state.reset()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        self._state.finish()
        width = 2 * self.channel_count
        output = bytearray()
        produced = 0
        while produced < FRAMES:
            if not self._pending:
                if self._source is None:
                    break
                result, data = _get_bytes(self._source)
                data = bytes(data)
                if result == GET_BUFFER_ERROR or len(data) < width:
                    break
                self._pending = data[:len(data) // width * width]
            run = min(FRAMES - produced, len(self._pending) // width)
            output += self._state.process(self._pending[:run * width])
            self._pending = self._pending[run * width:]
            produced += run
        # A starved chain gets silence *through the bank* rather than a short
        # block. Unlike the delay beside it, the tail does keep ringing when
        # the source stops: that is the whole behaviour of a struck object,
        # and a drum whose decay ended the instant the stick left would be the
        # one thing this node exists not to be. Feeding zeros is what rings it
        # out, so the silent frames are pushed through the recursion rather
        # than written over the top of it.
        if produced < FRAMES:
            output += self._state.process(
                bytes((FRAMES - produced) * width))
        return GET_BUFFER_MORE_DATA, self._publish(output)


FM_MAX_VOICES = _audiodsp.FM_MAX_VOICES

_PATCH_BYTES = 156
_VOICE_BYTES = 155
_PACKED_BYTES = 128
_BANK_SYSEX = 4104
_BANK_DATA = 4096
_VOICE_SYSEX = 163
_MAX = _audiodsp.fm_patch_max()

# Operator fields: name -> (offset inside the operator's 21 bytes, kind).
# A kind of 4 is a tuple of four bytes, "b" a flag, anything else one byte.
_OP_FIELDS = {
    "rates": (0, 4),
    "levels": (4, 4),
    "breakpoint": (8, 1),
    "left_depth": (9, 1),
    "right_depth": (10, 1),
    "left_curve": (11, 1),
    "right_curve": (12, 1),
    "rate_scaling": (13, 1),
    "amp_mod": (14, 1),
    "velocity": (15, 1),
    "level": (16, 1),
    "fixed": (17, "b"),
    "coarse": (18, 1),
    "fine": (19, 1),
    "detune": (20, 1),
}

# Voice fields: name -> (offset, kind).
_PATCH_FIELDS = {
    "pitch_rates": (126, 4),
    "pitch_levels": (130, 4),
    "feedback": (135, 1),
    "key_sync": (136, "b"),
    "lfo_speed": (137, 1),
    "lfo_delay": (138, 1),
    "lfo_pitch_depth": (139, 1),
    "lfo_amp_depth": (140, 1),
    "lfo_key_sync": (141, "b"),
    "lfo_wave": (142, 1),
    "lfo_pitch_sens": (143, 1),
    "transpose": (144, 1),
}


def _get(data, offset, kind):
    if kind == 4:
        return tuple(data[offset:offset + 4])
    if kind == "b":
        return bool(data[offset])
    return data[offset]


def _set(data, offset, kind, name, value):
    if kind == 4:
        values = tuple(value)
        if len(values) != 4:
            raise ValueError("%s takes four values" % name)
    elif kind == "b":
        values = (1 if value else 0,)
    else:
        values = (value,)
    for index, item in enumerate(values):
        item = int(item)
        top = _MAX[offset + index]
        if item < 0 or item > top:
            raise ValueError("%s must be 0 to %d" % (name, top))
        data[offset + index] = item


class Operator:
    """One of a `Patch`'s six operators, read and written in place."""

    def __init__(self):
        raise TypeError("operators come from Patch.operators")

    @classmethod
    def _of(cls, patch, number):
        op = cls.__new__(cls)
        op._data = patch._data
        op._number = number
        op._base = (6 - number) * 21
        return op

    @property
    def number(self):
        """Which operator this is, 1 to 6."""
        return self._number

    @property
    def enabled(self):
        """False mutes the operator without changing its settings."""
        return bool(self._data[155] & (1 << (6 - self._number)))

    @enabled.setter
    def enabled(self, value):
        bit = 1 << (6 - self._number)
        if value:
            self._data[155] |= bit
        else:
            self._data[155] &= ~bit & 0x3F


class Patch:
    """One voice: six operators, the algorithm that wires them, and the rest."""

    def __init__(self):
        self._data = bytearray(_audiodsp.fm_init_voice())
        self._operators = tuple(Operator._of(self, n) for n in range(1, 7))

    @property
    def operators(self):
        """The six operators. ``operators[0]`` is operator 1."""
        return self._operators

    @property
    def algorithm(self):
        """How the six operators are wired, 1 to 32."""
        return self._data[134] + 1

    @algorithm.setter
    def algorithm(self, value):
        value = int(value)
        if value < 1 or value > 32:
            raise ValueError("algorithm must be 1 to 32")
        self._data[134] = value - 1

    @property
    def name(self):
        """Up to ten ASCII characters."""
        return "".join(chr(c) if 32 <= c < 127 else "?"
                       for c in self._data[145:155]).rstrip(" ")

    @name.setter
    def name(self, value):
        raw = str(value).encode("ascii")  # raises on anything else
        if len(raw) > 10:
            raise ValueError("a name is at most 10 characters")
        self._data[145:155] = raw + b" " * (10 - len(raw))


    def pack(self):
        """The voice as 155 bytes, in the single-voice parameter order."""
        return bytes(self._data[:_VOICE_BYTES])

    @staticmethod
    def unpack(data, /):
        """A `Patch` from 155 voice bytes, or from a 163-byte single-voice
        system exclusive message. Values past a parameter's range are
        clamped."""
        data = bytes(data)
        if len(data) == _VOICE_SYSEX:
            if (data[:2] != b"\xf0\x43" or data[2] & 0xF0 or data[3:6] != b"\x00\x01\x1b"
                    or data[-1] != 0xF7):
                raise ValueError("not a single-voice message")
            body = data[6:6 + _VOICE_BYTES]
            if _audiodsp.fm_checksum(body) != data[161]:
                raise ValueError("checksum does not match")
            data = body
        if len(data) != _VOICE_BYTES:
            raise ValueError("a voice is 155 bytes, or 163 as a message")
        patch = Patch()
        values = bytearray(data + b"\x3f")
        for index, top in enumerate(_MAX):
            if values[index] > top:
                values[index] = top
        patch._data[:] = values
        return patch

    @staticmethod
    def bank(data, /):
        """The 32 voices of a bank, as a list of `Patch`. Takes the 4104-byte
        system exclusive message, checked against its checksum, or its 4096
        data bytes alone."""
        data = bytes(data)
        if len(data) == _BANK_SYSEX:
            if (data[:2] != b"\xf0\x43" or data[2] & 0xF0 or data[3:6] != b"\x09\x20\x00"
                    or data[-1] != 0xF7):
                raise ValueError("not a 32-voice bank message")
            body = data[6:6 + _BANK_DATA]
            if _audiodsp.fm_checksum(body) != data[4102]:
                raise ValueError("checksum does not match")
            data = body
        if len(data) != _BANK_DATA:
            raise ValueError("a bank is 4104 bytes, or 4096 without its header")
        patches = []
        for index in range(32):
            patch = Patch()
            start = index * _PACKED_BYTES
            patch._data[:] = _audiodsp.fm_unpack_voice(data[start:start + _PACKED_BYTES])
            patches.append(patch)
        return patches

    @staticmethod
    def pack_bank(patches, /):
        """Up to 32 patches as a 4104-byte bank message. Missing slots are
        filled with the initial voice."""
        patches = list(patches)
        if len(patches) > 32:
            raise ValueError("a bank holds 32 voices")
        body = bytearray()
        for index in range(32):
            patch = patches[index] if index < len(patches) else Patch()
            if not isinstance(patch, Patch):
                raise TypeError("a bank holds Patch objects")
            body += _audiodsp.fm_pack_voice(bytes(patch._data))
        return (b"\xf0\x43\x00\x09\x20\x00" + bytes(body)
                + bytes((_audiodsp.fm_checksum(body), 0xF7)))


def _field(name, offset, kind, operator):
    if operator:
        def get(self):
            return _get(self._data, self._base + offset, kind)

        def put(self, value):
            _set(self._data, self._base + offset, kind, name, value)
    else:
        def get(self):
            return _get(self._data, offset, kind)

        def put(self, value):
            _set(self._data, offset, kind, name, value)
    return property(get, put)


# The fields become properties, so they show in dir() and in the stubs the
# way the MicroPython module's do.
for _name, (_offset, _kind) in _OP_FIELDS.items():
    setattr(Operator, _name, _field(_name, _offset, _kind, True))
for _name, (_offset, _kind) in _PATCH_FIELDS.items():
    setattr(Patch, _name, _field(_name, _offset, _kind, False))
del _name, _offset, _kind


class Synth(_AudioSample):
    """A polyphonic source that plays a `Patch`."""

    def __init__(self, voices=16, sample_rate=48000, channel_count=1, patch=None):
        voices = int(voices)
        if voices < 1 or voices > FM_MAX_VOICES:
            raise ValueError("voices must be 1 to %d" % (FM_MAX_VOICES,))
        channel_count = int(channel_count)
        if channel_count not in (1, 2):
            raise ValueError("channel_count must be 1 or 2")
        sample_rate = int(sample_rate)
        if sample_rate < 1000:
            raise ValueError("sample_rate must be at least 1000")
        self.sample_rate = sample_rate
        self.bits_per_sample = 16
        self.channel_count = channel_count
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = FRAMES * 2 * channel_count
        self._deinited = False
        self._voices = voices
        self._state = _audiodsp.FMState(sample_rate=sample_rate,
                                        channel_count=channel_count, voices=voices)
        self._patch = Patch() if patch is None else patch
        self._check_patch(self._patch)
        self._bend = 0.0
        self._bend_range = 2
        self._mod_wheel = 0.0
        self._sustain = False

    @staticmethod
    def _check_patch(patch):
        if not isinstance(patch, Patch):
            raise TypeError("patch must be an audiovoices.Patch")

    @property
    def voices(self):
        """How many notes can sound at once."""
        return self._voices

    @property
    def active(self):
        """How many voices are sounding, releases included."""
        self._check()
        return self._state.active()

    @property
    def patch(self):
        """The `Patch` new notes play. Edits to it apply from the next note."""
        return self._patch

    @patch.setter
    def patch(self, value):
        self._check()
        self._check_patch(value)
        self._patch = value

    def press(self, note, velocity=100, /):
        """Start `note` (0 to 127) at `velocity` (0 to 127)."""
        self._check()
        note = int(note)
        velocity = int(velocity)
        if note < 0 or note > 127:
            raise ValueError("note must be 0 to 127")
        if velocity < 0 or velocity > 127:
            raise ValueError("velocity must be 0 to 127")
        self._state.press(bytes(self._patch._data), note, velocity)

    def release(self, note, /):
        """Release every voice holding `note`."""
        self._check()
        note = int(note)
        if note < 0 or note > 127:
            raise ValueError("note must be 0 to 127")
        self._state.release(note)

    def release_all(self):
        """Release every held note, as if every key came up."""
        self._check()
        self._state.release_all()

    @property
    def sustain(self):
        """The sustain pedal. Lifting it releases the notes it held."""
        return self._sustain

    @sustain.setter
    def sustain(self, value):
        self._check()
        self._sustain = bool(value)
        self._state.set_sustain(self._sustain)

    def _apply_bend(self):
        steps = int(self._bend * 8192)
        steps = -8192 if steps < -8192 else 8191 if steps > 8191 else steps
        self._state.set_bend((steps * self._bend_range * 1398101) >> 13)

    @property
    def pitch_bend(self):
        """-1.0 to 1.0, scaled by `bend_range`."""
        return self._bend

    @pitch_bend.setter
    def pitch_bend(self, value):
        self._check()
        value = float(value)
        self._bend = -1.0 if value < -1.0 else 1.0 if value > 1.0 else value
        self._apply_bend()

    @property
    def bend_range(self):
        """How many semitones a full `pitch_bend` moves, 0 to 24."""
        return self._bend_range

    @bend_range.setter
    def bend_range(self, value):
        self._check()
        value = int(value)
        if value < 0 or value > 24:
            raise ValueError("bend_range must be 0 to 24")
        self._bend_range = value
        self._apply_bend()

    @property
    def mod_wheel(self):
        """0.0 to 1.0. Adds LFO pitch and amplitude depth to the patch's."""
        return self._mod_wheel

    @mod_wheel.setter
    def mod_wheel(self, value):
        self._check()
        value = float(value)
        self._mod_wheel = 0.0 if value < 0.0 else 1.0 if value > 1.0 else value
        self._state.set_mod_wheel(int(self._mod_wheel * 127 + 0.5))

    def _release(self):
        self._state.reset()

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self._check()
        return GET_BUFFER_MORE_DATA, self._publish(self._state.render(FRAMES))


__all__ = (
    "Note",
    "Synthesizer",
    "Sampler",
    "SamplerVoice",
    "SampleBuffer",
    "LOOP_NONE",
    "LOOP_FOREVER",
    "LOOP_UNTIL_RELEASE",
    "Oscillator",
    "SAW",
    "PULSE",
    "TRIANGLE",
    "SINE",
    "Bank",
    "Operator",
    "Patch",
    "Synth",
)
