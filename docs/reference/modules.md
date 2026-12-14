# The modules

audiodsp is CircuitPython's audio system for MicroPython and CPython:
`audiocore`, `audiomixer`, `synthio` (including `MidiTrack`), the effects
modules (`audiofilters`, `audiodelays`, `audiofreeverb`, `audiospeed`),
`audiomp3`, and CircuitPython's `play()`, `stop()`, `pause()` and `resume()`
output semantics. Import names stay `audiocore`, `synthio` and the rest,
matching CircuitPython, so source runs unchanged; the few behaviours that
differ are in
[Where audiodsp differs from CircuitPython](../how-it-works/upstream-diff.md).

You can import the five grouped modules alongside the standalone modules below.
[Additions beyond CircuitPython](../how-it-works/additions.md) explains where the
classes came from.

| Module | What it does | Where |
|---|---|---|
| `audioutility` | Route, combine and convert streams with `Port`, `Splitter`, `MidSide`, `Multiply`, `SubOctave` and buffer functions | [reference](analysis-and-utilities.md#audioutility) |
| `audiotone` | Biquad, all-pass and ladder filters, waveshaping, sample-and-hold and dynamics | [reference](filters-and-effects.md#audiotone) |
| `audiospace` | Feedback delay, a configurable reverb tank and impulse-response convolution | [reference](filters-and-effects.md#audiospace) |
| `audiovoices` | Samples, a band-limited oscillator, resonator banks and six-operator FM | [reference](sources-and-synthesis.md#audiovoices) |
| `audioanalysis` | Spectrum levels, speech features and voice activity | [reference](analysis-and-utilities.md#audioanalysis) |
| `audiograph` | A whole patch rendered by one C call per block | [reference](sources-and-synthesis.md#audiograph), [how it works](../how-it-works/audiograph.md) |
| `picotts` | Text to speech with the SVOX Pico engine and its en-US voice, on CPython | [guide](../guides/speak-text.md) |
| `audiovorbis` | Ogg Vorbis files | [guide](../guides/decode-vorbis.md), [C interface](vorbis.md) |
| `audiopump` | The audio pull, off the interpreter thread | [guide](../guides/run-the-audio-pump.md), [reference](audiopump.md) |

## Update imports from earlier releases

Use the new name in your imports and in `AUDIODSP_MODULES`. The old imports
raise `ImportError`.

| Old import | New import |
|---|---|
| `audioroute` | `audioutility` |
| `audiomath` | `audioutility` |
| `audiobiquad` | `audiotone` |
| `audioshaper` | `audiotone` |
| `audioladder` | `audiotone` |
| `audiodynamics` | `audiotone` |
| `audioecho` | `audiospace` |
| `audioverb` | `audiospace` |
| `audioconvolve` | `audiospace` |
| `audiosampler` | `audiovoices` |
| `audiooscillator` | `audiovoices` |
| `audiomodal` | `audiovoices` |
| `audiofm` | `audiovoices` |
| `audiofeatures` | `audioanalysis` |
| `audiometer` | `audioanalysis` |

In `audiovoices`, the FM synth's former `MAX_VOICES` is `FM_MAX_VOICES` (64).
The sampler's former `MAX_VOICES` is `SAMPLER_MAX_VOICES` (128). The shared
`FRAMES` constant is still 256.

## Beside the core

Two pure-Python modules sit beside the CircuitPython-compatible core:

- **[`lib/audiodsp_util/`](https://github.com/PyDevices/audiodsp/tree/main/lib/audiodsp_util)** — `float32(value)` and `float32_bits(value)`,
  `struct` and nothing else. A Python float is the interpreter's own width:
  a double here, a **single** on every board. So a setting written in Python
  — `node.mix = 0.35` — is two different numbers, and the node renders
  different bytes on a board than on a desktop before its kernel is reached.
  Put a derived setting through `float32` and both targets hold the number
  the board would have held. See
  [docs/correctness-standard.md](../how-it-works/correctness-standard.md).
- **[`lib/audiorender/`](https://github.com/PyDevices/audiodsp/tree/main/lib/audiorender)** — renders a whole composition offline: tracks,
  tempo map, notes and automation in, a mixed stereo master and a level
  report out. This is the one part of the repository written for a desktop
  rather than a board — numpy throughout, a whole song in memory — so it
  ships in the wheel and is never frozen into firmware. It has its own
  README.

Instruments and effects built on these modules are in their own libraries,
[audioinstruments](https://github.com/PyDevices/audioinstruments) and
[audioeffects](https://github.com/PyDevices/audioeffects), which also define
the component contract they share. `audiorender` drives any component that
speaks that contract and doesn't need either library installed. What stays the
same across releases, for audiodsp and for them, is in
[Sound stability](../how-it-works/sound-stability.md).
