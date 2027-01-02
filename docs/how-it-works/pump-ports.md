# Porting the audio pump to a new platform

The loop that pulls an effect graph block by block is portable C and it is
already in your build. What it cannot know is what a thread is on your
platform, what a mutex is, where the clock comes from and where the audio
goes. You supply those four, and nothing else.

Write one C file. Define `audiodsp_port_driver()` from
[`../../src/shared/audiodsp_port.h`](../../src/shared/audiodsp_port.h), return an
`audiodsp_port_ops_t` filled in with whatever your platform has, and put the
table in the **same translation unit** as your MicroPython module
registration — that last part is not style, and [How it binds](#how-it-binds-and-the-trap-it-dodges)
says why. Then ask the firmware you built what it got:

```python
>>> import audiopump
>>> audiopump.driver()
'rp2'
```

A driver that did not bind says `'none'` instead of quietly pumping nothing,
so that one line is the whole acceptance test for the wiring.

## The smallest port is no port at all

**Every hook may be NULL, and a table of nothing but NULLs is a complete and
correct port.** One thread, no hardware, and the lock compiles down to a load
and a branch. `spawn()` then adopts the graph, returns `-2` and sets service
mode; `audiopump.service()` advances the loop on the calling thread. That is
how the WebAssembly build has always run, and it is what the CPython wheel
gets.

So start with nothing filled in. Confirm the graph plays through `service()`
and the bytes are what the same graph produces anywhere else, then add hooks
until it plays by itself.

## The hooks

Sixteen function pointers and a name. The name is the only field that may not
be NULL.

### The mutex — `lock_take`, `lock_give`

Recursive, and priority-inheriting where the OS has it. The pump runs above
the interpreter on a board, so an interpreter holding a swap has to be lifted
to finish it.

The contract these two serve is in
[`../../src/shared/audiodsp_pump_lock.h`](../../src/shared/audiodsp_pump_lock.h) and it
is small: the pump holds the lock for one block pull, the control path holds
it around its final swap only, and nothing is ever held across an allocation
or across anything that can raise. Recursive because a node's pull
legitimately re-enters helpers that lock, and neither side should have to know
about the other.

NULL gives you no exclusion at all, which is the right answer when nothing
else runs.

### The clock — `now_us`

Monotonic microseconds. NULL means no clock: every duration the engine
publishes reads zero, which is honest on a port that cannot time itself.

### The thread — `thread_start`, `thread_wake`, `thread_release`, `self_id`, `status_tid`, `stack_free`

`thread_start` is the one hook whose absence changes the *shape* of the
engine. With it, `spawn()` returns a thread identifier and the loop runs by
itself; without it, `spawn()` returns `-2` and the loop is service-mode only.

| hook | what it must guarantee |
|---|---|
| `thread_start` | Calls `entry` once, on the new thread; `entry` returns when the loop is done. Writes `*where` — the core it pinned to, or `-1` for "a thread, no affinity" — which is what `spawn()` hands back to Python. |
| `thread_wake` | Wakes a pump that is parked or waiting to notice `stop`. |
| `thread_release` | Joins or deletes the thread and frees what it held. Called only after the engine has seen the loop finish, or has given up waiting, and must be safe when no thread was ever started. |
| `self_id` | Any value that is stable per thread and different between the two threads that matter; `0` means "nobody". It only ever answers *am I on the pump thread*. |
| `status_tid` | What the status block's thread word reports. A different question from `self_id`: on esp32 the useful answer is which core the pump landed on, not the task handle. |
| `stack_free` | Stack the pump thread never used, in whatever unit the port counts. |

### Waiting — `park_spin`, `sleep_us`

`park_spin` is the pump's own wait while parked. It must return when
`thread_wake()` is called, and it may return early — a spin is a legal
implementation, a sleep that misses a wake is not.

**Fill it in even if your port never parks.** It is also the wait the loop
takes when the output ring is full, so it is what makes `backpressure()` True
— and a driver that starts a thread and leaves `park_spin` NULL gets a
free-running pump that drops blocks instead of waiting for room. That is the
one hook whose absence is reported to Python: `audiopump.backpressure()` is
True on a threaded port that has it and True in service mode, where the loop
hands the thread back on a full ring and the caller's next `service()` is the
wake, and False only in that unfinished case.

`sleep_us` is the control side's wait: pacing, and the bounded waits in
teardown. It **must not raise**, because one of its callers is a finaliser.

### Behind for too long — `cede`

A pump that keeps up waits on its sink every block. One that can't keep up
never waits, and if your thread runs above other work on its core, that work
stops. On an ESP32 the pump runs above the Bluetooth host and the IPC task, so
`bluetooth.BLE().active(True)` would never return. After 25 ms of rendering
without a wait, the loop calls `cede()`: give the core away for a moment (the
esp32 driver sleeps one FreeRTOS tick) and return. Each one is counted in the
status block's word 34. Leave it NULL where the scheduler shares the CPU
anyway, as a desktop's does.

### A second thread for decoding — `worker_start`, `worker_wake`, `worker_release`

Optional, and all three or none. They start one more thread, beside the pump's, that decodes compressed audio into a ring so the interpreter thread only moves compressed bytes. `worker_start(entry, arg, cfg, &where)` runs `entry(arg)` on a task of its own, a negative `core` or `prio` in `cfg` meaning the driver's pick, and stores where it ran in `where`. `worker_wake()` cuts the worker's idle wait short; the worker also wakes on its own through `sleep_us`, so a driver that can do no better may leave it empty. `worker_release()` joins or deletes the thread once `entry` has returned.

A native module built earlier reads `audiodsp_port_ops_t` by member offsets. New hooks go at the end of the table, after the existing members.

The worker's words each have one writer, so none is ever compare-and-swapped, and a driver's atomics need not work on external RAM, where a stream can live. Keep it that way in a driver: no compare-and-swap on a word that another thread writes with a plain store, and none on external RAM, where the instruction is missing on some chips and a lock-based swap beside a lockless store loses the store.

`audiopump.Decode` is in the module only when the driver also defines `AUDIOPUMP_DECODE_WORKER` in its build (a `-D` in the driver's `CFLAGS_USERMOD`, or its CMake equivalent), and `audiovorbis` is built in. Define it only if the three hooks are filled in and the worker runs on a second core, so `hasattr(audiopump, "Decode")` says whether decoding off the interpreter's thread helps. A driver for a chip built single-core (`CONFIG_FREERTOS_UNICORE` on ESP32) leaves it undefined, as do the desktop and WebAssembly drivers. A driver that defines it also needs memory hooks (`mem_alloc`, `mem_realloc`, `mem_free`) that are safe to call from its worker. Without them the decoder's framing-pool refills fall back to `malloc`, and on a port where that is the interpreter's tracked heap, as on rp2 (`shared/audiodsp_c_heap.h`), it is not safe from a raw second-core task. If the flag is set and a hook is empty at run time, constructing a `Decode` raises `OSError`. `Decode` is MicroPython-only for now: CircuitPython's `audiopump` has no `Decode`, and the CircuitPython build does not compile it.

Leave all three NULL on a chip with one core, or where a second thread would only take time from the pump. Nothing decodes in a worker then, and the code that asks for one finds it unavailable.

### The sink — `sink_open`, `sink_close`, `sink_ready`, `sink_write`, `sink_dma_bytes`, `sink_rx_bytes`

One write, whatever it is written to. On a desktop that is the file
`sink_open()` opened; on a board it is a peripheral your own Python surface
opened, and `sink_open` is NULL there. `sink_ready` is true when a hardware
sink is open and a block may be written to it.

`sink_dma_bytes` and `sink_rx_bytes` are what the hardware actually clocked
out and in. They are the only way an underrun gets measured at all — bytes the
DMA sent that the pump never wrote *are* the silence a listener heard — and
they read zero on a port with no DMA to ask.

### Interrupting a sink write

`void (*thread_unblock_sink)(void)` is the optional last member of
`audiodsp_port_ops_t`. During teardown of a spawned threaded pump, the
engine requests stop, wakes the thread and calls the hook before waiting
for thread exit. The hook must unblock an in-flight write. A write that
starts after the hook returns must finish within its sink timeout. A pump
can pass its stop check before the hook runs and reach the sink afterward.
Keep the interruption in effect until `sink_close` or `teardown` releases the sink,
and keep any resources the pump still uses alive until the thread is
released. The hook can run during a garbage collection finaliser and must
return normally. Leave it NULL if the sink can return without a driver
wake-up.

### Letting go — `teardown`

Called from the engine's teardown, which a soft reset reaches through a
finaliser. Drop whatever the VM cannot: a channel, a timer, a handle. It must
not raise and it must be safe to call twice.

### What the five shipped ports fill in

| hook | esp32 | win32 | pthread | stm32 | none |
|---|---|---|---|---|---|
| `lock_take`/`lock_give` | `xSemaphoreTakeRecursive` on a static priority-inheriting mutex | `CRITICAL_SECTION` | recursive `pthread_mutex` | — | — |
| `now_us` | `esp_timer_get_time` | `QueryPerformanceCounter` | `clock_gettime` | `mp_hal_ticks_us`, widened | — |
| `thread_start` | `xTaskCreatePinnedToCore[WithCaps]` | `_beginthreadex` | `pthread_create` | — (service mode) | — |
| `thread_wake` | `xTaskNotifyGive` | — | — | — | — |
| `thread_release` | `vTaskDelete[WithCaps]` | `WaitForSingleObject` + `CloseHandle` | `pthread_join` | — | — |
| `self_id` / `status_tid` | task handle / **core** | thread id | `pthread_self` | — | — |
| `stack_free` | `uxTaskGetStackHighWaterMark` | — | — | — | — |
| `park_spin` | `ulTaskNotifyTake` | `SwitchToThread` | `sched_yield` | — | — |
| `sleep_us` | `vTaskDelay` / `esp_rom_delay_us` | waitable timer | `nanosleep` | `mp_hal_delay_us` | — |
| `cede` | `vTaskDelay(1)` | — | — | — | — |
| `sink_open`/`close` | — (the channel is its own surface) | `_open` + `_O_BINARY` | `open` | — (`audioio.AudioOut` is the surface) | — |
| `sink_ready`/`sink_write` | `i2s_channel_write` | `_write` | `write` | the DAC's DMA ring | — |
| `sink_dma_bytes`/`rx_bytes` | the ISR counters | — | — | the DMA's position / — | — |
| `teardown` | close the channel | close the pace timer | — | stop the DAC, DMA and timer | — |

All five are in audioif, four of them in `_audioif.c` and the stm32 one in
`audioif_stm32.c`. Reading them beside this page is the fastest way in.

A port with no threads can still play by itself. The stm32 driver leaves
`thread_start` empty, so the engine is in service mode, and calls
`audiopump_c_service()` itself: a soft timer checks the DAC's DMA every few
milliseconds and schedules a callback on the interpreter whenever a block's
worth of its ring has played. The graph is pulled between bytecodes, never in
an interrupt, because a graph may allocate and may raise.

## How it binds, and the trap it dodges

Weak symbols. The engine defines `audiodsp_port_driver()` weakly and your
driver defines it strongly, so the linker keeps yours.

The trap is real and it is why the rule about the translation unit exists: in
a **static archive** the weak default can satisfy the reference first, your
object is never pulled into the link at all, and the default wins *silently* —
a firmware that compiles, links and plays nothing, with nothing in the build
log to read. Putting the hook table beside `MP_REGISTER_MODULE` dodges it,
because the firmware's module table holds an undefined reference to your
module object, so your object is always pulled in, archive or not.

That is an argument rather than a proof, so it is checked at run time on every
build. Five of the seven are proven by running them:

| build | `audiopump.driver()` | `threaded()` | `spawn()` returns | proof |
|---|---|---|---|---|
| unix | `pthread` | True | −1, a real thread id | run |
| unix, driver not linked | `none` | False | −2, `service()` drives | run |
| windows | `win32` | True | −1 | run |
| webassembly | `none` | False | −2 | run |
| CPython wheel | `none` | False | −2 | run |
| ESP32-P4 | `esp32` | — | — | run, at an earlier commit |
| ESP32-S3 | — | — | — | link map |

On the **Waveshare ESP32-P4 panel**, an earlier commit of this engine did bind
on silicon: `audiopump.driver()` said `esp32`, the five storm digests came
back as that board's published values to the byte, and the mutex was real — a
control call waited 2171 µs with the pump running and 0 µs without.

**No image of the current line has been flashed, on either chip.** Both
compile and link, and there the check is the link map: the weak
`.text.audiodsp_port_driver` from `audiodsp_port.c.obj` is in the **discarded**
sections and the symbol resolves to the driver's object on both.

One more thing worth knowing before you key your driver off a macro. A user C
module is compiled without `ESP_PLATFORM`, and a POSIX branch *links* on
esp32 because the IDF's newlib has `pthread.h` — so the wrong macro gets you
an unpinned pump on a default stack with no sink and nothing saying so. That
cost this spike a whole firmware once, and it is most of the reason
`audiopump.driver()` exists at all. Define your own macro from your build
glue.

## The portability gate

Nothing in this repository's C may include a platform header, and that is
enforced rather than promised:

```sh
python3 tools/check_portable.py
```

[`../../tools/check_portable.py`](../../tools/check_portable.py) fails on
`freertos/`, `esp_*`, `driver/`, `sdkconfig`, `pthread.h`, `windows.h`,
`unistd.h`, `sys/time.h`, and on the two dozen call names those headers bring
— `clock_gettime`, `nanosleep` and the rest. Comments and string literals are
stripped before the scan, so a file may explain the rule without breaking it,
which is how the header above can name every one of them.

Three runs stand behind it: clean across 280 files; **three** hits with a
`<pthread.h>` and a `clock_gettime()` planted in the lock, so the gate is
armed rather than merely quiet; and **one** hit on the state of the repository
before the split — [`src/audiomp3/MP3Decoder.c`](../../src/audiomp3/MP3Decoder.c) had carried `#include
<unistd.h>` all along for `SEEK_SET`, which is ISO C and is `<stdio.h>` now.
