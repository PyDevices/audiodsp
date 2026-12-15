# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Generate audio from samples, oscillators, resonators and FM voices."""

from array import array
from types import TracebackType
import synthio
from typing import Protocol, Self, Sequence

__version__: str
"""The audiodsp package version."""
__revision__: str
"""The source revision used to build audiodsp."""


FRAMES: int
"""Frames in one block when ``buffer_size`` is not given: 256."""
MAX_FRAMES: int
"""The most frames in one block: 1024."""
SAMPLER_MAX_VOICES: int
"""The most voices a `Sampler` can have: 128."""
LOOP_NONE: int
"""A loop mode: play to the end of the buffer and stop. This is SoundFont's
``sampleModes`` value 0."""
LOOP_FOREVER: int
"""A loop mode: loop ``[loop_start, loop_end)`` until `SamplerVoice.release`
or `SamplerVoice.stop`. This is SoundFont's ``sampleModes`` value 1."""
LOOP_UNTIL_RELEASE: int
"""A loop mode: loop while the key is held, then play on past the loop to the
end of the buffer. This is SoundFont's ``sampleModes`` value 3."""

_ReadableBuffer = bytes | bytearray | memoryview | array[int]
_BlockInput = synthio.Math | synthio.LFO | float | None
_Filter = synthio.Biquad | tuple[synthio.Biquad, ...] | list[synthio.Biquad] | None
_LFOOrLFOSequence = synthio.LFO | Sequence[synthio.LFO]

class Note:
    """Play a waveform with an optional per-note filter cascade."""

    def __init__(
        self,
        frequency: float,
        *,
        panning: _BlockInput = 0,
        amplitude: _BlockInput = 1,
        bend: _BlockInput = 0,
        waveform: _ReadableBuffer | None = None,
        waveform_loop_start: _BlockInput = 0,
        waveform_loop_end: _BlockInput = ...,
        envelope: synthio.Envelope | None = None,
        filter: _Filter = None,
        ring_frequency: float = 0,
        ring_bend: float = 0,
        ring_waveform: _ReadableBuffer | None = None,
        ring_waveform_loop_start: _BlockInput = 0,
        ring_waveform_loop_end: _BlockInput = ...,
    ) -> None: ...
    frequency: float
    filter: _Filter
    """A single Biquad or up to four in series, with separate state per stage.

    Reading `filter` returns the object you assigned. If you edit a list,
    assign it again to apply the new stages. Changes to the Biquads themselves
    take effect as the note plays.
    """
    panning: _BlockInput
    amplitude: _BlockInput
    bend: _BlockInput
    waveform: _ReadableBuffer | None
    waveform_loop_start: _BlockInput
    waveform_loop_end: _BlockInput
    envelope: synthio.Envelope | None
    ring_frequency: float
    ring_bend: float
    ring_waveform: _ReadableBuffer | None
    ring_waveform_loop_start: _BlockInput
    ring_waveform_loop_end: _BlockInput

_NoteSequence = Sequence[int | Note | synthio.Note]
_NoteOrNoteSequence = int | Note | synthio.Note | _NoteSequence

class Synthesizer:
    """Play up to 64 notes, including ordinary `synthio.Note` objects."""

    def __init__(
        self,
        *,
        sample_rate: int = 11025,
        channel_count: int = 1,
        waveform: _ReadableBuffer | None = None,
        envelope: synthio.Envelope | None = None,
    ) -> None: ...
    sample_rate: int
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...
    envelope: synthio.Envelope | None
    @property
    def pressed(self) -> _NoteSequence: ...
    @property
    def blocks(self) -> list[_BlockInput]: ...
    @property
    def max_polyphony(self) -> int: ...
    @property
    def refused(self) -> int:
        """Count presses dropped while full, including those before release_all()."""
    def press(self, press: _NoteOrNoteSequence, /) -> None: ...
    def release(self, release: _NoteOrNoteSequence, /) -> None: ...
    def change(
        self,
        release: _NoteOrNoteSequence = (),
        press: _NoteOrNoteSequence = (),
        retrigger: _LFOOrLFOSequence = (),
    ) -> None: ...
    def release_then_press(
        self,
        release: _NoteOrNoteSequence = (),
        press: _NoteOrNoteSequence = (),
        retrigger: _LFOOrLFOSequence = (),
    ) -> None: ...
    def release_all_then_press(self, press: _NoteOrNoteSequence, /) -> None: ...
    def release_all(self) -> None: ...
    def note_info(self, note: Note | synthio.Note, /) -> tuple[synthio.EnvelopeState | None, float]: ...
    def deinit(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class SampleBuffer:
    """Zeroed memory for samples, outside the collected heap.

    Read audio into it, or copy it in, and play views of it with
    `SamplerVoice.play`. The memory comes from PSRAM on boards whose audio
    driver says where, and from the system allocator elsewhere.

    A `memoryview` of a buffer does not keep it alive. Hold the buffer itself
    for as long as a voice plays from it.

    Args:
        size: Bytes to allocate and zero.

    Raises:
        ValueError: ``size`` is negative.
        MemoryError: The bytes could not be allocated.
    """

    def __init__(self, size: int, /) -> None: ...
    def __len__(self) -> int:
        """The size in bytes, which is 0 after `deinit`."""
    def __buffer__(self, flags: int, /) -> memoryview: ...
    def deinit(self) -> None:
        """Free the bytes at once. The buffer then has a length of 0."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class SamplerVoice:
    """One voice of a `Sampler`.

    Get voices from `Sampler.voice`; they cannot be made on their own. A voice
    plays one note at a time. Starting a new note on a sounding voice fades the
    old one out over 5 ms.
    """

    level: float
    """The voice's level, where 1.0 is unity gain. It is limited to 0.0 to 1.0
    when applied, and reads back as you set it. A live setting: the change lands at the next block, as a ramp across it, so a
    fader move does not click."""
    pan: float
    """Position in the stereo field from -1.0 (left) to 1.0 (right), limited to
    that range when applied. A live setting, ramped like `level`."""
    pitch: float
    """Playback speed as a ratio, 1.0 for the recording's own pitch, from 1/64
    to 64 (clamped). A live setting, which is how a pitch bend is played."""
    cutoff: float | None
    """The low-pass filter's cutoff in Hz, or None for no filter. A live
    setting: a change lands within 32 frames, and a filter switched on starts
    from rest."""
    vibrato_depth: float
    """The vibrato LFO's depth in cents. A live setting, so a mod wheel is a
    series of writes here; each lands within 32 frames."""
    @property
    def playing(self) -> bool:
        """Whether the voice still sounds."""
    def play(
        self,
        buffer: bytes | bytearray | memoryview | SampleBuffer,
        *,
        rate: float | None = None,
        pitch: float | None = None,
        loop_start: int = 0,
        loop_end: int | None = None,
        loop_mode: int = 0,
        level: float | None = None,
        pan: float | None = None,
        delay: float | None = None,
        attack: float | None = None,
        hold: float | None = None,
        decay: float | None = None,
        sustain: float | None = None,
        release: float | None = None,
        cutoff: float | None = None,
        resonance: float | None = None,
        mod_delay: float | None = None,
        mod_attack: float | None = None,
        mod_hold: float | None = None,
        mod_decay: float | None = None,
        mod_sustain: float | None = None,
        mod_release: float | None = None,
        mod_to_pitch: float | None = None,
        mod_to_cutoff: float | None = None,
        vibrato_delay: float | None = None,
        vibrato_rate: float | None = None,
        vibrato_depth: float | None = None,
        lfo_delay: float | None = None,
        lfo_rate: float | None = None,
        lfo_to_pitch: float | None = None,
        lfo_to_cutoff: float | None = None,
        lfo_to_volume: float | None = None,
    ) -> None:
        """Start a note.

        The buffer is held for as long as the voice sounds and let go when it
        stops. The step per output frame is ``pitch * rate / sample_rate``,
        so a 44.1 kHz recording plays at the right speed through a 48 kHz
        output without being told anything else.

        Every option except ``buffer`` is a keyword, and None (the default)
        means the value given here.

        Args:
            buffer: The recording: mono signed 16-bit samples, in a buffer
                holding at least one whole sample.
            rate: The recording's own sample rate in Hz. The default is the
                sampler's.
            pitch: Playback speed as a ratio. The default is 1.0.
            loop_start: The first frame of the loop.
            loop_end: The frame after the last one of the loop. The default is
                the end of the buffer.
            loop_mode: `LOOP_NONE`, `LOOP_FOREVER` or `LOOP_UNTIL_RELEASE`.
            level: Level from 0.0 to 1.0, where 1.0 is unity gain. The default
                is 1.0.
            pan: Stereo position, -1.0 to 1.0. The default is 0.0.
            delay: Seconds before the sound starts, which is what a flam
                wants. The default is 0.0.
            attack: Amplitude envelope attack time in seconds. The default
                is 0.0.
            hold: Amplitude envelope hold time in seconds. The default is
                0.0.
            decay: Amplitude envelope decay time in seconds. The default is
                0.0.
            sustain: Amplitude envelope sustain level, linear. The default
                is 1.0.
            release: Amplitude envelope release time in seconds. The default
                is 0.0.
            cutoff: Low-pass cutoff in Hz. A cutoff of 19.9 kHz or more, with
                no resonance and nothing moving it, is no filter at all, and
                so is leaving it out.
            resonance: The filter's response at the cutoff above its response
                at DC, in dB, from 0 to 96. DC drops by half of it, as the
                SoundFont specification puts it. 0 is a Butterworth.
            mod_delay: The modulation envelope's delay in seconds. This
                envelope has the amplitude envelope's six stages and moves
                pitch and cutoff. The default is 0.0.
            mod_attack: Its attack time in seconds. The default is 0.0.
            mod_hold: Its hold time in seconds. The default is 0.0.
            mod_decay: Its decay time in seconds. The default is 0.0.
            mod_sustain: Its sustain level, linear. The default is 1.0.
            mod_release: Its release time in seconds. The default is 0.0.
            mod_to_pitch: How far the modulation envelope moves the pitch at
                full scale, in cents. The default is 0.0.
            mod_to_cutoff: How far it moves the cutoff at full scale, in
                cents. The default is 0.0.
            vibrato_delay: Seconds before the vibrato LFO starts. The default
                is 0.0.
            vibrato_rate: The vibrato LFO's rate in Hz. The default is 0.0.
            vibrato_depth: The vibrato LFO's depth in cents, moving the
                pitch. The default is 0.0.
            lfo_delay: Seconds before the modulation LFO starts. The default
                is 0.0.
            lfo_rate: The modulation LFO's rate in Hz. The default is 0.0.
            lfo_to_pitch: How far the modulation LFO moves the pitch at its
                peak, in cents. The default is 0.0.
            lfo_to_cutoff: How far it moves the cutoff at its peak, in cents.
                The default is 0.0.
            lfo_to_volume: How far it moves the level at its peak, in dB. The
                default is 0.0.

        Raises:
            ValueError: ``buffer`` holds less than one whole 16-bit sample,
                ``loop_start`` or ``loop_end`` is negative, ``loop_mode`` is
                not one of the three, the loop does not fit the buffer, or the
                sampler was deinitialised.
        """
    def release(self) -> None:
        """Let the key go: enter the release stage from wherever the envelope
        is. In `LOOP_UNTIL_RELEASE` the voice also stops looping and plays on
        to the end."""
    def stop(self) -> None:
        """Free the voice at once. The note fades out over 5 ms rather than
        being cut."""
    def deinit(self) -> None:
        """Stop the voice with no fade and let go of its buffer. The voice
        belongs to its sampler, which keeps working."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...

class Sampler:
    """A bank of sample-playing voices, played like any audio sample.

    The output is signed 16-bit. Notes start on `voice`.

    Args:
        voice_count: How many voices, 1 to `SAMPLER_MAX_VOICES`.
        buffer_size: Bytes in one block, a whole number of frames up to
            `MAX_FRAMES`. 0 means `FRAMES` frames.
        channel_count: 1 or 2.
        bits_per_sample: Only 16 is accepted. The argument exists so a sampler
            can stand where a mixer stood.
        samples_signed: Only True is accepted, for the same reason.
        sample_rate: Frames per second, 1 or more.

    Raises:
        ValueError: An argument is out of range, or ``bits_per_sample`` or
            ``samples_signed`` asks for anything but signed 16-bit.
    """

    def __init__(
        self,
        *,
        voice_count: int = 8,
        buffer_size: int = 0,
        channel_count: int = 2,
        bits_per_sample: int = 16,
        samples_signed: bool = True,
        sample_rate: int = 48000,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    @property
    def voice(self) -> tuple[SamplerVoice, ...]:
        """The voices, as a tuple of `voice_count` `SamplerVoice` objects."""
    @property
    def voice_count(self) -> int:
        """How many voices the sampler has."""
    @property
    def playing(self) -> bool:
        """Whether any voice sounds, a stopped note's fade included."""
    def stop(self) -> None:
        """Stop every voice, each with the 5 ms fade of `SamplerVoice.stop`."""
    def deinit(self) -> None:
        """Stop every voice and let go of every buffer. Every later use raises
        `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


SAW: int
"""A waveform: a rising sawtooth. Waveforms add: pass ``SAW + PULSE`` to mix
the two from the same phase."""
PULSE: int
"""A waveform: a pulse wave whose width is ``pulse_width``."""
TRIANGLE: int
"""A waveform: a triangle."""
SINE: int
"""A waveform: a sine."""

class _AudioSample(Protocol):
    @property
    def sample_rate(self) -> int: ...
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...

class Oscillator:
    """A band-limited oscillator, played like any audio sample.

    The output trails the phase by one sample, which lets a sync edge, which
    nothing can see coming, still correct the sample before it. The first
    block holds the waveform's value at phase zero.

    Every argument is a keyword. The inputs are audio samples, mono or
    stereo, read one frame per output frame; a stereo input is read from its
    first channel. An input that is left out or None does nothing.

    Args:
        sample_rate: Frames per second, 1 or more.
        channel_count: 1 or 2.
        buffer_size: Bytes in one block, a whole number of frames, from one
            frame to 256 frames. The default is 256 frames.
        frequency: The pitch in Hz before the ``pitch`` input moves it. The
            default is 440.0. The phase step is limited to between a tenth
            of a sample and just under half the rate.
        waveform: A sum of `SAW`, `PULSE`, `TRIANGLE` and `SINE`. The default
            is `SAW`.
        waveform_right: The right channel's waveform, from the same phase.
            The default is `SAW`. Used only when ``channel_count`` is 2.
        pulse_width: The pulse's width as a fraction of the cycle, 0.05 to
            0.95. The default is 0.5.
        level: The output for a waveform's full swing, where 1.0 is full
            scale. The default is 1.0.
        pitch_octaves: Octaves the ``pitch`` input moves the pitch for a
            full-scale signal. The default is 10.0.
        fm_depth: Hz the ``fm`` input moves the frequency for a full-scale
            signal, linearly. The default is 0.0.
        pwm_depth: Pulse width the ``pwm`` input adds for a full-scale
            signal. The default is 0.5.
        pitch: An audio sample that moves the pitch exponentially.
        fm: An audio sample that frequency-modulates the oscillator.
        pwm: An audio sample that modulates the pulse width.
        sync: An audio sample that resets the phase when it rises through
            zero.

    Raises:
        TypeError: An unknown keyword was given, or an input is not an audio
            sample.
        ValueError: ``sample_rate`` is below 1, ``channel_count`` is not 1 or
            2, ``buffer_size`` is not valid, or an input has more than two
            channels.
    """

    def __init__(
        self,
        *,
        sample_rate: int = 48000,
        channel_count: int = 1,
        buffer_size: int | None = None,
        frequency: float = ...,
        waveform: int = ...,
        waveform_right: int = ...,
        pulse_width: float = ...,
        level: float = ...,
        pitch_octaves: float = ...,
        fm_depth: float = ...,
        pwm_depth: float = ...,
        pitch: _AudioSample | None = None,
        fm: _AudioSample | None = None,
        pwm: _AudioSample | None = None,
        sync: _AudioSample | None = None,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    def set(
        self,
        *,
        frequency: float = ...,
        waveform: int = ...,
        waveform_right: int = ...,
        pulse_width: float = ...,
        level: float = ...,
        pitch_octaves: float = ...,
        fm_depth: float = ...,
        pwm_depth: float = ...,
    ) -> None:
        """Change options while the oscillator plays. The options are those
        of the constructor, and all of them change together or not at all.

        Raises:
            TypeError: An unknown option was given.
        """
    def modulate(
        self,
        *,
        pitch: _AudioSample | None = ...,
        fm: _AudioSample | None = ...,
        pwm: _AudioSample | None = ...,
        sync: _AudioSample | None = ...,
    ) -> None:
        """Connect or disconnect input streams while the oscillator plays.
        Inputs you do not name stay as they are; pass None to disconnect one.

        Raises:
            TypeError: An unknown input was named, or one is not an audio
                sample.
            ValueError: An input has more than two channels.
        """
    def clear(self) -> None:
        """Set the phase back to zero."""
    def deinit(self) -> None:
        """Release the oscillator and let go of its inputs. Every later use
        raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


MAX_MODES: int
"""The most modes a bank can have: 64."""
MIN_DECAY_MS: int
"""The shortest decay a mode takes, in milliseconds: 1."""
MAX_DECAY_MS: int
"""The longest decay a mode takes, in milliseconds: 30000."""


class Bank:
    """A bank of resonators, played like any audio sample.

    The bank is fed a stimulus with `play`, usually a short noise burst, and
    rings at the modes you set. The tail keeps ringing after the stimulus
    stops, because a drum whose decay ended the instant the stick left would
    be the one thing this node exists not to be.

    A new bank has no modes set, so with the default ``mix`` of 1.0 it is
    silent, not a passthrough. Use ``mix=0.0`` for the untouched signal.

    Every argument is a keyword. ``modes``, ``sample_rate`` and
    ``channel_count`` fix the allocation, so they can only be given here.

    Args:
        modes: How many resonators, 1 to `MAX_MODES`. The default is 8.
        sample_rate: Frames per second.
        channel_count: 1 or 2.
        mix: How much of the ringing replaces the dry signal, 0.0 to 1.0,
            clamped. The default is 1.0.
        gain: Output gain, 0.0 to 16.0, clamped. The default is 1.0.

    Raises:
        ValueError: ``modes`` is out of range or ``channel_count`` is not
            1 or 2.
        TypeError: An unknown keyword was given.
    """

    def __init__(
        self,
        *,
        modes: int = 8,
        sample_rate: int = 48000,
        channel_count: int = 2,
        mix: float = ...,
        gain: float = ...,
    ) -> None: ...
    sample_rate: int
    """Frames per second. Writable, to 1 or more."""
    @property
    def bits_per_sample(self) -> int:
        """Size of one sample in bits: always 16."""
    @property
    def channel_count(self) -> int:
        """Number of channels: 1 or 2."""
    @property
    def modes(self) -> int:
        """How many modes the bank holds."""
    @property
    def ringing(self) -> bool:
        """Whether any mode still holds energy. This is exact, not a
        threshold, so a voice allocator can ask whether a drum has stopped."""
    def stop(self) -> None:
        """Let go of the source. The node keeps handing out silence, and what
        it holds (a tail, a held level) carries on from there."""
    @property
    def playing(self) -> bool:
        """Whether a source is playing."""
    def play(self, source: _AudioSample, /) -> None:
        """Set the stream that excites the modes, replacing the last one."""
    def set_mode(self, index: int, frequency: float, decay: float, gain: float, /) -> None:
        """Place one mode.

        Args:
            index: The mode, 0 up to ``modes - 1``.
            frequency: The mode's frequency in Hz, clamped just below half
                the sample rate.
            decay: The time the mode takes to fall by 60 dB, in seconds, from
                0.001 to 30.0. This is not a Q.
            gain: The peak of the mode's impulse response, from -16.0 to 16.0.
                A modal table read out of a paper goes in as published.

        Raises:
            IndexError: ``index`` is out of range.
        """
    def set_modes(self, table: list[tuple[float, float, float]] | tuple[tuple[float, float, float], ...], /) -> None:
        """Place the whole list of modes in one call.

        Args:
            table: Rows of ``(frequency, decay, gain)``, as for `set_mode`,
                placed from mode 0. A table shorter than the bank silences
                the rest, so a shorter table is a smaller drum and not a
                chord of two.

        Raises:
            ValueError: The table has more rows than the bank has modes, or a
                row is not three values.
        """
    def set(self, *, mix: float = ..., gain: float = ...) -> None:
        """Change options while the bank plays, without stopping anything
        ringing. All of them change together or not at all.

        Args:
            mix: As for the constructor.
            gain: As for the constructor.

        Raises:
            TypeError: An unknown option was given.
        """
    def clear(self) -> None:
        """Stop everything ringing at once."""
    def deinit(self) -> None:
        """Release the bank and let go of its stimulus. Every later use
        raises `ValueError`."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...


FM_MAX_VOICES: int
"""The most voices a `Synth` can have: 64."""

class Operator:
    """One of a `Patch`'s six operators, read and written in place.

    Every value is the format's own whole number. Setting one outside its
    range raises `ValueError`.
    """

    @property
    def number(self) -> int:
        """Which operator this is, 1 to 6."""
    @property
    def enabled(self) -> bool:
        """False mutes the operator without changing its settings. Not part
        of the 155 bytes `Patch.pack` writes."""
    @enabled.setter
    def enabled(self, value: bool) -> None: ...
    rates: tuple[int, int, int, int]
    """The envelope's four rates, 0 to 99. Higher is faster."""
    levels: tuple[int, int, int, int]
    """The envelope's four levels, 0 to 99. The fourth is where a released
    note falls to."""
    breakpoint: int
    """The key keyboard level scaling turns on, 0 to 99. 39 is middle C."""
    left_depth: int
    """Level scaling below the breakpoint, 0 to 99."""
    right_depth: int
    """Level scaling above the breakpoint, 0 to 99."""
    left_curve: int
    """0 falls linearly, 1 falls exponentially, 2 rises exponentially, 3
    rises linearly."""
    right_curve: int
    """As `left_curve`, above the breakpoint."""
    rate_scaling: int
    """How much faster the envelope runs on higher keys, 0 to 7."""
    amp_mod: int
    """How far the LFO moves this operator's level, 0 to 3."""
    velocity: int
    """How much key velocity changes the level, 0 to 7."""
    level: int
    """Output level, 0 to 99."""
    fixed: bool
    """True plays a fixed frequency instead of a ratio of the key's."""
    coarse: int
    """The frequency ratio, 0 to 31, where 0 is one half; as a fixed
    frequency, 0 to 3 picks 1, 10, 100 or 1000 Hz."""
    fine: int
    """Adds 0 to 99 percent to the ratio, or moves a fixed frequency up to
    nearly ten times."""
    detune: int
    """0 to 14, where 7 is in tune."""

class Patch:
    """One voice: six operators, the algorithm that wires them, and the rest.

    A new patch is the initial voice: operator 1 alone, a sine at full level.
    """

    def __init__(self) -> None: ...
    @property
    def operators(self) -> tuple[Operator, Operator, Operator, Operator, Operator, Operator]:
        """The six operators. ``operators[0]`` is operator 1."""
    @property
    def algorithm(self) -> int:
        """How the six operators are wired, 1 to 32."""
    @algorithm.setter
    def algorithm(self, value: int) -> None: ...
    @property
    def name(self) -> str:
        """Up to ten ASCII characters."""
    @name.setter
    def name(self, value: str) -> None: ...
    pitch_rates: tuple[int, int, int, int]
    """The pitch envelope's four rates, 0 to 99."""
    pitch_levels: tuple[int, int, int, int]
    """The pitch envelope's four levels, 0 to 99. 50 is no change."""
    feedback: int
    """How much the feedback operator feeds itself, 0 to 7."""
    key_sync: bool
    """True restarts every operator's phase on each note."""
    lfo_speed: int
    """0 to 99."""
    lfo_delay: int
    """How long the LFO waits after a note before fading in, 0 to 99."""
    lfo_pitch_depth: int
    """Vibrato depth, 0 to 99."""
    lfo_amp_depth: int
    """Tremolo depth, 0 to 99."""
    lfo_key_sync: bool
    """True restarts the LFO on each note."""
    lfo_wave: int
    """0 triangle, 1 saw down, 2 saw up, 3 square, 4 sine, 5 sample and
    hold."""
    lfo_pitch_sens: int
    """How far `lfo_pitch_depth` moves the pitch, 0 to 7."""
    transpose: int
    """0 to 48 semitones, where 24 is no change."""

    def pack(self) -> bytes:
        """The voice as 155 bytes, in the single-voice parameter order."""
    @staticmethod
    def unpack(data: bytes, /) -> Patch:
        """A patch from 155 voice bytes, or from a 163-byte single-voice
        system exclusive message.

        Values past a parameter's range are clamped.

        Raises:
            ValueError: the length is neither, or a message's header or
                checksum is wrong.
        """
    @staticmethod
    def bank(data: bytes, /) -> list[Patch]:
        """The 32 voices of a bank.

        Args:
            data: The 4104-byte system exclusive message, checked against
                its checksum, or its 4096 data bytes alone.

        Raises:
            ValueError: the length is neither, or the header or checksum is
                wrong.
        """
    @staticmethod
    def pack_bank(patches: Sequence[Patch], /) -> bytes:
        """Up to 32 patches as a 4104-byte bank message. Missing slots get
        the initial voice."""

class Synth:
    """A polyphonic source that plays a `Patch`.

    Play it like any audio sample, or put it in a mixer. A new note takes a
    free voice, else the oldest released one, else the oldest held one.

    Args:
        voices: How many notes can sound at once, 1 to `FM_MAX_VOICES`.
        sample_rate: Frames per second, 1000 or more.
        channel_count: 1, or 2 for the same signal on both channels.
        patch: The `Patch` to play. A new initial voice if not given.

    Raises:
        ValueError: an argument is out of range.
        TypeError: ``patch`` is not a `Patch`.
    """

    def __init__(self, voices: int = 16, sample_rate: int = 48000,
                 channel_count: int = 1, patch: Patch | None = None) -> None: ...
    def deinit(self) -> None:
        """Silence every voice and release the synth."""
    def __enter__(self) -> Self: ...
    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /) -> None: ...
    @property
    def sample_rate(self) -> int: ...
    @property
    def bits_per_sample(self) -> int: ...
    @property
    def channel_count(self) -> int: ...
    def press(self, note: int, velocity: int = 100, /) -> None:
        """Start `note`, 0 to 127, at `velocity`, 0 to 127. The patch is read
        now, so edits to it reach the next note, never a sounding one."""
    def release(self, note: int, /) -> None:
        """Release every voice holding `note`."""
    def release_all(self) -> None:
        """Release every held note, as if every key came up."""
    @property
    def patch(self) -> Patch:
        """The patch new notes play."""
    @patch.setter
    def patch(self, value: Patch) -> None: ...
    @property
    def pitch_bend(self) -> float:
        """-1.0 to 1.0, clamped, scaled by `bend_range`."""
    @pitch_bend.setter
    def pitch_bend(self, value: float) -> None: ...
    @property
    def bend_range(self) -> int:
        """How many semitones a full `pitch_bend` moves, 0 to 24. The
        default is 2."""
    @bend_range.setter
    def bend_range(self, value: int) -> None: ...
    @property
    def mod_wheel(self) -> float:
        """0.0 to 1.0, clamped. Adds LFO pitch and amplitude depth on top of
        the patch's own, up to full depth."""
    @mod_wheel.setter
    def mod_wheel(self, value: float) -> None: ...
    @property
    def sustain(self) -> bool:
        """The sustain pedal. Lifting it releases the notes it held."""
    @sustain.setter
    def sustain(self, value: bool) -> None: ...
    @property
    def voices(self) -> int:
        """How many notes can sound at once."""
    @property
    def active(self) -> int:
        """How many voices are sounding, releases included."""
