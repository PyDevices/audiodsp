# Filters and effects

What the added filters and effects take and return. For a task-shaped
introduction to the biquad, see [Filter a sound](../guides/filter-a-sound.md).
The reasons these exist beside CircuitPython's own modules are in
[Additions beyond CircuitPython](../how-it-works/additions.md).

A level moved on a playing node walks to its new value in a straight line
over 20 ms instead of stepping, so turning it in one call doesn't click: the
`mix` of `Biquad`, `AllPass`, `Waveshaper`, `FeedbackDelay`, `audiospace.Tank`
and `audioutility.Multiply`, the Waveshaper's `post_gain` and the Dynamics node's
`makeup_db`. A node that
hasn't played yet, or has just been reset, takes its levels at once.
`audiospace.Flanger` takes the same arguments as `audiodelays.Flanger`.
Set `mix_ramp` to the number of frames a change of `mix` should take.
The default is 0, so a change takes effect on the next block.

## `audiotone`

What the two kinds of node take, side by side:

| | `Biquad` | `AllPass` |
|---|---|---|
| constructor | `mode`, `frequency`, `Q`, `gain_db`, `mix`, `sample_rate`, `channel_count` | `stages`, `frequency`, `feedback`, `mix`, `sample_rate`, `channel_count` |
| block inputs | `frequency`, `Q`, `gain_db`, `mix` | `frequency`, `feedback`, `mix` |
| fixed at construction | `sample_rate`, `channel_count` | those, plus `stages` (it sizes the state) |
| methods | `play`, `stop`, `clear` | `play`, `stop`, `clear` |
| read-only | `playing`, `coefficients` | `playing`, `stages`, `coefficient` |
| latency | 0 samples | 0 samples |

Generated from [`audiotone.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiotone/audiotone.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiotone
```

## `audiospace`

Generated from [`audiospace.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiospace/audiospace.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiospace
```

For stereo width, see [`audioutility.MidSide`](analysis-and-utilities.md#audioutility).

## `audiofilters`

Generated from [`audiofilters.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiofilters/audiofilters.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiofilters
```

## `audiodelays`

Generated from [`audiodelays.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiodelays/audiodelays.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiodelays
```

## `audiofreeverb`

Generated from [`audiofreeverb.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiofreeverb/audiofreeverb.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiofreeverb
```

## `audiospeed`

Generated from [`audiospeed.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiospeed/audiospeed.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiospeed
```
