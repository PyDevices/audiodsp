# Meter levels


N log-spaced bands between two frequencies, plus peak and RMS, one byte each
in half-dB steps (0 is -100 dB or quieter, 200 a full-scale sine).

```python
meter = audioanalysis.Meter(32, low_hz=35, high_hz=20000)
meter.feed(pcm, 48000, 2)            # interleaved s16, from Python
seq, levels, peak, rms = meter.levels()
```

On a board it can listen without Python touching a sample.
`meter.attach(tap, 48000)` reads an `audiopump.Tap` in C each time you call
`levels()`, so any pump stream can be metered, whatever it came from: a file,
I2S, or a USB sound card playing through the pump. `seq` counts analyses, 60 a second of audio, so a
reader can tell fresh levels from a stopped stream.

`attach()` works on a desktop too, where the reading is a Python copy. A
desktop's pump renders ahead in bursts, so there the meter takes in only what
has played since the last `levels()`, and the bars keep moving between bursts.

Two FFTs, because one can't be both quick and sharp at the bottom of a log
scale: 1024 points for the bands above 400 Hz, and 512 points on a copy
low-passed and decimated by 16 for those below. A band's level is the
spectrum integrated over the band, so pink noise reads flat to within 3 dB
of the median band across 35 Hz to 20 kHz (the bound its test holds). The default floor is 35 Hz because below that
real music barely moves a bar. The window, the filter, the band edges and
the dB rounding avoid libm, so a desktop and a board read the same bytes for
the same samples; [`tests/parity/meter_probe.py`](../../tests/parity/meter_probe.py) checks that.

## On CircuitPython

CircuitPython has no pump: its outputs pull a sample themselves. There the
`audiopump.Tap` is a sample too. Play your source through it and play the tap,
and the meter reads it in C as it would the pump's:

```python
import audiobusio, audioanalysis, audiopump, board

tap = audiopump.Tap(channel_count=1)
tap.play(synth)
i2s = audiobusio.I2SOut(board.I2S_BCLK, board.I2S_WCLK, board.I2S_DOUT)
i2s.play(tap)
meter = audioanalysis.Meter(16)
meter.attach(tap, synth.sample_rate)
seq, levels, peak, rms = meter.levels()
```

The source has to be signed 16-bit with the tap's `channel_count`. The tap
hands its source's blocks on untouched, so it costs one copy a block, and
`tap.stop()` plays silence without stopping the output.
