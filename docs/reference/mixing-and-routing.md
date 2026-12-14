# Mixing and routing

What the modules that combine, split and steer streams take and return.
`audiomixer.Mixer` plays several sources at once; `audioutility` fans a stream
out, re-points a wire and scales stereo width. To change what plays without
rewiring, see
[Change what plays without a click](../guides/change-without-a-click.md#swap-one-part-of-the-graph-through-a-port).

## `audiomixer`

Generated from [`audiomixer.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiomixer/audiomixer.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiomixer
```

### Mixer voices

`Mixer.voice` returns these. The module has no public name for the type, so it is listed here under the private name the stub gives it.

```{eval-rst}
.. autoclass:: audiomixer._MixerVoice
```

See the [`audioutility` reference](analysis-and-utilities.md#audioutility) for routing and arithmetic.
