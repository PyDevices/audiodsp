# audiopump

Most programs use [`audiodev` for playback](../guides/run-the-audio-pump.md).
This page describes the native layer it drives.

## `retarget` and `loop=`

`retarget`'s `loop=` travels **with** the swap rather than being stored when
you call it: the old tail is pulled until the next block boundary, so setting
the flag early ends the pump one block before the new tail ever runs. Leave it
out and the flag stays as `spawn()` set it, which is what every caller before
the argument existed wanted. Get it wrong the other way and a looping client
left alone on a live pump stops at the end of its lap.

## `backpressure()`

```python
>>> audiopump.backpressure()
True
```

True where a full output ring makes the pump **wait** for room instead of
dropping the block; False where a free-running pump would lose audio. It is
the question a driver asks before it decides whether to park the pump between
ticks, and it is True in two different ways: on a threaded port whose driver
fills in `park_spin`, where a wake ends the wait, and in service mode, where
the loop hands the thread back on a full ring and the caller's next
`service()` is the wake. It is False only on a threaded build with no
`park_spin` — a driver that is not finished, which now says so rather than
quietly losing blocks.

In service mode, give the output ring room for at least one full block
from the tail. `spawn()` and `retarget()` raise `ValueError` if a block
is larger than the entire ring.

The block limit caps pulls from the graph. If the sink takes only part of
the last block, keep calling `service()` until it returns `SERVICE_DONE`.
A `retarget()` after the final pull raises `RuntimeError`, even while
the sink still has bytes to accept. A fading retarget queued before that
pull can fade out the last block, and the pump releases the unused
replacement when it ends.

## `DriftResampler`

```python
drift = audiopump.DriftResampler(ring, *, sample_rate=None, target=None,
                                 max_ppm=1000, bandwidth=0.01)
```

Plays `ring`, which something else fills on its own clock, and steers its
ratio so the Ring holds `target` frames. Play the DriftResampler, not the
Ring: it is the Ring's only reader. On every runtime, CircuitPython included.

| Argument | Meaning |
| --- | --- |
| `sample_rate` | The output rate, from half the Ring's rate to twice it. Defaults to the Ring's rate. |
| `target` | The fill to hold, in frames. Half the Ring by default; at least a block, and at most the Ring less 16 frames, the filter's look-ahead. Settable while playing; the fill moves there at the loop's pace. |
| `max_ppm` | How far the ratio may move from nominal, 0 to 10000. |
| `bandwidth` | How fast the loop follows the clocks once locked, 0.001 to 0.1 Hz. It starts eight times faster and narrows over about a minute. |

Downsampling reduces treble to prevent aliasing. It can attenuate frequencies
below the output's Nyquist limit. See [the downsampling response](../how-it-works/drift-resampler.md).

The Ring's block must be 16 to 1024 frames. `ppm` (the ratio's offset from
nominal), `fill` (the smoothed fill it is holding) and `rate` (Ring frames per
output frame) say what the loop is doing; `underruns` counts blocks of
silence played because the Ring ran dry, after which it waits for `target`
again. `reset()` starts over and forgets the rate. Why it is built this way,
and what it measured: [the drift resampler](../how-it-works/drift-resampler.md).

## `Decode`

An Ogg Vorbis file decoded on a second thread, as an audio sample. Decoding is
the slow part of playing a compressed file, and doing it where your program
runs takes milliseconds from it at a time. `Decode` gives that work to a worker
thread beside the pump. Your thread reads compressed bytes from the file into
the worker's input with `feed()`, a few times a second, and the graph reads the
PCM the worker leaves in a ring. Open your board's I2S output before running
this example. `sink=True` sends the mix to that output.

```python
import time

import audiomixer
import audiopump

if hasattr(audiopump, "Decode"):
    with open("music.ogg", "rb") as f:
        music = audiopump.Decode(f, loop=True)
        mixer = audiomixer.Mixer(voice_count=1, sample_rate=music.sample_rate,
                                 channel_count=music.channel_count)
        mixer.play(music)
        audiopump.spawn(mixer, 0x7FFFFFFF, bytearray(audiopump.STATUS_BYTES),
                        sink=True)
        for _ in range(100):  # five seconds
            music.feed()
            if not audiopump.threaded():
                audiopump.service(8)
            time.sleep_ms(50)
        audiopump.shutdown()
        music.deinit()
```

It is there only on a build with `audiovorbis` whose driver defines
`AUDIOPUMP_DECODE_WORKER`, which a driver does when it has a worker thread on a
second core ([the pump-port guide](../how-it-works/pump-ports.md)). Elsewhere
`hasattr(audiopump, "Decode")` is False and `VorbisDecoder` is the way to play
a file. `Decode` is MicroPython-only for now: CircuitPython has no `Decode`.

A `Decode` of a file that does not loop ends with it: once the last block has played, it reports that it is done, so a mixer voice stops instead of playing silence. A file the decoder gives up on ends the same way, with the error in `stats()`.

The ring holds about 370 ms of CD-quality stereo, so a looping `Decode` joins
its end to its start with no gap as long as `feed()` runs more often than that
and keeps enough input queued. An ordinary `feed()` makes at most eight file
reads. At a loop boundary, one call seeks back and refills the input ring so
the decoder can reopen with the complete headers. With a 1 MiB ring and
64-byte reads, this can take 16,384 reads if the file fills the ring.
Reopening needs about 6 KiB of stack, like the constructor: called from too
deep, `feed()` raises `RuntimeError` before it changes anything, and a later
call can retry. The file's `readinto()` must not return None while it gives the
headers, after that seek as in the constructor, or the reopen fails.

After `audiopump.shutdown()`, a `Decode` reports that playback is done and
`feed()` and `stats()` raise `RuntimeError`. Call `deinit()` to release it and
create a new `Decode` to play again. If the file calls `audiopump.shutdown()`
while the constructor reads it, the constructor raises `RuntimeError`.

`stats()` says how it is going: `input_starved` counts the times the worker had
fewer bytes than a packet and `pcm_full_waits` the times it had to wait for the
graph, and `max_decode_us` is the slowest packet. The first packet is decoded in
the constructor, on your thread, and a long file can ask the allocator for a
small pool refill on the worker now and then, so a driver's memory hooks have
to be callable from its worker.

Call `feed()` often enough to keep audio flowing. If the compressed input
runs dry, even partway through an Ogg page, the worker counts the shortage
in `input_starved` and resumes when more bytes arrive.

The constructor also reads the file's headers from the first `ahead` bytes. A
file whose headers are bigger than that, with a large comment block or cover
art, is refused as not an Ogg Vorbis file: the message says to raise `ahead`.

## What feeds the pump

Three kinds of source feed it and they are all the same kind of thing to it:
a graph; `audiopump.Ring`, an audiosample node Python writes PCM into, so a
pushed stream can sit behind a Mixer with effects on it like anything else;
and `audiopump.Events`, a queue of frame-stamped presses, plays and levels
the pump applies at block boundaries, which is what puts a sequenced bar on
the audio's clock instead of the interpreter's. `audiopump.Tap` reads what is
going out, for a meter or a scope, without being in the path.

**Which builds carry it.** Every MicroPython port: unix, Windows,
WebAssembly and esp32. **The CPython wheel does too**, in the shape a port
with no thread has: `driver()` is `'none'`, `threaded()` is False, `spawn()`
returns −2 and adopts the graph, and nothing is pulled until you call
`service()`, which fills the ring you passed to `spawn()` and returns when it
is full. The names, the status block, `Ring`, `Events` and `Tap` are the same,
and so are the bytes: drained from the ring, a graph is byte-identical to the
same graph on the MicroPython unix build.

```python
status = bytearray(audiopump.STATUS_BYTES)
ring = bytearray(16384)
audiopump.spawn(mixer, 0x7FFFFFFF, status, ring=ring)
buf = bytearray(4096)
while playing:                 # from your app's timer, say every 20 ms
    audiopump.service()
    n = audiopump.drain(buf)
    sink.write(memoryview(buf)[:n])
```

`audiodev` does this for you: on CPython its players drive the pump from
their own tick. What CPython does not have is `pull()` under a heap lock,
because it has no heap lock, and audiocore's pull-depth cap: a graph that
leads back into itself is caught at Python's recursion limit instead, and
reported as the same fault. **CircuitPython carries only `Ring`,
`DriftResampler` and `Tap`**: its playback layer already pulls natively from
its own audio thread, and a second pull loop would be a second owner of the
same graph, so there a board's audio output pulls the `Ring` itself. Its
private `_OfflineRenderer` is what CircuitPython's
`audiodev.pump.OfflineRenderer` uses to pull a block into your buffer without
allocating. A `Tap`
there is a sample as well: `tap.play(source)`, then play the tap, and it
copies each block it passes on (`stop()` plays silence, `playing` says which). It still takes the lock and the
hook table, on default hooks, which cost a load and a branch.

The hardware — the channel a board writes into, and a live microphone as a
source — is not here. It arrives as a separate module, `_audioif`, from a
platform driver, and `audiopump.driver()` tells you which one bound:

```python
>>> audiopump.driver()
'esp32'          # or 'pthread', 'win32', 'none'
```

`'none'` is a real answer rather than a failure: the default hook table is
all NULLs, which means one thread and no hardware, and that is exactly how
the WebAssembly build runs. Writing a driver for a platform that has none yet
is [the pump-port guide](../how-it-works/pump-ports.md).

## Joining from a C driver

These functions are declared in
[`audiopump/audiopump.h`](https://github.com/PyDevices/audiodsp/blob/main/src/audiopump/audiopump.h)
and run on the MicroPython interpreter thread.

- `uint32_t audiopump_c_generation(void)` returns the generation of the most
  recent successful spawn, including in service mode. Save it after
  spawning. Joining or shutting down leaves the generation as it was.
- `bool audiopump_c_spawned(void)` reports whether the global slot is occupied.
  A finished pump occupies it until joined or shut down.
- `bool audiopump_c_join_generation(uint32_t generation, uint32_t timeout_ms)`
  joins the specified spawn. It returns true if that spawn was joined, was
  already released or was replaced. It returns false if the same spawn still
  needs a join when the wait expires. Zero polls without waiting. In service
  mode, advance the pump with `audiopump_c_service()` before polling it again.
  A threaded wait can run pending callbacks, allow other interpreter threads
  to run and propagate a pending exception. The generation check leaves a
  replacement spawned by a pending callback for its caller to join. It also
  protects calls across interpreter threads when the build has a GIL.
  Without a GIL, interpreter threads can race between the generation check
  and cleanup. Serialize pump lifecycle calls across those threads.
  Use `audiopump_c_spawned()` to check whether another spawn can start.

Drivers with a blocking sink may provide
[`thread_unblock_sink`](../how-it-works/pump-ports.md#interrupting-a-sink-write)
to let the pump exit during teardown.

## Names and signatures

Generated from [`audiopump.pyi`](https://github.com/PyDevices/audiodsp/blob/main/src/audiopump/audiopump.pyi); the file reads on its own.

```{eval-rst}
.. automodule:: audiopump
```
