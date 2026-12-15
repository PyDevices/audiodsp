# Sources and synthesis

What the added sound sources take and return. `audiovoices` also has a
[guide](../guides/play-recorded-notes.md), and `audiovorbis` has [its own page](vorbis.md); the reasons behind
each module are in [Additions beyond CircuitPython](../how-it-works/additions.md).

## `audiocore`

Generated from [`audiocore.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiocore/audiocore.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiocore
```

## `audiomp3`

Generated from [`audiomp3.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiomp3/audiomp3.pyi); the file reads on its own.
How fast it decodes on a small board: [MP3 decoding speed](../how-it-works/mp3-speed.md).

```{eval-rst}
.. automodule:: audiomp3
```

## `synthio`

Generated from [`synthio.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/synthio/synthio.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: synthio
```

## `audiovoices`

Use `audiovoices.Synthesizer` with `audiovoices.Note` for up to four
`synthio.Biquad` stages per note. The synthesizer also accepts
`synthio.Note` and MIDI note numbers. If you install separate native
`.mpy` files, include `synthio.mpy` and `audiocore.mpy` alongside
`audiovoices.mpy`.

Generated from [`audiovoices.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiovoices/audiovoices.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiovoices
```

## `audiograph`

Generated from [`audiograph.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiograph/audiograph.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiograph
```
