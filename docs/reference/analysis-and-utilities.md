# Analysis and utilities

What the modules that measure audio or do arithmetic on it take and return.
The guides cover the two analysers: [Meter levels](../guides/meter-levels.md)
and [Speech features](../guides/speech-features.md).

## `audioanalysis`

Generated from [`audioanalysis.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audioanalysis/audioanalysis.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audioanalysis
```

## `audioutility`

On MicroPython builds with the corresponding drivers, use `I2SOut` or
`AudioOut` to change the playing sample with `retarget()` and read the pump's
status and underrun counters. Use `I2SIn` to select the microphone channel
with `take`. Each name is optional. Check for it with
`hasattr(audioutility, "I2SOut")` or the name you need. The standalone build
and the CPython wheel omit all three.

Generated from [`audioutility.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audioutility/audioutility.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audioutility
```
