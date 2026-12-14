# Additions beyond CircuitPython

audiodsp has two kinds of modules. The CircuitPython-compatible core is held
to CircuitPython's own output; [the correctness standard](correctness-standard.md)
says how. The additions are audiodsp's, each there because CircuitPython has
nothing that does its job. [The modules](../reference/modules.md) lists every
one with what it does and where it's documented. This page says where they
came from and why they exist.

## Where they came from

`audiotone.Dynamics` and `audioutility.Splitter` come from the
[mpvst](https://github.com/PyDevices/mpvst) audio engine. The six-operator synth
in `audiovoices` is adapted from
[Music Synthesizer for Android](https://github.com/google/music-synthesizer-for-android)
under its Apache-2.0 licence. It plays the classic six-operator voice format.

The other DSP classes include a delay with a configurable feedback loop,
waveshaping from a supplied curve, a reverb whose network you choose, a bank
of resonators and a sample player. You can build them into CircuitPython 11
as user C modules. [Install](../get-started/install.md#circuitpython-11) has the
build instructions.

`audioanalysis.Meter` and `audioanalysis.Frontend` can read what a board plays
through an `audiopump.Tap` to measure spectrum levels or extract features for
a wake word model. `audiovorbis` plays Ogg Vorbis files. Use `audiopump.Ring`
to play audio you compute in Python, or `audiopump.DriftResampler` to play
audio produced on another device's clock. See
[the drift resampler](drift-resampler.md).

## Why `audioutility.Port` exists

Many effect classes rebuild part of their graph when a knob crosses a
threshold and hand out a new node afterwards. A consumer holding the old one
goes on playing the graph the class has finished with, or goes silent. A port
turns that into a re-point.

`play()` does the protocol lookup, the deinit check and the format match
first, on the calling thread where raising is free, then takes the pump lock
for three stores, so a pull in flight sees the whole old source or the whole
new one and nothing in between. It moves no bytes: it hands back its source's
own buffer. How to use it:
[Change what plays without a click](../guides/change-without-a-click.md#swap-one-part-of-the-graph-through-a-port).

The measurements behind each module (why `audiotone.Biquad` exists
beside `audiofilters.Filter`, what the dynamics options cost, why
`audiotone.Waveshaper` oversamples, the memory the reverb tank needs) are in
[the upstream record](https://github.com/PyDevices/audiodsp/blob/main/docs/dev/upstream-record.md).
