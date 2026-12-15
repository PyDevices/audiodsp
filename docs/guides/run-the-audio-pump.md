# Run the audio pump with audiodev

Use OmniPython’s `audiodev` to play a synthesizer, mixer or graph while
your program handles input or redraws the screen. Give the output your
sample with `play()` and call `service()` regularly from your loop.

## Play two notes on your computer

You need [audiodsp](../get-started/install.md) and
[OmniPython for the desktop](https://github.com/PyDevices/omnipython#readme).
This example plays middle C followed by the G above it. The synthesizer
and output both use 48 kHz stereo.

```python
import time
import synthio
from audiodev import AudioFormat, pump
from audiodev.auto import audio_out

synth = synthio.Synthesizer(sample_rate=48000, channel_count=2)
with audio_out(AudioFormat(48000, 2, 16)) as out:
    out.play(synth)
    for note in (60, 67):
        synth.press(note)
        for _ in range(100):
            out.service()
            time.sleep(0.005)
        synth.release(note)
    print(out.pumped)
    print(pump.health())
```

The `with` block closes the output for you. On a MicroPython board with
an audio output, import `audio_out` from `boarddev` and choose a format
your board supports. See [Portable audio](https://github.com/PyDevices/omnipython/blob/main/docs/guides/audio.md)
for board setup and how to attach the player to an app’s event loop.

## Check playback

`out.pumped` prints `True` when the pump is pulling your sample. On a
build without a pump, the player can pull samples on the interpreter
thread instead. A pump can also run on the calling thread. Check
`pump.threaded()` to see whether it has a thread of its own.

Keep calling `service()` in either case. It feeds queued
outputs, reads files and reports playback errors.

`audiodev.pump.health()` returns the shared pump’s counters, or `None`
if there is no pump. If `dropped` or `starved` increases, audio was lost.
If the pump refuses your sample or stops with a fault, `play()` or
`service()` raises `audiodev.AudioPumpError`. Read `out.pump_refused`
for the reason.

To switch sources during playback, see
[Change what plays without a click](change-without-a-click.md).
If you’re writing a driver or port, see the
[native `audiopump` reference](../reference/audiopump.md) and
[how the pump binds to a port](../how-it-works/pump-ports.md).

## Render on several threads

On CPython you can render independent graphs on
as many threads of your own as you like, as long as **no node is used from two
threads at once**. Give each thread its own synthesizer, effects
and mixer, and each renders exactly the bytes it would render alone, LFOs
included: synthio's block clock belongs to the render in progress on each
thread, not to the process.

On a free-threaded build (3.15t has wheels), the native extension declares
that it doesn't need the GIL, so those threads run in parallel and importing
audiodsp leaves the GIL off. Every call into a native node holds a lock on
that node, so reconfiguring a node while another thread renders it won't
crash the interpreter. What comes out of that is still undefined, though,
because it breaks the rule above.
[`tests/test_cpython_free_threading.py`](https://github.com/PyDevices/audiodsp/blob/main/tests/test_cpython_free_threading.py)
is the stress test that holds both, sixteen instruments on sixteen threads.
