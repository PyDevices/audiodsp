# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The pump's own gates: same bytes, no allocation, survives a storm.

    <interpreter> tests/pump/pump_probe.py [case ...] [--fault WHICH]

Cases: ``identity``, ``alloc``, ``storm``, ``driver``, ``unpumpable``,
``swap``, ``writes``, ``reads``, ``tear``, ``fade``, ``graph``, ``table``,
``tail``, ``switch``, ``retarget_eof``, ``fade_retarget_eof``,
``retarget_room``, ``fade_retarget_null``, ``fade_retarget_limit``, ``hotmem``,
``zero_write``, ``converted_retarget``, ``ring_capacity``,
``service_limit``, ``threaded_fade_release``,
``park``, ``park_control``, ``held_final`` (all by default).
Faults: ``short`` and ``reuse`` (identity), ``alloc`` (alloc),
``stall`` (storm), ``unpumpable`` (unpumpable), ``unlocked`` (swap, writes),
``split`` (tear, graph), ``cut`` (fade), ``late`` and ``unqueued`` (graph),
``refused`` (table), ``drop`` (tail, service_limit), ``locked`` (reads), ``leak`` (hotmem),
``kept`` (park), ``resume_park``, ``resume_converted``, ``drop_last`` (park_control),
``noretry`` (zero_write), ``fits`` (ring_capacity), ``open_last`` (held_final).
Each one must make this exit non-zero; a probe whose failing mode is never
run is not a gate.

Runs on a MicroPython build carrying this repository as a usermod -- the one
``clean-build.yml`` makes -- and on CPython with this repository's wheel
installed. It does **not** need the platform driver: without one
``audiopump.threaded()`` is False and the same loop runs on the
interpreter's own thread, which is what the ``driver`` case checks and what
CPython always does. ``alloc`` needs MicroPython's heap lock and says it was
skipped anywhere else.

What each case is for
---------------------

``identity``  The pump's claim. Five graphs built from this repository's own
    nodes, each pulled twice: once by ``audiopump.pull()`` on this thread,
    once by ``audiopump.spawn()`` on the pump's, while the interpreter is
    deliberately busy with a GC storm. The digest is FNV-1a 64 over every
    byte, computed in C (``AUDIOPUMP_STATUS_DIGEST``) -- so the comparison
    is of the audio, not of a Python copy of it. **The graph is rebuilt
    between the two runs**, because a delay line, a reverb tank and an
    envelope all carry state: the second pull of one graph is not the same
    audio as the first, and comparing those would be comparing two different
    things and calling it a difference. ``--fault reuse`` does exactly that,
    to show the difference is visible.

``alloc``   ``micropython.heap_lock()`` turns any ``m_malloc`` into a raise,
    so a pull that survives it allocated nothing -- no averaging, no
    ``gc.mem_free()`` delta to read. Every graph is gated **cold**: built,
    then locked, with no warm-up pull, because a warm-up hides exactly the
    first-block allocation a pump hits on its first block. This is a small
    representative set of node types, not the whole palette; the full palette
    needs the component tier, which this repository does not depend on.

``storm``   Retargeting the pump onto new graphs, and releasing the old ones,
    **without parking it** -- the shape that caught a real race on an
    ESP32-P4: a root deinited straight after the retarget while the pump may
    still have been inside it, which shows up as fault=2 and a dead pump.

``driver``  Which platform driver the engine bound, and whether that agrees
    with ``threaded()``. A build with no driver still pumps; it just runs the
    loop on this thread.

``swap``    ``Convolver.load()`` and ``Convolver.synthesize()`` on a node the
    pump is pulling. Both used to build the new impulse in place with no lock,
    and the pull's own transform shares the scratch the build writes each
    partition through, so a pull that landed mid-build left that partition
    wrong until the next load (audiodsp#166). Where the pump has a thread of
    its own, the room is rebuilt over and over while the pump pulls it, and
    must then render exactly as a room built in peace does. Everywhere, the
    lock ledger must show the call took the lock, and where it can time the
    hold, the hold must be well under the call: the build runs unlocked and
    only the install is held. ``--fault unlocked`` counts across a call that
    takes no lock, and must fail. Skipped on CPython, whose extension has no
    pump lock: nothing there pulls from another thread.

``writes``  The control writes a pull reads, on the delays: every
    ``FeedbackDelay.set()`` option, and ``MultiTapDelay``'s ``taps`` and
    ``delay_ms``. Each must take the pump lock. ``taps`` used to resize its
    tables in place, freeing them while a pull on the pump's thread could be
    reading them, and the rest wrote what a pull reads with no lock at all
    (audiodsp#177). ``--fault unlocked`` writes ``mix`` instead, which takes
    no lock, and must fail. Skipped on CPython, as ``swap`` is.

``reads``   A getter takes no pump lock. While a decoder pulls from a
    socket, the interpreter thread holds the lock and the read has let the
    GIL go; a second thread whose getter then waited on the lock would hold
    the GIL while it waited, and neither thread could move (audiodsp#396).
    The deinit check every getter starts with is one word and needs no lock.
    Each read must leave the lock ledger at zero takes. ``--fault locked``
    makes a write that takes the lock instead, and must fail. Skipped on
    CPython, as ``swap`` is.

``hotmem``  A driver's hot memory carries the MP3 decoder's buffers. When
    the bound driver fills ``mem_alloc_hot`` and ``mem_free_hot``, the
    decoder's working buffers come from there, and every one goes back on
    ``deinit()``. Through ``_pumpsink``, which counts both: a decoder that
    plays the fixture to its end must take at least one block and give back
    exactly as many. ``--fault leak`` skips the ``deinit()`` and must fail.
    An ``audiograph.Graph`` takes its buffers, tables and node state from
    the driver's ``mem_alloc_graph`` pair, which ``_pumpsink`` counts with
    the same counters: one that has been pulled gives every block back on
    ``deinit()``, a second one when it is collected, and two that traded
    patches with ``swap()`` give back what they hold between them. The same
    fault skips those ``deinit()`` calls. Skipped on a build without
    ``_pumpsink``; the decoder's half also without ``audiomp3``.

``tear``    One ``set()`` is one change. The six nodes whose ``set()``
    takes a table of options -- ``Waveshaper``, ``Ladder``, ``Bank``,
    ``Dynamics``, ``FeedbackDelay`` and ``Tank`` -- used to write each option
    into the running config as it was read, so a pull landing between two
    options of one call played a block of a filter nobody asked for: a click
    (audiodsp#109). The pull is put exactly there, on every build: the second
    option's value is an object whose ``__float__`` pulls a block from the
    node, which is the moment the pump's thread would land. That block must
    be the one a twin with the same history renders with the whole OLD
    setting. Each class first shows the first option alone changes the block,
    so a match is not a comparison the material cannot fail. A ``set()`` that
    raises on a bad keyword must change nothing at all. Where the pump has a
    thread, a stateless ``Waveshaper`` is then flipped between two settings
    while the pump pulls it, and every sample must belong to one setting or
    the other. ``--fault split`` applies the first option in a call of its
    own -- the shape of the old code -- and must fail. Skipped on CPython,
    whose extension has no pump.

``fade``    A swap that outlasts the ring fades out and back in instead of
    cutting the speaker off. ``retarget(tail, fade=True)`` between two
    constant tails must put out the old level ramped to silence over one
    block and then the new level ramped up from it over the next -- exact
    values, on every build, through ``service()`` where there is no thread.
    Where there is a thread, ``park(fade=True)`` is held for 200 ms while
    this thread drains the ring at the speaker's pace: the ring must never
    run dry, the audio must ramp down, stay silent and ramp back up, and a
    park that ends before the deadline must be inaudible -- the same audio
    as no park at all. ``--fault cut`` asks for neither fade, and must fail.

``graph``   An ``audiograph.Graph`` is a source the pump pulls, and
    ``set()`` from this thread reaches it through the graph's own queue, which
    the renderer drains at the top of a block. Left and right are two
    constants, always set together to +v and -v inside ``hold()`` and
    ``commit()``. Every block must hold one value per channel, from one batch;
    a block pulled while the batch is held must still play the old pair; and
    the new pair must sound no later than the block after the one in flight at
    ``commit()``. Where the pump has a thread, 3000 batches are then committed
    as fast as this thread can while it pulls, and no block may be torn. The
    graph is also among the graphs ``identity`` and ``alloc`` pull, so a
    graph pulled by the pump is the same bytes and allocates nothing. Faults:
    ``split`` commits half a batch and lets the pump pull before the rest,
    ``late`` commits two blocks after the bound, and ``unqueued`` writes past
    the queue with ``_set_now()``. Each must fail.

``park``    A park that times out is withdrawn. ``park(0)`` on a pump that is
    playing returns False, plain and fading, and the pump must carry on: the
    speaker draining its ring keeps getting blocks for the next 200 ms, and
    the status block does not say parked. A request left standing after the
    timeout parked the pump at its next boundary with nobody to unpark it,
    and the output went silent. Only a pump with a thread can time out, so
    a build without one skips it. ``--fault kept`` leaves a park standing
    after the timeout, and must fail.

``park_control``    A fade request preserves an acknowledged boundary park
    through a short timeout, a full ring and different conversion scratch
    sizes. A bounded run still plays its final block, including when a direct
    fading park holds it. ``resume_park`` and ``resume_converted`` release the
    park early, and ``drop_last`` stops before the last block can play.

``held_final``    An oversized final fade fills its ring and joins before any
    drain. A C sink that closes on the final held block reports error 6
    whether the park was acknowledged or withdrawn. ``open_last`` leaves
    the sink open and must fail.
"""

import gc
import os
import struct
import sys

try:
    import micropython
except ImportError:  # CPython: no heap lock, so no allocation gate
    micropython = None

import audiospace
import audiocore
import audiograph
import audiodelays
import audiofilters
import audiofreeverb
import audiotone
import audiomixer
import audiovoices
import audiopump
import synthio
from array import array

RATE = 48000
CHANNELS = 2
BLOCK_FRAMES = 256

#: Blocks per identity run. Long enough for a reverb tank to fill and for
#: the GC storm to land inside the pump's run, short enough to be seconds.
BLOCKS = 4000

#: Blocks per cold allocation gate. The first is the one that matters.
ALLOC_BLOCKS = 60

WORDS = "<8Q"
BLOCKS_AT, BYTES_AT, DIGEST_AT, RESULT_AT, RUNNING_AT, ERROR_AT = range(6)
FAULT_AT = 24
SINK_US_AT, SINK_TIMEOUTS_AT, SINK_BYTES_AT = 13, 14, 15
RING_WAITS_AT = 32


def status():
    return bytearray(audiopump.STATUS_BYTES)


def read(block):
    return struct.unpack_from(WORDS, block)


def fault_word(block):
    return struct.unpack_from("<Q", block, FAULT_AT * 8)[0]


def status_word(block, index):
    return struct.unpack_from("<Q", block, index * 8)[0]


def tone(frames=BLOCK_FRAMES * 40, step=97):
    """A deterministic buffer -- no clock, no random, no float rounding."""
    data = array("h", bytes(2 * frames * CHANNELS))
    for index in range(frames):
        value = ((index * step) % 4096) - 2048
        for channel in range(CHANNELS):
            data[index * CHANNELS + channel] = value
    return data


def raw():
    return audiocore.RawSample(tone(), sample_rate=RATE,
                               channel_count=CHANNELS)


# --- the five graphs -------------------------------------------------------
#
# One per node family this repository owns, each holding the state that makes
# a second pull of the same object different from the first: an envelope, a
# delay line, a reverb tank, a filter's history, a mixer's voice position.


def graph_synth(keep):
    synth = synthio.Synthesizer(sample_rate=RATE, channel_count=CHANNELS)
    envelope = synthio.Envelope(attack_time=0.01, decay_time=0.1,
                                release_time=0.2, attack_level=0.8,
                                sustain_level=0.4)
    for frequency in (164.81, 246.94, 329.63):
        synth.press(synthio.Note(frequency=frequency, envelope=envelope))
    keep.append(synth)
    return synth


def graph_echo(keep):
    source = raw()
    echo = audiodelays.Echo(max_delay_ms=200, delay_ms=80, decay=0.6,
                            sample_rate=RATE, channel_count=CHANNELS,
                            buffer_size=BLOCK_FRAMES * CHANNELS * 2)
    echo.play(source, loop=True)
    keep += [source, echo]
    return echo


def graph_filter(keep):
    source = raw()
    node = audiofilters.Filter(
        filter=synthio.Biquad(synthio.FilterMode.LOW_PASS,
                              frequency=900.0),
        sample_rate=RATE, channel_count=CHANNELS,
        buffer_size=BLOCK_FRAMES * CHANNELS * 2)
    node.play(source, loop=True)
    keep += [source, node]
    return node


def graph_reverb(keep):
    source = raw()
    verb = audiofreeverb.Freeverb(roomsize=0.7, damp=0.4, mix=0.5,
                                  sample_rate=RATE, channel_count=CHANNELS,
                                  buffer_size=BLOCK_FRAMES * CHANNELS * 2)
    verb.play(source, loop=True)
    keep += [source, verb]
    return verb


def graph_mixer(keep):
    mixer = audiomixer.Mixer(voice_count=2, sample_rate=RATE,
                             channel_count=CHANNELS, bits_per_sample=16,
                             samples_signed=True,
                             buffer_size=BLOCK_FRAMES * CHANNELS * 2)
    for voice, step in enumerate((97, 61)):
        source = audiocore.RawSample(tone(step=step), sample_rate=RATE,
                                     channel_count=CHANNELS)
        keep.append(source)
        mixer.voice[voice].level = 0.5
        mixer.play(source, voice=voice, loop=True)
    keep.append(mixer)
    return mixer


def graph_compiled(keep):
    """An audiograph.Graph pulled as a source: a saw through a ladder and a
    feedback delay, so the second pull of one graph differs from the first."""
    g = audiograph.Graph(sample_rate=RATE, frames=BLOCK_FRAMES,
                         channel_count=CHANNELS, buffers=8, nodes=8)
    saw, vcf, echo = g.buffer(), g.buffer(), g.buffer()
    osc = g.add(audiograph.OSC, audiograph.ALWAYS, (None, None, None, None),
                saw)
    g.set(osc, audiograph.OSC_WAVEFORM, 1)
    g.set(osc, audiograph.OSC_FREQUENCY, 110.0)
    g.set(osc, audiograph.OSC_LEVEL, 0.5)
    g.add(audiograph.LADDER, audiograph.ALWAYS, (saw, None), vcf)
    delay = g.add(audiograph.FBDELAY, audiograph.ALWAYS, (vcf,), echo, 64.0)
    g.set(delay, audiograph.DELAY_MS, 30.0)
    g.set(delay, audiograph.DELAY_MIX, 0.5)
    g.add(audiograph.OUT, audiograph.ALWAYS, (echo, vcf), None)
    keep.append(g)
    return g


GRAPHS = (("synth", graph_synth), ("echo", graph_echo),
          ("filter", graph_filter), ("reverb", graph_reverb),
          ("mixer", graph_mixer), ("graph", graph_compiled))


def say(name, ok, detail):
    print("  %-9s %-4s %s" % (name, "ok" if ok else "FAIL", detail))
    return ok


# --- identity --------------------------------------------------------------


def interpreter_pull(build, blocks):
    keep = []
    block = status()
    audiopump.pull(build(keep), blocks, block)
    return read(block), keep


def pump_pull(build, blocks, graph=None):
    """The same pull on the pump's thread, with this one deliberately busy.

    On a build with no platform driver there IS no other thread: `spawn()`
    leaves the loop in service mode and `service()` runs it here. The churn
    still happens between blocks, which is the same question asked of the
    shape that port has.
    """
    keep = []
    tail = build(keep) if graph is None else graph
    block = status()
    threaded = bool(audiopump.threaded())
    audiopump.spawn(tail, blocks, block)
    rounds = 0
    # Driven off the BLOCK COUNT, not off `running`: the pump's thread sets
    # `running` itself, so there is a window after spawn() where it still
    # reads 0 and a loop waiting on it exits before the storm has churned
    # once. Then the digests match because nothing ever happened.
    while read(block)[BLOCKS_AT] < blocks and rounds < 200000:
        if not threaded:
            audiopump.service(16)
        rubbish = [bytearray(64) for _ in range(200)]
        rubbish.clear()
        gc.collect()
        rounds += 1
    if rounds >= 200000:
        audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    return read(block), rounds, keep


def identity(fault):
    ok = True
    for name, build in GRAPHS:
        gc.collect()
        blocks = BLOCKS
        here, keep = interpreter_pull(build, blocks)
        if fault == "short":
            blocks = BLOCKS // 2
        there, rounds, other = pump_pull(
            build, blocks, graph=keep[-1] if fault == "reuse" else None)
        same = (here[DIGEST_AT] == there[DIGEST_AT]
                and here[BLOCKS_AT] == there[BLOCKS_AT]
                and here[BLOCKS_AT] > 0)
        ok = say(name, same,
                 "interp %016x / pump %016x over %d/%d blocks, %d gc rounds "
                 "on the interpreter" % (here[DIGEST_AT], there[DIGEST_AT],
                                         here[BLOCKS_AT], there[BLOCKS_AT],
                                         rounds)) and ok
        del keep, other
    return ok


# --- the cold allocation gate ----------------------------------------------


def gate(tail, blocks=ALLOC_BLOCKS, allocate=False):
    block = status()
    gc.collect()
    raised = None
    micropython.heap_lock()
    try:
        if allocate:
            # Not a pull: the gate's own mechanism, shown firing. If this
            # does NOT raise, heap_lock is doing nothing and every "ok"
            # below is worthless.
            if len(bytearray(64)) != 64:
                raise AssertionError("unreachable")
        audiopump.pull(tail, blocks, block)
    except BaseException as exc:          # noqa: BLE001 - the gate's point
        raised = exc
    micropython.heap_unlock()
    return raised, read(block)


def alloc(fault):
    if micropython is None:
        # CPython allocates for every Python object it touches and has no
        # heap lock to prove otherwise, so this gate is MicroPython's alone,
        # and so is its planted fault. Said rather than silently passed.
        print("  alloc     skip no heap lock on this interpreter")
        return True
    ok = True
    for name, build in GRAPHS:
        keep = []
        tail = build(keep)
        raised, block = gate(tail, allocate=(fault == "alloc"))
        clean = raised is None and block[ERROR_AT] in (0, 3)
        detail = ("%d blocks pulled with the heap locked"
                  % block[BLOCKS_AT])
        if raised is not None:
            detail = ("allocated after %d blocks: %s: %s"
                      % (block[BLOCKS_AT], type(raised).__name__, raised))
        elif block[ERROR_AT] not in (0, 3):
            detail = "the pull stopped with error %d" % block[ERROR_AT]
        ok = say(name, clean, detail) and ok
        del keep
    return ok


# --- the storm -------------------------------------------------------------


def wait_for(block, blocks, spins=200000):
    """Wait until the pump has pulled `blocks` more. True if it did.

    Where there is no driver the pump has no thread, so waiting for it to
    get on with it would wait for ever: `service()` is the loop, on this
    thread, and the wait is a call rather than a spin.
    """
    want = read(block)[BLOCKS_AT] + blocks
    threaded = bool(audiopump.threaded())
    spun = 0
    while read(block)[BLOCKS_AT] < want and spun < spins:
        if not threaded:
            audiopump.service(blocks)
        spun += 1
    return read(block)[BLOCKS_AT] >= want


def storm(fault):
    """Retarget onto a new graph and release the old one, never parking.

    The release is a real ``deinit()``, not a dropped reference: dropping one
    leaves the node alive until a collection that may never come, so it would
    prove nothing. What must hold is that the pump is demonstrably **inside
    the new graph** before the old one goes -- that is the wait below, and
    `--fault stall` deinits the graph the pump is still pulling to show the
    probe can see the fault that follows.
    """
    rounds = 12
    keep = []
    current = graph_mixer(keep)
    block = status()
    audiopump.spawn(current, 0x7FFFFFFF, block)
    moved = 0
    stalled = 0
    if fault == "stall":
        wait_for(block, 4)
        current.deinit()                  # released under a running pump
        wait_for(block, 4)
    else:
        for _round in range(rounds):
            fresh = []
            nxt = graph_echo(fresh)
            audiopump.retarget(nxt)
            if not wait_for(block, 2):
                stalled += 1
            current.deinit()              # the old root, one graph late
            del keep[:]
            keep = fresh
            current = nxt
            moved += 1
    audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    final = read(block)
    clean = final[ERROR_AT] == 0 and fault_word(block) == 0
    return say("storm", clean and not stalled and final[BLOCKS_AT] > 0,
               "%d retargets, %d stalls, %d blocks, error=%d fault=%d"
               % (moved, stalled, final[BLOCKS_AT], final[ERROR_AT],
                  fault_word(block)))


# --- the driver ------------------------------------------------------------


def driver(fault):
    name = audiopump.driver()
    threads = bool(audiopump.threaded())
    # A build with no driver bound still pumps: `threaded()` goes False and
    # `service()` runs the same loop on the interpreter's thread. A driver
    # with a thread of its own gives the pump one; a driver with only a sink
    # (the stm32 DAC, and the probes' `sinkstub`) leaves it in service mode.
    threaded_drivers = ("pthread", "win32", "esp32")
    agrees = (name in threaded_drivers) == threads
    known = name in threaded_drivers + ("none", "stm32", "sinkstub")
    return say("driver", agrees and known,
               "driver()=%r threaded()=%s" % (name, threads))


# --- unpumpable ------------------------------------------------------------


#: Same convention route_probe.py uses: CI points this at the runner's temp
#: directory so a probe never writes into the checkout.
# A board's `os` has no getenv; there the fallback below decides.
_TMP = os.getenv("PUMP_PROBE_TMP") if hasattr(os, "getenv") else None
if _TMP is None:
    try:
        import tempfile
        _TMP = tempfile.gettempdir()
    except ImportError:      # MicroPython
        _TMP = "/tmp"


def _wave_file(path=None, frames=2048):
    """A real RIFF/WAVE on the filesystem, because `WaveFile` parses one."""
    path = path or (_TMP + "/audiodsp_probe.wav")
    data = bytearray()
    for frame in range(frames):
        value = (frame * 97) % 20000 - 10000
        data += bytes((value & 0xFF, (value >> 8) & 0xFF))
    header = (b"RIFF" + (36 + len(data)).to_bytes(4, "little") + b"WAVEfmt "
              + (16).to_bytes(4, "little") + (1).to_bytes(2, "little")
              + (1).to_bytes(2, "little") + (8000).to_bytes(4, "little")
              + (16000).to_bytes(4, "little") + (2).to_bytes(2, "little")
              + (16).to_bytes(2, "little")
              + b"data" + len(data).to_bytes(4, "little"))
    with open(path, "wb") as handle:
        handle.write(header + bytes(data))
    return path


def _refused(tail):
    """Did `spawn()` say no, with the sentence rather than a fault number?"""
    block = status()
    try:
        # Positional, as everywhere else in this file: spawn's first three
        # arguments are required and the binding wants them that way.
        audiopump.spawn(tail, 4, block)
    except ValueError as error:
        return "file-backed" in str(error)
    audiopump.shutdown()
    return False


def unpumpable(fault):
    """audiodsp#112. A file-backed source is refused at HANDOVER, however deep
    in the graph it sits -- not found by the pump at the first block, as a
    fault and silence.

    The depth is the whole point: a `WaveFile` as the tail was always caught,
    because the old check read one type name. Behind a Filter, or behind a
    Mixer's second voice, it was not.

    `--fault unpumpable` asserts the *negative* control instead: a graph with
    no file in it must NOT be refused, so a check that simply raised every
    time would fail here.
    """
    import audiocore
    import audiomixer
    import audioutility

    path = _wave_file()
    keep = []
    ok = True

    if fault == "unpumpable":
        # The control: nothing file-backed anywhere, so spawn() must accept.
        tail = raw()
        refused = _refused(tail)
        if not refused:
            audiopump.shutdown()
        return say("unpumpable", refused,
                   "a clean graph was accepted, so the check does not just "
                   "raise -- inverted by --fault, and this must FAIL")

    wave = audiocore.WaveFile(open(path, "rb"))
    keep.append(wave)
    ok = say("tail", _refused(wave), "a WaveFile handed over directly") and ok

    # A Port rather than a Filter: it takes its source positionally and
    # adopts its format, so the row is about the WALK and not about matching
    # a rate.
    wave = audiocore.WaveFile(open(path, "rb"))
    deep = audioutility.Port(wave)
    keep.extend((wave, deep))
    ok = say("one deep", _refused(deep), "a WaveFile behind a Port") and ok

    wave = audiocore.WaveFile(open(path, "rb"))
    mixer = audiomixer.Mixer(voice_count=2, sample_rate=8000, channel_count=1,
                             bits_per_sample=16, samples_signed=True,
                             buffer_size=512)
    # Voice 0 deliberately left silent: an empty slot must not end the walk.
    mixer.play(wave, voice=1)
    keep.extend((wave, mixer))
    ok = say("behind mix", _refused(mixer),
             "a WaveFile on a Mixer's SECOND voice, first voice silent") and ok

    ok = say("clean", not _refused(raw()),
             "a graph with no file in it is still accepted") and ok
    return ok


# --- swap ------------------------------------------------------------------


def _ticks_us():
    import time
    if hasattr(time, "ticks_us"):
        return time.ticks_us()
    return int(time.perf_counter() * 1000000)


def _room():
    return audiospace.Convolver(sample_rate=RATE, channel_count=CHANNELS,
                                   max_taps=3840, ir_channels=2)


def _impulse(seed):
    taps = array("h", [0] * (3840 * 2))
    value = seed
    for i in range(len(taps)):
        value = (value * 1103515245 + 12345) & 0x7FFFFFFF
        taps[i] = ((value >> 16) & 0x3FFF) - 0x2000
    return taps


def _render(node, blocks=40):
    node.clear()
    node.play(raw())
    out = bytearray()
    for _ in range(blocks):
        out += bytes(audiocore.get_buffer(node)[1])
    return bytes(out)


def _rebuilt_under_the_pump(rebuild, finish):
    """Rebuild a room the pump is pulling, then compare it with one built
    while nothing pulls. Returns (same, blocks the pump pulled)."""
    room = _room()
    room.play(raw())
    room.synthesize(decay=0.08, seed=1)
    block = status()
    audiopump.spawn(room, 1 << 30, block)
    spins = 0
    while read(block)[BLOCKS_AT] < 50 and spins < 1000000:
        spins += 1
    for round_ in range(30):
        rebuild(room, round_)
    finish(room)
    pulled = read(block)[BLOCKS_AT]
    audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    reference = _room()
    finish(reference)
    same = _render(room) == _render(reference)
    room.deinit()
    reference.deinit()
    return same, pulled


def swap(fault):
    if sys.implementation.name == "cpython":
        return say("swap", True, "skipped: the CPython extension has no pump "
                   "lock, and nothing there pulls from another thread")
    threaded = bool(audiopump.threaded())
    ok = True
    if threaded:
        impulses = (_impulse(3), _impulse(4))
        races = (
            ("synthesize",
             lambda room, k: room.synthesize(decay=0.08, seed=7 + k % 2),
             lambda room: room.synthesize(decay=0.08, seed=7)),
            ("load",
             lambda room, k: room.load(impulses[k % 2], channels=2),
             lambda room: room.load(impulses[0], channels=2)),
        )
        for name, rebuild, finish in races:
            same, pulled = _rebuilt_under_the_pump(rebuild, finish)
            ok = say(name, same, "%s after 30 rebuilds while the pump pulled "
                     "%d blocks" % ("the same room" if same else
                                    "a DIFFERENT room", pulled)) and ok
    room = _room()
    room.play(raw())
    room.synthesize(decay=0.08, seed=1)
    for _ in range(4):
        audiocore.get_buffer(room)
    impulse = _impulse(5)
    calls = (
        ("synthesize", lambda: room.synthesize(decay=0.08, seed=2)),
        ("load", lambda: room.load(impulse, channels=2)),
    )
    for name, call in calls:
        if fault == "unlocked":
            call = lambda: room.set(mix=0.5)   # noqa: E731 -- takes no lock
        gc.collect()
        audiopump.lock_reset()
        start = _ticks_us()
        call()
        took = _ticks_us() - start
        stats = audiopump.lock_stats()
        takes, held = stats[3], stats[6]
        good = takes >= 1
        detail = "%d lock take(s)" % takes
        if threaded:
            # The build is the long part and runs unlocked; what the lock
            # covers is a copy and two one-block convolutions per channel.
            good = good and held * 2 < took
            detail += ", held %d us of a %d us call" % (held, took)
        ok = say(name, good, detail) and ok
    room.deinit()
    return ok


# --- writes ----------------------------------------------------------------


def writes(fault):
    if sys.implementation.name == "cpython":
        return say("writes", True, "skipped: the CPython extension has no "
                   "pump lock, and nothing there pulls from another thread")
    echo = audiospace.FeedbackDelay(max_delay_ms=200, sample_rate=RATE,
                                   channel_count=CHANNELS)
    taps = audiodelays.MultiTapDelay(
        max_delay_ms=200, delay_ms=150, taps=(0.2, 0.5), sample_rate=RATE,
        channel_count=CHANNELS, buffer_size=BLOCK_FRAMES * 4)
    for node in (echo, taps):
        node.play(raw())
        for _ in range(4):
            audiocore.get_buffer(node)
    shape = array("h", [0, 16000, 0, -16000])
    calls = [
        ("echo.set(%s)" % name,
         lambda name=name: echo.set(**{name: 0.25}))
        for name in ("delay_ms", "feedback", "mix", "damping_hz", "cut_hz",
                     "wow_hz", "wow_depth_ms", "cross_feed", "loop_drive",
                     "input_pan", "delay_slew", "wow_am_depth",
                     "loop_semitones", "loop_window_ms")
    ]
    calls.append(("echo.set(wow_shape)", lambda: echo.set(wow_shape=shape)))
    calls.append(("taps.taps", lambda: setattr(taps, "taps", (0.1, 0.4, 0.7))))
    calls.append(("taps.delay_ms", lambda: setattr(taps, "delay_ms", 90)))
    ok = True
    for name, call in calls:
        if fault == "unlocked":
            call = lambda: setattr(taps, "mix", 0.5)   # noqa: E731
        audiopump.lock_reset()
        call()
        takes = audiopump.lock_stats()[3]
        ok = say(name, takes >= 1, "%d lock take(s)" % takes) and ok
    echo.deinit()
    taps.deinit()
    return ok


# --- reads -----------------------------------------------------------------


def _mp3_fixture():
    here = sys.argv[0].replace("\\", "/").rsplit("/", 1)
    root = here[0] + "/.." if len(here) > 1 else ".."
    return root + "/parity/fixtures/rewind.mp3"


def reads(fault):
    if sys.implementation.name == "cpython":
        return say("reads", True, "skipped: the CPython extension has no "
                   "pump lock, and nothing there pulls from another thread")
    keep = []
    echo = graph_echo(keep)
    node = graph_filter(keep)
    mixer = graph_mixer(keep)
    for each in (echo, node, mixer):
        for _ in range(2):
            audiocore.get_buffer(each)
    calls = [
        ("Echo.playing", lambda: echo.playing),
        ("Filter.playing", lambda: node.playing),
        ("Filter.filter", lambda: node.filter),
        ("Mixer.playing", lambda: mixer.playing),
        ("Mixer.voice", lambda: mixer.voice),
    ]
    decoder = None
    try:
        import audiomp3
    except ImportError:
        say("MP3Decoder", True, "skipped: this build has no audiomp3")
    else:
        decoder = audiomp3.MP3Decoder(_mp3_fixture())
        audiocore.get_buffer(decoder)
        calls += [
            ("MP3Decoder.samples_decoded", lambda: decoder.samples_decoded),
            ("MP3Decoder.rms_level", lambda: decoder.rms_level),
            ("MP3Decoder.file", lambda: decoder.file),
        ]
    delay = audiospace.FeedbackDelay(max_delay_ms=200, sample_rate=RATE,
                                    channel_count=CHANNELS)
    keep.append(delay)
    ok = True
    for name, call in calls:
        if fault == "locked":
            call = lambda: delay.set(mix=0.25)   # noqa: E731 -- takes the lock
        audiopump.lock_reset()
        call()
        takes = audiopump.lock_stats()[3]
        ok = say(name, takes == 0, "%d lock take(s)" % takes) and ok
    if decoder is not None:
        decoder.deinit()
    for each in keep:
        each.deinit()
    return ok


# --- hotmem ----------------------------------------------------------------


def _hotmem_graph(_pumpsink, fault):
    import gc
    taken0, given0 = _pumpsink.hot()
    keep = []
    g = graph_compiled(keep)
    taken1, _given = _pumpsink.hot()
    first = bytes(audiocore.get_buffer(g)[1])
    second = bytes(audiocore.get_buffer(g)[1])
    if fault != "leak":
        g.deinit()
    taken2, given2 = _pumpsink.hot()
    taken = taken1 - taken0
    ok = say("graph memory from the driver", taken > 0 and first != second,
             "%d blocks taken, two pulls rendered" % taken)
    ok = say("graph: all given back on deinit()",
             given2 - given0 == taken and taken2 == taken1,
             "%d of %d given back" % (given2 - given0, taken)) and ok
    refused = False
    try:
        g.buffer()
    except ValueError:
        refused = True
    ok = say("graph: a released graph refuses", refused or fault == "leak",
             "buffer() after deinit()") and ok
    del keep[:]
    g = None

    # Two graphs that traded patches: between them they hold what both took,
    # whichever one each block now belongs to.
    taken0, given0 = _pumpsink.hot()
    a = graph_compiled(keep)
    b = audiograph.Graph(sample_rate=RATE, frames=BLOCK_FRAMES,
                         channel_count=CHANNELS, buffers=4, nodes=4)
    a.swap(b)
    audiocore.get_buffer(b)
    taken1, _given = _pumpsink.hot()
    if fault != "leak":
        a.deinit()
        b.deinit()
    _taken, given1 = _pumpsink.hot()
    ok = say("graph: swapped graphs give back both patches",
             given1 - given0 == taken1 - taken0,
             "%d of %d given back" % (given1 - given0, taken1 - taken0)) and ok
    del keep[:]
    a = b = None

    # The finaliser: a graph nobody released goes back when it is collected.
    def dropped():
        taken0, given0 = _pumpsink.hot()
        graph_compiled([])
        return _pumpsink.hot()[0] - taken0, given0
    taken, given0 = dropped()
    if fault != "leak":
        gc.collect()
    back = _pumpsink.hot()[1] - given0
    return say("graph: a dropped graph is given back when collected",
               back >= taken, "%d of %d given back" % (back, taken)) and ok


def hotmem(fault):
    try:
        import _pumpsink
    except ImportError:
        return say("hotmem", True, "skipped: this build has no _pumpsink test driver")
    ok = _hotmem_graph(_pumpsink, fault)
    try:
        import audiomp3
    except ImportError:
        return say("hotmem", True, "decoder skipped: this build has no audiomp3") and ok
    taken0, given0 = _pumpsink.hot()
    decoder = audiomp3.MP3Decoder(_mp3_fixture())
    taken1, given1 = _pumpsink.hot()
    blocks = 0
    while True:
        result, _buf = audiocore.get_buffer(decoder)
        blocks += 1
        if result == 0 or blocks > 10000:
            break
    if fault != "leak":
        decoder.deinit()
    taken2, given2 = _pumpsink.hot()
    taken = taken1 - taken0
    ok = say("decoder buffers from the hot pair", taken > 0,
             "%d taken for %d buffers decoded" % (taken, blocks)) and ok
    back = given2 - given0
    return say("all given back on deinit()", back == taken and taken2 == taken1,
               "%d of %d given back" % (back, taken)) and ok


# --- tear ------------------------------------------------------------------


class _Midway:
    """A value whose float conversion pulls a block from `node` first -- the
    moment a pull on the pump's thread lands in the middle of a set()."""

    def __init__(self, node, value):
        self.node = node
        self.value = value
        self.block = None

    def __float__(self):
        self.block = bytes(audiocore.get_buffer(self.node)[1])
        return self.value


_LINEAR = array("h", [-32767, 32767])


def _tear_nodes():
    """(name, build, set): building twice gives two nodes with identical
    history. `set(node, **extra)` calls set() with a first option and then
    `extra`, as literal keywords, because a keyword call keeps its order and a
    `**dict` does not: MicroPython's dict is unordered, and a probe that splat
    one put the hook ahead of the option it was meant to follow on five of six
    classes, and passed the unfixed code."""
    def shaper():
        return audiotone.Waveshaper(curve=_LINEAR, sample_rate=RATE,
                                      channel_count=CHANNELS)

    def ladder():
        return audiotone.Ladder(sample_rate=RATE, channel_count=CHANNELS,
                                  cutoff_hz=2000)

    def bank():
        node = audiovoices.Bank(modes=2, sample_rate=RATE,
                               channel_count=CHANNELS, mix=0.5)
        node.set_mode(0, 220.0, 0.5, 1.0)
        node.set_mode(1, 660.0, 0.3, 0.5)
        return node

    def dynamics():
        return audiotone.Dynamics(sample_rate=RATE, channel_count=CHANNELS,
                                      threshold_db=-40, ratio=2)

    def echo():
        return audiospace.FeedbackDelay(max_delay_ms=20, delay_ms=5,
                                       sample_rate=RATE,
                                       channel_count=CHANNELS)

    def tank():
        return audiospace.Tank(sample_rate=RATE, channel_count=CHANNELS)

    return (
        ("Waveshaper", shaper,
         lambda n, **k: n.set(pre_gain=2.0, **k), "post_gain", 0.5),
        ("Ladder", ladder,
         lambda n, **k: n.set(cutoff_hz=300.0, **k), "resonance", 1.5),
        ("Bank", bank, lambda n, **k: n.set(mix=1.0, **k), "gain", 2.0),
        ("Dynamics", dynamics,
         lambda n, **k: n.set(threshold_db=-30.0, **k), "ratio", 8.0),
        ("FeedbackDelay", echo,
         lambda n, **k: n.set(mix=0.9, **k), "feedback", 0.6),
        ("Tank", tank, lambda n, **k: n.set(mix=0.8, **k), "decay", 0.3),
    )


def _twins(build):
    nodes = []
    for _ in range(2):
        node = build()
        node.play(raw())
        for _ in range(6):
            audiocore.get_buffer(node)
        nodes.append(node)
    return nodes


def _tear_race(fault, rounds=4000):
    """A stateless Waveshaper flipped between two settings while the pump
    pulls it: every output sample belongs to one setting or to the other."""
    level = 8000
    flat = array("h", [level] * (BLOCK_FRAMES * CHANNELS))
    a = {"pre_gain": 1.0, "post_gain": 1.0}
    b = {"pre_gain": 0.5, "post_gain": 0.5}

    def node_at(setting):
        node = audiotone.Waveshaper(curve=_LINEAR, oversample=1,
                                      sample_rate=RATE,
                                      channel_count=CHANNELS, **setting)
        node.play(audiocore.RawSample(flat, sample_rate=RATE,
                                      channel_count=CHANNELS))
        return node

    def value_at(setting):
        node = node_at(setting)
        block = array("h", bytes(audiocore.get_buffer(node)[1]))
        node.deinit()
        return set(block)

    good = value_at(a) | value_at(b)
    node = node_at(a)
    ring = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 64)
    out = bytearray(len(ring))
    block = status()
    audiopump.spawn(node, 1 << 30, block, ring=ring)
    torn = 0
    seen = 0
    for round_ in range(rounds):
        if fault == "split":
            node.set(pre_gain=b["pre_gain"] if round_ % 2 else a["pre_gain"])
            node.set(post_gain=b["post_gain"] if round_ % 2 else a["post_gain"])
        else:
            node.set(**(b if round_ % 2 else a))
        if round_ % 16 == 15:
            got = audiopump.drain(out)
            samples = array("h", out[:got - got % 2])
            seen += len(samples)
            for sample in samples:
                if sample not in good:
                    torn += 1
    audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    node.deinit()
    return torn, seen


def tear(fault):
    if sys.implementation.name == "cpython":
        return say("tear", True, "skipped: the CPython extension has no pump, "
                   "and nothing there pulls between two options")
    ok = True
    for name, build, first, second, value in _tear_nodes():
        node, twin = _twins(build)
        old = bytes(audiocore.get_buffer(twin)[1])
        # Can the material see a half-applied set? A twin with only the first
        # option changed must render something else.
        probe, spare = _twins(build)
        first(probe)
        expressive = bytes(audiocore.get_buffer(probe)[1]) != old
        midway = _Midway(node, value)
        # One keyword left in a **k is still one keyword, in its place after
        # the first option: the order that matters is first, then the hook.
        if fault == "split":
            first(node)
            node.set(**{second: midway})
        else:
            first(node, **{second: midway})
        whole = midway.block == old
        ok = say(name, expressive and whole,
                 "%s; %s" % ("a pull in the middle of set() heard the old "
                             "setting whole" if whole else
                             "a pull in the middle of set() heard HALF of it",
                             "the first option alone moves the block"
                             if expressive else
                             "the first option alone changes NOTHING, so this "
                             "cannot see a tear")) and ok
        # A refused set() leaves the node exactly as it was.
        for each in (node, twin):
            each.deinit()
        node, twin = _twins(build)
        refused = False
        try:
            if fault == "split":
                first(node)
                node.set(no_such_option=1.0)
            else:
                first(node, no_such_option=1.0)
        except TypeError:
            refused = True
        same = bytes(audiocore.get_buffer(node)[1]) == \
            bytes(audiocore.get_buffer(twin)[1])
        ok = say(name, refused and same,
                 "a refused set() %s" % ("changed nothing" if same else
                                         "LEFT PART OF ITSELF APPLIED")) and ok
        for each in (node, twin, probe, spare):
            each.deinit()
    if audiopump.threaded():
        torn, seen = _tear_race(fault)
        ok = say("race", torn == 0 and seen > 0,
                 "%d of %d samples from neither setting, a Waveshaper flipped "
                 "4000 times while the pump pulled it" % (torn, seen)) and ok
    return ok


# --- fade ------------------------------------------------------------------


def _ramp(level, frames, up):
    """What the pump's ramp makes of a constant `level` over one block."""
    out = []
    for k in range(frames):
        gain = ((k + 1) << 15) // frames if up else \
            (32768 * (frames - 1 - k)) // frames
        out.append((level * gain) >> 15)
    return out


def _flat(level, frames=BLOCK_FRAMES):
    return audiocore.RawSample(array("h", [level] * (frames * CHANNELS)),
                               sample_rate=RATE, channel_count=CHANNELS)


def _frames(data):
    samples = array("h", bytes(data))
    return [samples[i] for i in range(0, len(samples), CHANNELS)]


def _sleep_us(us):
    import time
    if hasattr(time, "sleep_us"):
        time.sleep_us(us)
    else:
        time.sleep(us / 1000000)


def _fade_swap(fault):
    """retarget(fade=True) between two constant tails, read from the ring."""
    old, new = _flat(8000), _flat(-6000)
    block = status()
    ring = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 16)
    out = bytearray(len(ring))
    threaded = audiopump.spawn(old, 1 << 30, block, ring=ring, loop=True) >= 0
    got = bytearray()

    def take():
        if not threaded:
            audiopump.service(4)
        else:
            _sleep_us(2000)
        n = audiopump.drain(out)
        got.extend(out[:n])

    while len(got) < BLOCK_FRAMES * CHANNELS * 2 * 4:
        take()
    if fault == "cut":
        audiopump.retarget(new, loop=True)
    else:
        audiopump.retarget(new, loop=True, fade=True)
    while len(got) < BLOCK_FRAMES * CHANNELS * 2 * 40:
        take()
    fades = audiopump.fades()[0]
    audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    frames = _frames(got)
    # Where the swap landed: the first frame that is not the old level.
    at = 0
    while at < len(frames) and frames[at] == 8000:
        at += 1
    want = _ramp(8000, BLOCK_FRAMES, False) + _ramp(-6000, BLOCK_FRAMES, True)
    seen = frames[at:at + len(want)]
    tail_ok = all(f == -6000 for f in frames[at + len(want):])
    good = seen == want and tail_ok
    return say("swap", good, "%s at frame %d, %d fade(s)" % (
        "old ramped out over one block, new ramped in over the next"
        if good else "NOT the two ramps -- the swap cut", at, fades))


def _fade_park(fault, hold_ms):
    """Hold a park for `hold_ms` while this thread drains like a speaker.
    Returns (frames heard, times the speaker found the ring dry, fades())."""
    source = _flat(8000)
    block = status()
    ring = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 8)
    piece = bytearray(BLOCK_FRAMES * CHANNELS * 2)
    audiopump.spawn(source, 1 << 30, block, ring=ring, loop=True)
    heard = bytearray()
    dry = [0]
    period = BLOCK_FRAMES * 1000000 // RATE

    def speaker():
        n = audiopump.drain(piece)
        if n < len(piece):
            dry[0] += 1
        heard.extend(piece[:n])
        _sleep_us(period)

    _sleep_us(20000)            # let the pump fill the ring, then play
    for _ in range(20):
        speaker()
    audiopump.park(fade=(fault != "cut"))
    for _ in range(hold_ms * 1000 // period):
        speaker()
    audiopump.unpark()
    for _ in range(30):
        speaker()
    stats = audiopump.fades()
    audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    return _frames(heard), dry[0], stats


def fade(fault):
    if sys.implementation.name == "cpython":
        return say("fade", True, "skipped here: the CPython twin has its own "
                   "test of the same ramps")
    ok = _fade_swap(fault)
    if not audiopump.threaded():
        return say("park", True, "skipped: a park with a deadline needs the "
                   "pump on a thread of its own") and ok
    frames, dry, stats = _fade_park(fault, 200)
    run = longest = 0
    for f in frames:
        run = run + 1 if f == 0 else 0
        longest = max(longest, run)
    start = 0
    while start < len(frames) and frames[start] == 8000:
        start += 1
    down = frames[start:start + BLOCK_FRAMES]
    after = start + BLOCK_FRAMES - 1
    while after < len(frames) and frames[after] == 0:
        after += 1
    up = frames[after:after + BLOCK_FRAMES]
    down_ok = down == _ramp(8000, BLOCK_FRAMES, False)
    up_ok = up == _ramp(8000, BLOCK_FRAMES, True)
    good = dry == 0 and down_ok and up_ok and longest * 1000 // RATE >= 100
    ok = say("park", good, "200 ms held: the speaker found the ring dry %d "
             "time(s); ramp down %s, %d ms of silence, ramp up %s; fades() %s"
             % (dry, "ok" if down_ok else "MISSING", longest * 1000 // RATE,
                "ok" if up_ok else "MISSING", stats)) and ok
    frames, dry, stats = _fade_park(fault, 5)
    clean = dry == 0 and all(f == 8000 for f in frames)
    ok = say("short", clean and stats[1] == 1,
             "5 ms held, inside the deadline: %s; clean holds %d" % (
                 "the same audio as no park at all" if clean else
                 "AUDIBLE", stats[1])) and ok
    return ok


# --- graph -----------------------------------------------------------------


class _Pair:
    """A graph whose left channel is one CONST and right channel another, with
    the pump pulling it into a ring this thread drains. Every block it puts out
    should hold one value per channel; the probe sets left to +v and right to
    -v together, so a block where right is not -left heard half a change."""

    def __init__(self, queue=0):
        kw = {"sample_rate": RATE, "frames": BLOCK_FRAMES,
              "channel_count": CHANNELS, "buffers": 4, "nodes": 4}
        if queue:
            kw["queue"] = queue
        g = audiograph.Graph(**kw)
        left, right = g.buffer(), g.buffer()
        self.left = g.add(audiograph.CONST, audiograph.ALWAYS, (), left)
        self.right = g.add(audiograph.CONST, audiograph.ALWAYS, (), right)
        g.add(audiograph.OUT, audiograph.ALWAYS, (left, right), None)
        g.set(self.left, 0, 1.0)
        g.set(self.right, 0, -1.0)
        self.g = g
        self.block = status()
        self.ring = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 16)
        self.out = bytearray(len(self.ring))
        self.got = bytearray()
        audiopump.spawn(g, 1 << 30, self.block, ring=self.ring)
        self.threaded = bool(audiopump.threaded())

    def pulled(self):
        return read(self.block)[BLOCKS_AT]

    def take(self, blocks=1):
        """Let the pump pull about `blocks` more and keep what it put out."""
        if not self.threaded:
            audiopump.service(blocks)
        n = audiopump.drain(self.out)
        self.got.extend(self.out[:n])

    def wait(self, blocks):
        want = self.pulled() + blocks
        spins = 0
        while self.pulled() < want and spins < 200000:
            self.take(1)
            spins += 1

    def stop(self):
        audiopump.stop()
        audiopump.join()
        audiopump.shutdown()
        n = audiopump.drain(self.out)
        self.got.extend(self.out[:n])
        stats = self.g.stats()
        self.g.deinit()
        return stats

    def blocks(self):
        """[(left values, right values)] per block, each a set."""
        samples = array("h", bytes(self.got))
        per = BLOCK_FRAMES * CHANNELS
        out = []
        for at in range(0, len(samples) - per + 1, per):
            out.append((set(samples[i] for i in range(at, at + per, 2)),
                        set(samples[i] for i in range(at + 1, at + per, 2))))
        return out


def _graph_set(pair, fault, v):
    g = pair.g
    if fault == "unqueued":
        g._set_now(pair.left, 0, v)
        g._set_now(pair.right, 0, -v)
        return
    g.hold()
    g.set(pair.left, 0, v)
    if fault == "split":
        # A commit that publishes half a batch, with the pump landing in
        # between: the shape a renderer that drained mid-batch would have.
        g.commit()
        pair.wait(1)
        g.hold()
    g.set(pair.right, 0, -v)
    g.commit()


def _graph_steps(fault):
    """Each step: sets under hold(), a block pulled while they are held (it
    must still play the old pair), then commit() and the block after it.
    Returns [(block pulled at commit, value)] and the pair."""
    pair = _Pair()
    pair.wait(2)
    marks = []
    for step in range(48):
        v = 2.0 + step
        g = pair.g
        if fault == "unqueued":
            g._set_now(pair.left, 0, v)
            g._set_now(pair.right, 0, -v)
        else:
            g.hold()
            g.set(pair.left, 0, v)
            if fault == "split":
                g.commit()
                pair.wait(1)
                g.hold()
            g.set(pair.right, 0, -v)
        # Held: the pump keeps playing the old pair through this block.
        held_at = pair.pulled()
        pair.wait(1)
        at = pair.pulled()
        if fault == "late":
            # A renderer that drains two blocks after the commit it was
            # published by: shown by committing that late, against the
            # bound of a commit made now.
            after = pair.pulled()
            pair.wait(2)
            g.commit()
        else:
            if fault != "unqueued":
                g.commit()
            # The pump may finish a block between reading the count and the
            # commit, so the bound is taken after it: a block counted then
            # was in flight, and the one after it must carry the change.
            after = pair.pulled()
        marks.append((held_at, at, after, v))
        pair.wait(2)
    pair.wait(4)                # the last batch drained before the stop
    return marks, pair


def _graph_race(fault, rounds=3000):
    """Where the pump has a thread: batches committed as fast as this thread
    can, while the pump pulls. Every block still holds one pair."""
    pair = _Pair()
    for round_ in range(rounds):
        _graph_set(pair, fault, 2.0 + (round_ % 500))
        if round_ % 8 == 7:
            pair.take()
    stats = pair.stop()
    return pair.blocks(), stats


def graph(fault):
    """An audiograph.Graph pulled by the pump, changed from this thread.

    set() lands on the next block the pump pulls, never inside one: one value
    per channel per block, both channels of a batch changing in the same
    block, nothing sounding while hold() is in force, and nothing later than
    the block after the one in flight at commit()."""
    ok = True
    marks, pair = _graph_steps(fault)
    stats = pair.stop()
    blocks = pair.blocks()
    torn = sum(1 for left, right in blocks
               if len(left) != 1 or len(right) != 1
               or next(iter(right)) != -next(iter(left)))
    # Where each value first sounds, as a block index into the stream.
    first = {}
    for index, (left, _right) in enumerate(blocks):
        if len(left) == 1:
            value = next(iter(left))
            if value not in first:
                first[value] = index
    early = late = missing = 0
    for _held_at, at, after, v in marks:
        where = first.get(int(v))
        if where is None:
            missing += 1
        elif where < at:
            early += 1                    # sounded while held
        elif where > after + 1:
            late += 1                     # later than the next block
    ok = say("pair", torn == 0 and len(blocks) > 0,
             "%d of %d blocks with more than one value on a channel, or "
             "left and right from different batches" % (torn, len(blocks))) \
        and ok
    ok = say("hold", early == 0 and missing == 0,
             "%d of %d batches sounded before commit(), %d never sounded"
             % (early, len(marks), missing)) and ok
    ok = say("when", late == 0,
             "%d of %d batches landed later than the block after commit()"
             % (late, len(marks))) and ok
    ok = say("queue", stats["pushed"] == stats["applied"]
             and stats["overflows"] == 0,
             "%d records queued, %d applied, %d overflows"
             % (stats["pushed"], stats["applied"], stats["overflows"])) and ok
    if audiopump.threaded():
        blocks, stats = _graph_race(fault)
        torn = sum(1 for left, right in blocks
                   if len(left) != 1 or len(right) != 1
                   or next(iter(right)) != -next(iter(left)))
        ok = say("race", torn == 0 and len(blocks) > 0,
                 "%d of %d blocks torn, 3000 batches committed while the "
                 "pump pulled; %d records, %d high water"
                 % (torn, len(blocks), stats["pushed"],
                    stats["high_water"])) and ok
    return ok


def table(fault):
    """table() while the pump plays the graph.

    A struck node's mode table and a decay node's burst table are copied, so
    an instrument may change them on every note: they must be taken under
    the pump lock, not refused. A delay's wow shape is borrowed, and stays
    refused. ``--fault refused`` sends the struck call to the delay instead,
    to show a refusal is seen."""
    g = audiograph.Graph(sample_rate=RATE, frames=BLOCK_FRAMES,
                         channel_count=CHANNELS, buffers=6, nodes=8)
    strike, ring, burst, echo = g.buffer(), g.buffer(), g.buffer(), g.buffer()
    hit = g.add(audiograph.CONST, audiograph.ALWAYS, (), strike)
    g.set(hit, 0, 1.0)
    struck = g.add(audiograph.STRUCK, audiograph.ALWAYS, (strike,), ring)
    g.set(struck, audiograph.STRUCK_FREQUENCY, 220.0)
    decay = g.add(audiograph.DECAY, audiograph.ALWAYS, (strike,), burst)
    delay = g.add(audiograph.FBDELAY, audiograph.ALWAYS, (ring,), echo, 64.0)
    g.add(audiograph.OUT, audiograph.ALWAYS, (echo, burst), None)
    block = status()
    ring_bytes = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 16)
    out = bytearray(len(ring_bytes))
    audiopump.spawn(g, 1 << 30, block, ring=ring_bytes)
    threaded = bool(audiopump.threaded())

    def run(blocks):
        want = read(block)[BLOCKS_AT] + blocks
        spins = 0
        while read(block)[BLOCKS_AT] < want and spins < 200000:
            if not threaded:
                audiopump.service(1)
            audiopump.drain(out)
            spins += 1

    run(4)
    errors = []
    for note in range(40):
        modes = ((1.0, 1.0 + note * 0.01, 0.5), (2.76, 0.4, 0.25))
        try:
            g.table(delay if fault == "refused" else struck, modes)
            g.table(decay, ((0.0, 1.0), (0.01 * (note % 4), 0.5)))
        except Exception as e:  # noqa: BLE001 -- what is raised is the finding
            errors.append(repr(e))
        run(1)
    shape = array("h", [0] * 64)
    try:
        g.table(delay, shape)
        wow = "taken"
    except RuntimeError:
        wow = "refused"
    pulled = read(block)[BLOCKS_AT]
    audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    g.deinit()
    ok = say("copied", not errors and pulled > 40,
             "40 notes re-tuned under the pump, %d pulled; %s"
             % (pulled, errors[0] if errors else "none refused"))
    if threaded:
        # With no driver the pump runs on this thread, between calls, so
        # nothing is ever rendering when table() is called.
        ok = say("borrowed", wow == "refused",
                 "a wow shape set while the pump plays was %s" % wow) and ok
    return ok


# --- tail ------------------------------------------------------------------


def _tail_capture(step, lie, run):
    """Arm the stub sink, let `run(block)` drive the pump, and return what the
    sink was given."""
    import _pumpsink
    got = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 120)
    _pumpsink.arm(got, step, lie)
    block = status()
    run(block)
    taken, writes = _pumpsink.taken()
    audiopump.shutdown()
    return got[:taken], writes


def _tail_service(block, until, limit=200000):
    for _ in range(limit):
        why = audiopump.service(1) & 3
        if until(why):
            return True
    return False


def tail(fault):
    """A sink that takes less than a block, in service mode: nothing lost.

    A board with no thread for its pump (the stm32 DAC) takes what fits in
    its ring and returns; the engine keeps the rest and offers it first on
    the next service(). Runs through `_pumpsink`, a test driver that
    takes 37 frames a write and keeps what it got: a one-shot RawSample
    forty blocks long, one block to the pump, which must arrive whole and in
    order and then end, with and without a pause inside the write; and a
    fading swap between two looped constants, whose ramps must arrive
    unbroken. ``--fault drop`` has the sink claim
    every byte while keeping only 37 frames, which is what a dropped tail
    sounds like, and must fail.
    """
    try:
        import _pumpsink  # noqa: F401
    except ImportError:
        return say("tail", True, "skipped: this build has no _pumpsink test driver")
    if audiopump.threaded():
        return say("tail", True, "skipped: the pump has a thread here, so no service mode")
    lie = fault == "drop"
    step = 37 * CHANNELS * 2
    source = tone()

    def one_shot(block):
        audiopump.spawn(audiocore.RawSample(source, sample_rate=RATE,
                                            channel_count=CHANNELS),
                        1 << 30, block, sink="stub")
        _tail_service(block, lambda why: why == 3)

    got, writes = _tail_capture(step, lie, one_shot)
    want = bytes(source)
    ok = say("tail: one-shot", bytes(got) == want,
             "%d of %d bytes, in order, in %d writes" % (len(got), len(want), writes)
             if bytes(got) == want else
             "%d of %d bytes, first difference at byte %d" % (
                 len(got), len(want),
                 next((i for i in range(min(len(got), len(want))) if got[i] != want[i]),
                      min(len(got), len(want)))))

    pause_state = []

    def paused_one_shot(block):
        audiopump.spawn(audiocore.RawSample(source, sample_rate=RATE,
                                            channel_count=CHANNELS),
                        1 << 30, block, sink="stub")
        audiopump.service(1)
        assert _pumpsink.taken() == (step, 1), "expected a partial first write"
        assert _pumpsink.park_in_write(0), "service pump did not park"
        assert audiopump.service(1) == 2, "service pump did not stay parked"
        assert _pumpsink.taken() == (step, 1), "write while parked"
        pause_state.append(_pumpsink.at_boundary())
        audiopump.unpark()
        why = audiopump.service(1) & 3
        pause_state.append(bool(read(block)[7]))
        assert why == 3 or _tail_service(block, lambda why: why == 3), "one-shot did not finish"

    if not lie:
        got, writes = _tail_capture(step, False, paused_one_shot)
        at_boundary, parked_after_resume = pause_state
        ok = say("tail: pause in write", bytes(got) == want and not at_boundary and not parked_after_resume,
                 "%d of %d bytes in %d writes, boundary while paused: %s, parked after resuming: %s" % (
                     len(got), len(want), writes, at_boundary, parked_after_resume)) and ok

    old, new = _flat(8000), _flat(-6000)
    swapped = [False]

    def fading_swap(block):
        audiopump.spawn(old, 1 << 30, block, sink="stub", loop=True)
        _tail_service(block, lambda why: _pumpsink_bytes() >= BLOCK_FRAMES * CHANNELS * 2 * 4)
        audiopump.retarget(new, loop=True, fade=True)
        swapped[0] = True
        _tail_service(block, lambda why: _pumpsink_bytes() >= BLOCK_FRAMES * CHANNELS * 2 * 40)
        audiopump.stop()
        audiopump.join()

    got, writes = _tail_capture(step, lie, fading_swap)
    frames = _frames(got)
    at = 0
    while at < len(frames) and frames[at] == 8000:
        at += 1
    want = _ramp(8000, BLOCK_FRAMES, False) + _ramp(-6000, BLOCK_FRAMES, True)
    seen = frames[at:at + len(want)]
    after = frames[at + len(want):]
    good = seen == want and len(after) > 0 and all(f == -6000 for f in after)
    return say("tail: fading swap", good,
               "old ramped out, new ramped in, %d frames after" % len(after) if good
               else "the ramps arrived broken at frame %d" % at) and ok


def _csink_run(sample, sink_args, timeout_ms=200, loop=False, spin=None,
               step=37 * CHANNELS * 2, lie=False):
    """Play *sample* into the stub's published C sink, in service mode.

    Returns (bytes the sink kept, the status words, service() calls made).
    `spin` bounds the run by time, in milliseconds, for a sink that never
    lets the pump finish.
    """
    import _pumpsink
    got = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 120)
    _pumpsink.arm(got, step, lie)
    block = status()
    audiopump.spawn(sample, 1 << 30, block,
                    sink=_pumpsink.c_sink(RATE, CHANNELS, *sink_args),
                    loop=loop, timeout_ms=timeout_ms)
    calls = 0
    start = _ticks_us()
    while calls < 200000:
        calls += 1
        if audiopump.service(1) & 3 == 3:
            break
        if spin is not None and _ticks_us() - start > spin * 1000:
            break
    words = struct.unpack("<%dQ" % audiopump.STATUS_WORDS, block)
    taken = _pumpsink.taken()[0]
    audiopump.shutdown()
    return bytes(got[:taken]), words, calls


def csink(fault):
    """A published C sink as the pump's output: audiopump.spawn(sink=<bytes>).

    What a USB speaker's stream hands over, played here through the test
    driver's stand-in. Four things a real one does. It takes less than a
    block at a time and nothing at all for a while, and the sample must
    still arrive whole and in order (``--fault drop`` has it claim bytes it
    did not keep). It closes mid-stream, and the pump must end with error 6
    instead of writing to it for ever (``--fault open`` never closes it). It
    never has room, and the pump must count a timeout and keep returning,
    having written nothing (``--fault roomy`` gives it room). With
    ``sink_room`` it starts no block until the sink has drained that far
    (``--fault eager`` leaves it out). ``sink_gain`` sets the level the
    samples reach it at (``--fault loud`` leaves it full). And a sink
    whose format is not the graph's is refused, leaving a pump that can
    still be spawned.
    """
    try:
        import _pumpsink
    except ImportError:
        return say("csink", True, "skipped: this build has no _pumpsink test driver")
    if not hasattr(_pumpsink, "c_sink"):
        return say("csink", True, "skipped: this _pumpsink has no C sink")
    if audiopump.threaded():
        return say("csink", True, "skipped: the pump has a thread here, so no service mode")
    source = tone()
    want = bytes(source)

    def raw(loop=False):
        return audiocore.RawSample(source, sample_rate=RATE, channel_count=CHANNELS)

    # Short writes, after 50 refusals.
    got, words, calls = _csink_run(raw(), (50,), lie=fault == "drop")
    whole = got == want and words[ERROR_AT] == 3
    ok = say("csink: short writes", whole,
             "%d of %d bytes, in order, in %d service calls" % (len(got), len(want), calls)
             if whole else
             "%d of %d bytes, error %d" % (len(got), len(want), words[ERROR_AT]))

    # Closed after ten blocks' worth: the loop ends, and says why.
    close_at = -1 if fault == "open" else BLOCK_FRAMES * CHANNELS * 2 * 10
    got, words, calls = _csink_run(raw(), (0, close_at), loop=True, spin=500,
                                   step=BLOCK_FRAMES * CHANNELS * 2)
    closed = words[ERROR_AT] == 6 and len(got) == close_at
    ok = say("csink: closed", closed,
             "ended with error 6 after %d bytes" % len(got) if closed else
             "error %d after %d bytes and %d service calls" % (
                 words[ERROR_AT], len(got), calls)) and ok

    # Never any room: counted, nothing written, and service() keeps returning.
    never = fault != "roomy"
    got, words, calls = _csink_run(raw(), (0, -1, never), timeout_ms=20,
                                   loop=True, spin=200)
    timeouts = words[14]
    starved = timeouts >= 2 and len(got) == 0 and calls > timeouts
    ok = say("csink: never room", starved,
             "%d timeouts in 200 ms, 0 bytes, %d service calls" % (timeouts, calls)
             if starved else
             "%d timeouts, %d bytes, %d service calls" % (timeouts, len(got), calls)) and ok

    # sink_room: no block starts until the sink reports that much room.
    import _pumpsink as stub
    held = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 120)
    stub.arm(held, len(held))
    block = status()
    room = len(held) - 4096
    audiopump.spawn(raw(), 1 << 30, block, sink=stub.c_sink(RATE, CHANNELS),
                    loop=True, sink_room=0 if fault == "eager" else room)
    stub.space_cut(8192)          # as if 8192 bytes were queued: too full
    for _ in range(50):
        audiopump.service(1)
    waited = stub.taken()[0]
    stub.space_cut(0)             # drained: one block may go
    audiopump.service(1)
    went = stub.taken()[0]
    audiopump.shutdown()
    paced = waited == 0 and went > 0
    ok = say("csink: sink_room", paced,
             "nothing written while the sink was too full, %d bytes once it drained" % went
             if paced else
             "%d bytes written while too full, %d after" % (waited, went)) and ok

    # sink_gain: half level halves every sample; full level leaves them be.
    flat = _flat(8000, BLOCK_FRAMES * 4)
    half = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 8)
    stub.arm(half, 148)
    audiopump.spawn(flat, 1 << 30, status(), sink=stub.c_sink(RATE, CHANNELS),
                    sink_gain=1.0 if fault == "loud" else 0.5)
    for _ in range(200):
        if audiopump.service(1) & 3 == 3:
            break
    taken = stub.taken()[0]
    audiopump.shutdown()
    frames = _frames(half[:taken])
    halved = taken == BLOCK_FRAMES * 4 * CHANNELS * 2 and all(f == 4000 for f in frames)
    ok = say("csink: sink_gain", halved,
             "%d frames, every one at half level" % len(frames) if halved else
             "%d bytes, first frame %s" % (taken, frames[:1])) and ok

    # Take half of the final block, then close before the next service.
    partial = _flat(8000)
    step = BLOCK_FRAMES * CHANNELS
    _pumpsink.arm(bytearray(step), step)
    block = status()
    audiopump.spawn(partial, 1, block, sink=_pumpsink.c_sink(RATE, CHANNELS), loop=False)
    try:
        first = audiopump.service(1) & 3
        _pumpsink.close_c_sink()
        done = audiopump.service(1) & 3
        taken, _ = _pumpsink.taken()
        error = read(block)[ERROR_AT]
    finally:
        audiopump.shutdown()
    ok = say("csink: closes during EOF", first == 1 and done == 3 and taken == step and error == 6,
             "%d bytes accepted, service %d then %d, error %d" % (taken, first, done, error)) and ok

    # The wrong format is refused, and the next spawn still works.
    got = bytearray(64)
    _pumpsink.arm(got, 4)
    refused = False
    try:
        audiopump.spawn(raw(), 1 << 30, status(),
                        sink=_pumpsink.c_sink(RATE // 2, CHANNELS))
    except ValueError:
        refused = True
    if not refused:
        audiopump.shutdown()
    again, words, calls = _csink_run(raw(), ())
    fine = refused and again == want
    return say("csink: wrong format", fine,
               "refused, and the next spawn played %d bytes" % len(again) if fine else
               "refused: %s; the next spawn played %d of %d bytes" % (
                   refused, len(again), len(want))) and ok


def switch(fault):
    """A sample changed under a kept tail: none of the old block follows it.

    In service mode a long one-shot is one block, and most of it is a tail
    waiting for the sink. Through `_pumpsink` at 37 frames a write: the
    one-shot plays a few blocks' worth, then (1) stop() and a new spawn, and
    (2) a plain retarget() to the new sample. The new sample is a constant
    the old one never reaches, so any old byte after the switch shows. The
    engine's planted fault is a tail that stop() and retarget() leave alone.
    """
    try:
        import _pumpsink  # noqa: F401
    except ImportError:
        return say("switch", True, "skipped: this build has no _pumpsink test driver")
    if audiopump.threaded():
        return say("switch", True, "skipped: the pump has a thread here, so no service mode")
    step = 37 * CHANNELS * 2
    early = BLOCK_FRAMES * CHANNELS * 2 * 3
    new = _flat(5000, BLOCK_FRAMES * 4)
    mark = [0]

    def first():
        return audiocore.RawSample(tone(), sample_rate=RATE, channel_count=CHANNELS)

    def stop_then_play(block):
        audiopump.spawn(first(), 1 << 30, block, sink="stub")
        _tail_service(block, lambda why: _pumpsink_bytes() >= early)
        audiopump.stop()
        audiopump.join()
        audiopump.shutdown()
        mark[0] = _pumpsink_bytes()
        audiopump.spawn(new, 1 << 30, block, sink="stub")
        _tail_service(block, lambda why: why == 3)

    def retarget_mid_tail(block):
        audiopump.spawn(first(), 1 << 30, block, sink="stub")
        _tail_service(block, lambda why: _pumpsink_bytes() >= early)
        mark[0] = _pumpsink_bytes()
        audiopump.retarget(new, loop=False)
        _tail_service(block, lambda why: why == 3)

    ok = True
    for name, run in (("switch: stop", stop_then_play), ("switch: retarget", retarget_mid_tail)):
        got, writes = _tail_capture(step, False, run)
        before = bytes(got[:mark[0]])
        after = _frames(got[mark[0]:])
        old = sum(1 for f in after if f != 5000)
        good = before == bytes(tone())[:mark[0]] and after and old == 0
        ok = say(name, good,
                 "%d old bytes before the switch, then %d frames of the new sample only"
                 % (mark[0], len(after)) if good else
                 "%d frames after the switch, %d of them the old sample's"
                 % (len(after), old)) and ok
    return ok


def retarget_eof(_fault):
    """Retarget during the sink write of a one-shot's final block."""
    try:
        import _pumpsink
    except ImportError:
        return say("retarget_eof", True, "skipped: this build has no _pumpsink test driver")

    old_level = 8000
    new_level = -6000

    def run(block):
        audiopump.spawn(_flat(old_level), 4, block, sink="stub", loop=False)
        _pumpsink.retarget_on_write(_flat(new_level))
        _tail_service(block, lambda why: why == 3, limit=4)

    ok = True
    block_bytes = BLOCK_FRAMES * CHANNELS * 2
    for step in (block_bytes, block_bytes // 2):
        got, writes = _tail_capture(step, False, run)
        want = bytes(array("h", [old_level] * (step // 2)
                           + [new_level] * (BLOCK_FRAMES * CHANNELS)))
        ok = say("retarget_eof", bytes(got) == want,
                 "%d-byte sink step, %d of %d bytes in %d writes, "
                 "%d frames from the new sample"
                 % (step, len(got), len(want), writes, _frames(got).count(new_level))) and ok
    return ok


def fade_retarget_eof(fault):
    """Fade out a one-shot's final block, then fade in its replacement."""
    old_level, new_level = 8000, -6000

    ended = False

    def run(block, sink=None, ring=None):
        nonlocal ended
        audiopump.spawn(_flat(old_level), 4, block, sink=sink, ring=ring, loop=False)
        audiopump.retarget(_flat(new_level), loop=False, fade=True)
        ended = _tail_service(block, lambda why: why == 3 and fault != "no-end", limit=6)

    ramps = _ramp(old_level, BLOCK_FRAMES, False) + _ramp(new_level, BLOCK_FRAMES, True)
    want = bytes(array("h", [frame for frame in ramps for _ in range(CHANNELS)]))

    def check(got, path):
        new_frames = sum(frame < 0 for frame in _frames(got))
        return say("fade_retarget_eof", bytes(got) == want and ended,
                   "%s, %d of %d bytes, %d frames from the new sample, ended=%s"
                   % (path, len(got), len(want), new_frames, ended))

    if sys.implementation.name == "cpython":
        got = bytearray(len(want) * 2)
        try:
            run(status(), ring=bytearray(len(got)))
            return check(got[:audiopump.drain(got)], "ring")
        finally:
            audiopump.shutdown()

    try:
        import _pumpsink  # noqa: F401
    except ImportError:
        return say("fade_retarget_eof", True, "skipped: this build has no _pumpsink test driver")

    ok = True
    block_bytes = BLOCK_FRAMES * CHANNELS * 2
    for step in (block_bytes, block_bytes // 2):
        got, writes = _tail_capture(step, False, lambda block: run(block, sink="stub"))
        ok = check(got, "%d-byte sink step, %d writes" % (step, writes)) and ok
    return ok


def zero_write(fault):
    """Retry a refused sink write without adding the block to any output twice."""
    try:
        import _pumpsink
    except ImportError:
        return say("zero_write", True, "skipped: needs the service-mode test sink")
    size = 64 * CHANNELS * 2
    ring = bytearray(2 * size)
    capture = bytearray(2 * size)
    tap = audiopump.Tap(frames=128, channel_count=CHANNELS)
    audiopump.tap(tap)
    try:
        _pumpsink.arm(capture, size)
        sink = _pumpsink.c_sink(RATE, CHANNELS, 2)
        audiopump.spawn(_flat(8000, 64), 8, status(), ring=ring, sink=sink)
        audiopump.service(1)
        assert _pumpsink.taken() == (0, 1), "first write was not refused"
        if fault != "noretry":
            assert _tail_service(None, lambda why: why == 3, limit=4)
        out = bytearray(2 * size)
        drained = audiopump.drain(out)
        want = struct.pack("<h", 8000) * (64 * CHANNELS)
        ring_ok = drained == size and out[:drained] == want
        tapped = tap.readinto(out)
        tap_ok = tapped == size and out[:tapped] == want
        frames = audiopump.now()
        written, _ = _pumpsink.taken()
        good = ring_ok and tap_ok and frames == 64 and written == size and capture[:size] == want
        return say("zero_write", good, "ring %d bytes, tap %d bytes, clock %d frames, sink %d bytes"
                   % (drained, tapped, frames, written))
    finally:
        audiopump.stop()
        audiopump.shutdown()
        audiopump.tap(None)


def converted_retarget(_fault):
    """Reserve output bytes for a converted tail after a plain retarget."""
    try:
        import _pumpsink
    except ImportError:
        return say("converted_retarget", True, "skipped: needs the converting C driver")
    old = audiocore.RawSample(bytearray(64), sample_rate=RATE)
    new = audiocore.RawSample(bytearray(128), sample_rate=RATE)
    _pumpsink.spawn_u8_mono(old, status(), bytearray(512))
    try:
        initial = _pumpsink.max_block()
        audiopump.retarget(new)
        audiopump.service(1)
        new_size = _pumpsink.max_block()
        return say("converted_retarget", initial == 256 and new_size == 512,
                   "reserved %d and %d output bytes" % (initial, new_size))
    finally:
        audiopump.stop()
        audiopump.shutdown()


def ring_capacity(fault):
    """Reject a tail that cannot fit in the entire service ring."""
    if audiopump.threaded():
        return say("ring_capacity", True, "skipped: needs service mode")
    small = 64
    size = small * CHANNELS * 2
    ring = bytearray(size)
    big = _flat(-6000, small + (0 if fault == "fits" else 1))
    good = True
    for kind in ("spawn", "retarget", "fade retarget"):
        try:
            if kind != "spawn":
                audiopump.spawn(_flat(8000, small), 8, status(), ring=ring, loop=True)
            try:
                if kind == "spawn":
                    audiopump.spawn(big, 8, status(), ring=ring)
                else:
                    audiopump.retarget(big, fade=kind == "fade retarget")
            except ValueError as exc:
                refused = "block too large for service ring" in str(exc)
            else:
                refused = False
            still_plays = True
            if kind != "spawn" and refused:
                out = bytearray(size)
                audiopump.service(1)
                still_plays = audiopump.drain(out) == size and _frames(out) == [8000] * small
            good = say("ring_capacity", refused and still_plays,
                       "%s refused: %s, current tail intact: %s" % (kind, refused, still_plays)) and good
        finally:
            audiopump.stop()
            audiopump.shutdown()
    return good


def retarget_room(_fault):
    """Retarget onto larger blocks when the ring has room for a smaller one."""
    if audiopump.threaded():
        return say("retarget_room", True, "skipped: the pump has a thread here, so no service mode")
    small, large = 64, BLOCK_FRAMES
    small_bytes, large_bytes = small * CHANNELS * 2, large * CHANNELS * 2
    ring = bytearray(large_bytes * 2)
    out = bytearray(len(ring))
    block = status()
    audiopump.spawn(_flat(8000, small), 1 << 30, block, ring=ring, loop=True)
    drained = new_frames = 0
    try:
        # Fill the ring with the small tail, then take a little out: room for
        # the small block, not for one of the new tail's.
        audiopump.service(0)
        drained += audiopump.drain(memoryview(out)[:small_bytes * 2])
        room = len(ring) - (read(block)[1] - drained)
        audiopump.retarget(_flat(-6000, large), loop=True)
        for _ in range(8):
            audiopump.service(1)
            got = audiopump.drain(out)
            drained += got
            new_frames += _frames(memoryview(out)[:got]).count(-6000)
        pulled = read(block)[1]
        dropped = struct.unpack_from("<Q", block, 10 * 8)[0]
    finally:
        audiopump.stop()
        audiopump.shutdown()
    # A pump that never pulls again drops nothing, so ask for the new tail too.
    good = (small_bytes <= room < large_bytes and dropped == 0
            and drained == pulled and new_frames >= large)
    return say("retarget_room", good,
               "%d bytes of room for a %d-byte block, %d blocks dropped, "
               "%d of %d bytes pulled reached the ring, %d frames of the new tail"
               % (room, large_bytes, dropped, drained, pulled, new_frames))


def fade_retarget_null(fault):
    """Fade in a replacement when the one-shot ends with no final block."""
    try:
        import _pumpsink
    except ImportError:
        return say("fade_retarget_null", True, "skipped: this build has no _pumpsink test driver")
    if audiopump.threaded():
        return say("fade_retarget_null", True, "skipped: the pump has a thread here, so no service mode")
    old_level, new_level = 8000, -6000

    ended = False

    def run(block):
        nonlocal ended
        # Ending says DONE with no block on the pull after the old sample's
        # last one, the way audiopump.Decode ends a file.
        audiopump.spawn(_pumpsink.Ending(_flat(old_level)), 1 << 30, block,
                        sink="stub", loop=False)
        audiopump.service(1)
        audiopump.retarget(_flat(new_level), loop=False, fade=True)
        ended = _tail_service(block, lambda why: why == 3 and fault != "no-end", limit=6)

    frames = [old_level] * BLOCK_FRAMES + _ramp(new_level, BLOCK_FRAMES, True)
    want = bytes(array("h", [frame for frame in frames for _ in range(CHANNELS)]))
    ok = True
    block_bytes = BLOCK_FRAMES * CHANNELS * 2
    for step in (block_bytes, block_bytes // 2):
        got, writes = _tail_capture(step, False, run)
        new_frames = sum(frame < 0 for frame in _frames(got))
        ok = say("fade_retarget_null", bytes(got) == want and ended,
                 "%d-byte sink step, %d of %d bytes in %d writes, "
                 "%d frames from the new sample, ended=%s"
                 % (step, len(got), len(want), writes, new_frames, ended)) and ok
    return ok


def service_limit(fault):
    """Finish a looping tail's last short write and keep reporting its sink."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("service_limit", True, "skipped: no _pumpsink test driver")
    if audiopump.threaded():
        return say("service_limit", True, "skipped: the pump has a thread here")

    want = bytes(array("h", [8000] * (BLOCK_FRAMES * CHANNELS)))
    step = len(want) // 2
    capture = bytearray(len(want))
    block = status()
    sink.arm(capture, step, fault == "drop")
    audiopump.spawn(_flat(8000), 1, block, sink="stub", loop=True)
    try:
        first = audiopump.service(1) & 3
        done = audiopump.service(1) & 3
        taken, writes = sink.taken()
        pulls = read(block)[BLOCKS_AT]
        reported = status_word(block, SINK_BYTES_AT)
    finally:
        audiopump.shutdown()
    ok = say("service_limit: looping remainder",
             first == 1 and done == 3 and taken == len(want) and capture == want
             and pulls == 1 and reported == taken,
             "service %d then %d, %d of %d bytes in %d writes, %d pulls"
             % (first, done, taken, len(want), writes, pulls))

    capture = bytearray(len(want))
    block = status()
    sink.arm(capture, step)
    sink.delay_write(2, 20)
    audiopump.spawn(_flat(8000), 1, block, sink="stub", loop=True, timeout_ms=4)
    try:
        first = audiopump.service(1) & 3
        start = status_word(block, SINK_US_AT)
        still_full = audiopump.service(1) & 3
        retry_us = status_word(block, SINK_US_AT) - start
        timeouts = status_word(block, SINK_TIMEOUTS_AT)
        partial = status_word(block, SINK_BYTES_AT)
        done = audiopump.service(1) & 3
        taken, writes = sink.taken()
    finally:
        audiopump.shutdown()
    ok = say("service_limit: port sink retry",
             first == 1 and still_full == 1 and done == 3 and retry_us >= 4000
             and timeouts == 1 and partial == step and taken == len(want)
             and writes == 3 and capture == want,
             "service %d then %d then %d, retry %d us, timeouts %d, %d of %d bytes in %d writes"
             % (first, still_full, done, retry_us, timeouts, taken, len(want), writes)) and ok

    capture = bytearray(step)
    block = status()
    sink.arm(capture, step)
    audiopump.spawn(_flat(8000), 1, block, sink=sink.c_sink(RATE, CHANNELS),
                    loop=True, timeout_ms=1)
    try:
        first = audiopump.service(1) & 3
        _sleep_us(3000)
        still_full = audiopump.service(1) & 3
        timeouts = status_word(block, SINK_TIMEOUTS_AT)
        sink.close_c_sink()
        done = audiopump.service(1) & 3
        taken, writes = sink.taken()
        error = read(block)[ERROR_AT]
    finally:
        audiopump.shutdown()
    ok = say("service_limit: sink still full",
             first == 1 and still_full == 1 and timeouts == 1,
             "service %d then %d, sink timeouts %d" % (first, still_full, timeouts)) and ok
    return say("service_limit: sink closes", done == 3 and error == 6 and taken == step,
               "service %d, error %d, %d bytes in %d writes"
               % (done, error, taken, writes)) and ok


def fade_retarget_limit(_fault):
    """Finish a partial one-shot block when the pull limit is already spent."""
    try:
        import _pumpsink
    except ImportError:
        return say("fade_retarget_limit", True, "skipped: this build has no _pumpsink test driver")
    if audiopump.threaded():
        return say("fade_retarget_limit", True, "skipped: the pump has a thread here")

    ok = True
    for before in (False, True):
        ramp = _ramp(8000, BLOCK_FRAMES, False) if before else [8000] * BLOCK_FRAMES
        want = bytes(array("h", [frame for frame in ramp for _ in range(CHANNELS)]))
        capture = bytearray(len(want) * 2)
        step = len(want) // 2
        block = status()
        _pumpsink.arm(capture, step)
        audiopump.spawn(_flat(8000), 1, block, sink="stub", loop=False)
        try:
            replacement = _flat(-6000)
            if not before:
                first = audiopump.service(1) & 3
            # A rejected fade needs no scratch, even with the heap locked.
            if not before and micropython is not None and hasattr(micropython, "heap_lock"):
                micropython.heap_lock()
                try:
                    outcome = _fade_outcome(replacement)
                except MemoryError as err:
                    outcome = err
                finally:
                    micropython.heap_unlock()
            else:
                outcome = _fade_outcome(replacement)
            rooted = _pumpsink.next_root()
            if before:
                first = audiopump.service(1) & 3
            done = _tail_service(block, lambda why: why == 3, limit=4)
            ended_root = _pumpsink.next_root()
            taken, writes = _pumpsink.taken()
            error = read(block)[ERROR_AT]
        finally:
            audiopump.shutdown()
        if before:
            accepted = outcome is False and rooted
        else:
            accepted = isinstance(outcome, RuntimeError) and not rooted
        ok = say("fade_retarget_limit", first == 1 and done and accepted and not ended_root
                 and error == 3 and capture[:taken] == want,
                 "before final pull=%s, retarget %r, root at return=%s, at end=%s, "
                 "%d of %d bytes in %d writes, error %d"
                 % (before, outcome, rooted, ended_root, taken, len(want), writes, error)) and ok
    return ok


# --- park --------------------------------------------------------------------


def _park_timed_out(fade, fault):
    """park(0) on a playing pump, then 200 ms of a speaker draining the
    ring. Returns (what park returned, bytes heard, bytes a speaker wanted,
    the PARKED status word at the end)."""
    block = status()
    ring = bytearray(BLOCK_FRAMES * CHANNELS * 2 * 8)
    piece = bytearray(BLOCK_FRAMES * CHANNELS * 2)
    audiopump.spawn(_flat(8000), 1 << 30, block, ring=ring, loop=True)
    period = BLOCK_FRAMES * 1000000 // RATE
    _sleep_us(20000)            # let the pump fill the ring, then play
    for _ in range(10):
        audiopump.drain(piece)
        _sleep_us(period)
    got = audiopump.park(0, fade=fade)
    if got:
        audiopump.unpark()      # it landed after all: nothing left to wait out
    elif fault == "kept":
        audiopump.park(fade=fade)
    heard = wanted = 0
    for _ in range(200000 // period):
        heard += audiopump.drain(piece)
        wanted += len(piece)
        _sleep_us(period)
    parked = struct.unpack_from("<Q", block, 7 * 8)[0]
    audiopump.unpark()
    audiopump.stop()
    audiopump.join()
    audiopump.shutdown()
    return got, heard, wanted, parked


def park(fault):
    if not audiopump.threaded():
        return say("park", True, "skipped: the pump has no thread here, so a park cannot time out")
    ok = True
    for name, fade in (("park", False), ("park: fading", True)):
        got, heard, wanted, parked = _park_timed_out(fade, fault)
        good = heard * 4 >= wanted * 3 and not parked
        ok = say(name, good, "park(0) returned %s, then %d of %d bytes and %s" % (
            got, heard, wanted, "not parked" if not parked else "PARKED")) and ok
    return ok


def park_control(fault):
    """Stop during pacing and upgrade parks that the pump already acknowledged."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("park_control", True, "skipped: needs the threaded test sink")
    import time

    def wait_for(condition, timeout_ms=1000):
        start = time.ticks_ms()
        while not condition():
            if time.ticks_diff(time.ticks_ms(), start) >= timeout_ms:
                return False
            _sleep_us(1000)
        return True

    sink.enable_thread()
    size = BLOCK_FRAMES * CHANNELS * 2
    frames = RATE * 2
    ring = bytearray(frames * CHANNELS * 2)
    audiopump.spawn(_flat(8000, frames), 8, status(), ring=ring, pace=True, loop=True)
    try:
        assert wait_for(lambda: audiopump.now() == frames), "paced block never reached the ring"
        _sleep_us(30000)
        audiopump.stop()
        stopped = audiopump.join(250)
        ok = say("pace_stop", stopped, "joined within 250 ms: %s" % stopped)
    finally:
        audiopump.stop()
        audiopump.shutdown()

    # An acknowledged park must survive a short fade request, even when
    # trying to pull another block would stall and the ring is full.
    ring = bytearray(4 * size)
    ledger = status()
    audiopump.spawn(_flat(8000), 100, ledger, ring=ring, loop=True)
    try:
        assert wait_for(lambda: read(ledger)[BLOCKS_AT] == 4)
        assert audiopump.park(300000)
        sink.delay_pull(150)
        upgraded = audiopump.park(1000, fade=True)
        if fault == "resume_park":
            audiopump.unpark()
        still_parked = sink.at_boundary()
        assert audiopump.drain(bytearray(len(ring))) == len(ring)
        advanced = wait_for(lambda: read(ledger)[BLOCKS_AT] > 4, timeout_ms=300)
        pulled = read(ledger)[BLOCKS_AT]
        ok = say("boundary_to_fade", upgraded and still_parked and not advanced,
                 "1 ms request returned %s, boundary held: %s, blocks: 4 -> %d"
                 % (upgraded, still_parked, pulled)) and ok
    finally:
        sink.delay_pull(0)
        audiopump.stop()
        audiopump.shutdown()

    # Both conversion buffers hold the same 12 KiB output block. Neither
    # scratch size should affect an already acknowledged boundary park.
    frames = 3072
    source = audiocore.RawSample(bytearray(frames), sample_rate=RATE)
    for scratch_size in (12288, 24576):
        ledger = status()
        sink.spawn_u8_mono(source, ledger, bytearray(scratch_size), True)
        try:
            assert audiopump.park(500000)
            before = read(ledger)[BLOCKS_AT]
            upgraded = audiopump.park(500000, fade=True)
            if fault == "resume_converted":
                audiopump.unpark()
            advanced = wait_for(lambda: read(ledger)[BLOCKS_AT] > before, timeout_ms=200)
            pulled = read(ledger)[BLOCKS_AT]
            ok = say("boundary_to_fade_converted", upgraded and not advanced,
                     "%d output bytes, %d scratch bytes, blocks: %d -> %d"
                     % (sink.max_block(), scratch_size, before, pulled)) and ok
        finally:
            audiopump.stop()
            audiopump.shutdown()

    # Compare the two blocks byte for byte. The first fills the ring, so
    # the boundary park is guaranteed to land before the last pull.
    ring = bytearray(size)
    piece = bytearray(size)
    ledger = status()
    audiopump.spawn(_flat(8000), 2, ledger, ring=ring, loop=True)
    try:
        assert wait_for(lambda: read(ledger)[BLOCKS_AT] == 1)
        assert audiopump.park(300000)
        upgraded = audiopump.park(300000, fade=True)
        pulled = read(ledger)[BLOCKS_AT]
        assert audiopump.drain(piece) == size
        first = bytes(piece)
        if fault == "drop_last":
            audiopump.stop()
        audiopump.unpark()
        joined = audiopump.join(500)
        last = audiopump.drain(piece)
        ok = say("boundary_to_fade_last", upgraded and pulled == 1
                 and joined and last == size and first == piece,
                 "blocks while parked: %d, final bytes: %d of %d, joined: %s"
                 % (pulled, last, size, joined)) and ok
    finally:
        audiopump.stop()
        audiopump.shutdown()

    # A direct fade can hold the final pull, even when the source ends
    # there too. Check the exact ramp and exercise both ways out of the park.
    frames = BLOCK_FRAMES
    size_mono = frames * 2
    source = audiocore.RawSample(array("h", [8000] * frames), sample_rate=RATE)
    for loop in (True, False):
        capture = bytearray(2 * size_mono)
        sink.arm(capture, len(capture))
        sink.delay_write(1, 80)
        audiopump.spawn(source, 2, status(), sink="stub", loop=True)
        try:
            assert wait_for(lambda: sink.taken()[1] > 0)
            if not loop:
                audiopump.retarget(source, loop=False)
            parked = audiopump.park(300000, fade=True)
            heard = wait_for(lambda: sink.taken()[0] == len(capture))
            ramp = list(array("h", bytes(capture[size_mono:]))) == _ramp(8000, frames, False)
            if loop:
                audiopump.stop()
            else:
                audiopump.unpark()
            joined = audiopump.join(250)
            ok = say("fade_last", parked and heard and ramp and joined,
                     "loop: %s, final ramp: %s, sink bytes: %d of %d, joined: %s"
                     % (loop, ramp, sink.taken()[0], len(capture), joined)) and ok
        finally:
            audiopump.stop()
            audiopump.shutdown()

    # A block larger than the fade scratch (16 KiB) cannot be held there.
    # Upgrading an acknowledged pause with a full ring must leave the graph
    # parked. This thread cannot drain the ring until park() returns.
    frames = 8192 + BLOCK_FRAMES
    ring = bytearray(frames * CHANNELS * 2)
    audiopump.spawn(_flat(8000, frames), 8, status(), ring=ring, loop=True)
    try:
        assert wait_for(lambda: audiopump.now() == frames)
        assert audiopump.park(300000)
        upgraded = audiopump.park(30000, fade=True)
        piece = bytearray(len(ring))
        assert audiopump.drain(piece) == len(ring)
        first = bytes(piece)
        advanced = wait_for(lambda: audiopump.now() > frames, timeout_ms=50)
        audiopump.unpark()
        resumed = wait_for(lambda: audiopump.now() == 2 * frames)
        intact = resumed and audiopump.drain(piece) == len(ring) and first == piece
        ok = say("boundary_to_fade_large", upgraded and not advanced and intact,
                 "%d-byte block, upgrade acknowledged: %s, advanced while parked: %s, "
                 "intact after unpark: %s" % (len(ring), upgraded, advanced, intact)) and ok
    finally:
        audiopump.stop()
        audiopump.shutdown()

    # Finish the in-flight block before acknowledging a boundary park.
    block = RATE // 10
    capture = bytearray(block * 2 * 2)
    sink.arm(capture, len(capture))
    sample = audiocore.RawSample(array("h", [8000] * block), sample_rate=RATE)
    audiopump.spawn(sample, 8, status(), sink="stub", loop=True)
    try:
        assert wait_for(lambda: sink.taken()[1] > 0)
        assert sink.park_in_write(300000) and not sink.at_boundary()
        upgraded = audiopump.park(500000)
        got = sink.taken()[0]
        good = upgraded and sink.at_boundary() and got == block * 2
        return say("write_to_boundary", good, "upgrade acknowledged: %s after %d of %d bytes"
                   % (upgraded, got, block * 2)) and ok
    finally:
        audiopump.stop()
        audiopump.shutdown()


def _pumpsink_bytes():
    import _pumpsink
    return _pumpsink.taken()[0]


def _wait_thread(predicate):
    import time
    start = time.ticks_ms()
    while not predicate():
        if time.ticks_diff(time.ticks_ms(), start) >= 1000:
            raise RuntimeError("pump did not reach the probe's boundary")


def _park_final_pull(sink, withdraw):
    # The pump waits at entry until park publishes its request and wakes it.
    # To withdraw the request, hold the pump again after the pull until
    # park times out, before the pump can acknowledge it.
    _wait_thread(sink.at_pull)
    sink.release_pull_on_wake(1 if withdraw else 0)
    parked = audiopump.park(20000 if withdraw else 300000, fade=True)
    if withdraw:
        _wait_thread(sink.at_pull)
        sink.hold_pull(0)
    return parked


def held_final(fault):
    """Finish an already written fade and report a closed sink on a held one."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("held_final", True, "skipped: needs the threaded test sink")
    sink.enable_thread()

    frames = 4097
    ring = bytearray(frames * CHANNELS * 2)
    block = status()
    sink.hold_pull(-1)
    try:
        audiopump.spawn(_flat(8000, frames), 1, block, ring=ring, loop=True)
        parked = _park_final_pull(sink, True)
        joined = audiopump.join(250)
        waits = struct.unpack_from("<Q", block, RING_WAITS_AT * 8)[0]
        piece = bytearray(len(ring))
        taken = audiopump.drain(piece)
        intact = taken == len(ring) and _frames(piece) == _ramp(8000, frames, False)
        ok = say("held_final_ring", not parked and joined and waits == 0 and intact,
                 "joined before drain within 250 ms: %s, ring waits: %d, %d of %d bytes, ramp: %s"
                 % (joined, waits, taken, len(ring), intact))
    finally:
        sink.release_pull_on_wake(-1)
        sink.hold_pull(0)
        audiopump.stop()
        audiopump.shutdown()

    for withdraw in (False, True):
        size = BLOCK_FRAMES * CHANNELS * 2
        sink.arm(bytearray(size), size)
        close_at = -1 if fault == "open_last" else 0
        output = sink.c_sink(RATE, CHANNELS, 0, close_at)
        block = status()
        sink.hold_pull(-1)
        try:
            audiopump.spawn(_flat(8000), 1, block, sink=output, loop=True)
            parked = _park_final_pull(sink, withdraw)
            _wait_thread(lambda: sink.taken()[1] > 0)
            if not withdraw:
                audiopump.unpark()
            joined = audiopump.join(250)
            error = read(block)[ERROR_AT]
            taken, writes = sink.taken()
            good = parked == (not withdraw) and joined and error == 6 and taken == 0
            ok = say("held_final_sink", good,
                     "park acknowledged: %s, joined: %s, error: %d, %d bytes in %d writes"
                     % (parked, joined, error, taken, writes)) and ok
        finally:
            sink.release_pull_on_wake(-1)
            sink.hold_pull(0)
            audiopump.stop()
            audiopump.shutdown()
    return ok


def _fade_outcome(sample):
    try:
        return audiopump.retarget(sample, loop=False, fade=True, timeout_us=1500000)
    except RuntimeError as err:
        return err


def threaded_fade_root(_fault):
    """Release a fading retarget refused while waiting for the pump to end."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("threaded_fade_root", True, "skipped: this build has no _pumpsink test driver")
    sink.enable_thread()
    block = status()
    ring = bytearray(BLOCK_FRAMES * CHANNELS * 4)
    sink.hold_pull(1, True)
    try:
        audiopump.spawn(_flat(8000), 1, block, ring=ring, loop=False)
        _wait_thread(sink.at_pull)
        outcome = _fade_outcome(_flat(-6000))
        rooted = sink.next_root()
        assert audiopump.join(2000)
    finally:
        sink.hold_pull(0)
        audiopump.shutdown()
    error = read(block)[ERROR_AT]
    return say("threaded_fade_root", isinstance(outcome, RuntimeError) and not rooted and error == 3,
               "retarget %r, pending root=%s, error %d" % (outcome, rooted, error))


def threaded_hard_end(_fault):
    """A terminal pull refuses plain and fading replacements."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("threaded_hard_end", True, "skipped: this build has no _pumpsink test driver")
    sink.enable_thread()
    ok = True
    for expected in (0, 1, 5):
        old = _flat(8000)
        if expected:
            old = sink.Ending(old, expected)
        block = status()
        ring = bytearray(BLOCK_FRAMES * CHANNELS * 8)
        sink.hold_pull(2 if expected else 1)
        sink.hold_end(True)
        try:
            audiopump.spawn(old, 4 if expected else 1, block, ring=ring, loop=not expected)
            _wait_thread(sink.at_pull)
            try:
                audiopump.retarget(_flat(-6000))
                plain_refused = False
            except RuntimeError:
                plain_refused = True
            sink.hold_pull(0)
            _wait_thread(sink.end_held)
            fade = _fade_outcome(_flat(-6000))
            error = read(block)[ERROR_AT]
            ok = say("threaded_hard_end",
                     plain_refused and isinstance(fade, RuntimeError) and error == expected,
                     "expected error %d, got %d, plain refused=%s, fade=%r"
                     % (expected, error, plain_refused, fade)) and ok
        finally:
            sink.hold_pull(0)
            sink.hold_end(False)
            audiopump.shutdown()
    return ok


def threaded_fade_limit(_fault):
    """A fade queued before the final pull fades out and refuses its replacement."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("threaded_fade_limit", True, "skipped: this build has no _pumpsink test driver")
    sink.enable_thread()
    ok = True
    for loop in (True, False):
        block = status()
        ring = bytearray(BLOCK_FRAMES * CHANNELS * 4)
        sink.hold_pull(-1, True)
        try:
            audiopump.spawn(_flat(8000), 1, block, ring=ring, loop=loop)
            _wait_thread(sink.at_pull)
            fade = _fade_outcome(_flat(-6000))
            rooted = sink.next_root()
            _wait_thread(lambda: not read(block)[RUNNING_AT])
            got = bytearray(len(ring))
            taken = audiopump.drain(got)
            error = read(block)[ERROR_AT]
            ramp = _ramp(8000, BLOCK_FRAMES, False)
            expected = bytes(array("h", [frame for frame in ramp for _ in range(CHANNELS)]))
            ok = say("threaded_fade_limit",
                     isinstance(fade, RuntimeError) and not rooted and got[:taken] == expected
                     and error == (0 if loop else 3),
                     "loop=%s, retarget %r, pending root=%s, error %d, %d of %d bytes"
                     % (loop, fade, rooted, error, taken, len(expected))) and ok
        finally:
            sink.hold_pull(0)
            audiopump.shutdown()
    return ok


def threaded_fade_release(_fault):
    """Release a queued replacement when the early caller cannot wait."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("threaded_fade_release", True, "skipped: no _pumpsink test driver")
    sink.enable_thread()
    ok = True
    for early in ("timeout", "park", "ring"):
        block = status()
        ring = bytearray(BLOCK_FRAMES * CHANNELS * 2)
        sink.hold_end(True)
        if early == "timeout":
            sink.hold_pull(-1)
        try:
            audiopump.spawn(_flat(8000), 1 if early == "timeout" else 2, block,
                            ring=ring, loop=True)
            if early == "timeout":
                _wait_thread(sink.at_pull)
            else:
                _wait_thread(lambda: status_word(block, RING_WAITS_AT) > 0)
                if early == "park":
                    assert audiopump.park()
            outcome = audiopump.retarget(_flat(-6000), fade=True,
                                        timeout_us=0 if early == "timeout" else 1000000)
            rooted = sink.next_root()
            sink.hold_pull(0)
            if early == "park":
                audiopump.unpark()
            got = bytearray(len(ring))
            if early != "timeout":
                assert audiopump.drain(got) == len(ring)
            _wait_thread(sink.end_held)
            ended_root = sink.next_root()
            taken = audiopump.drain(got)
            ramp = _ramp(8000, BLOCK_FRAMES, False)
            expected = bytes(array("h", [frame for frame in ramp for _ in range(CHANNELS)]))
            ok = say("threaded_fade_release", outcome is False and rooted and not ended_root
                     and got[:taken] == expected,
                     "%s, retarget %r, root at return=%s, at end=%s, %d of %d bytes"
                     % (early, outcome, rooted, ended_root, taken, len(expected))) and ok
        finally:
            sink.hold_pull(0)
            sink.hold_end(False)
            audiopump.shutdown()
    return ok


def threaded_retarget_loop(_fault):
    """A newer fade replaces both the plain retarget's sample and loop flag."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("threaded_retarget_loop", True, "skipped: this build has no _pumpsink test driver")
    sink.enable_thread()
    ok = True
    step = BLOCK_FRAMES * CHANNELS * 2
    for looping in (True, False):
        block = status()
        ring = bytearray(step * 4)
        sink.hold_pull(-1)
        try:
            audiopump.spawn(_flat(8000), 4, block, ring=ring, loop=looping)
            _wait_thread(sink.at_pull)
            # The first fade makes the pump take the swap path after its
            # next pull. Replace that request while the old block is out.
            assert audiopump.retarget(_flat(4000), fade=True, timeout_us=0) is False
            sink.hold_pull(1)
            _wait_thread(sink.at_pull)
            audiopump.retarget(_flat(2000), loop=True)
            assert audiopump.retarget(_flat(-6000), loop=False, fade=True, timeout_us=0) is False
            sink.hold_pull(0)
            _wait_thread(lambda: not read(block)[RUNNING_AT])
            heard = bytearray(len(ring))
            taken = audiopump.drain(heard)
            words = read(block)
        finally:
            sink.hold_pull(0)
            audiopump.shutdown()
        ramps = _ramp(8000, BLOCK_FRAMES, False) + _ramp(-6000, BLOCK_FRAMES, True)
        want = bytes(array("h", [frame for frame in ramps for _ in range(CHANNELS)]))
        ok = say("threaded_retarget_loop", heard[:taken] == want and words[ERROR_AT] == 3,
                 "old loop=%s, pulled %d blocks, captured %d of %d bytes, error %d"
                 % (looping, words[BLOCKS_AT], taken, len(want), words[ERROR_AT])) and ok
    return ok


def threaded_retarget_eof(fault):
    """Retarget just before a one-shot decides whether to end."""
    try:
        import _pumpsink as sink
    except ImportError:
        return say("threaded_retarget_eof", True, "skipped: this build has no _pumpsink test driver")
    sink.enable_thread()
    ok = True
    step = BLOCK_FRAMES * CHANNELS * 2
    for empty, fade in ((False, True), (True, False), (True, True)):
        old = _flat(8000)
        block = status()
        ring = bytearray(step * 4)
        sink.hold_pull(2 if empty else 1)
        sink.hold_end(True)
        try:
            audiopump.spawn(sink.Ending(old) if empty else old, 2 if empty else 4,
                            block, ring=ring, loop=False)
            _wait_thread(sink.at_pull)
            if fault == "late-end":
                sink.hold_pull(0)
                _wait_thread(sink.end_held)
            refused = False
            try:
                audiopump.retarget(_flat(-6000), loop=False, fade=fade, timeout_us=0)
            except RuntimeError:
                refused = True
            sink.hold_pull(0)
            _wait_thread(sink.end_held)
            # Once the end has been decided, a new fade must raise even
            # though the thread is still inside its final status update.
            late = _fade_outcome(_flat(4000))
            got = bytearray(len(ring))
            taken = audiopump.drain(got)
            error = read(block)[ERROR_AT]
        finally:
            sink.hold_pull(0)
            sink.hold_end(False)
            audiopump.shutdown()
        incoming = _ramp(-6000, BLOCK_FRAMES, True) if fade else [-6000] * BLOCK_FRAMES
        frames = [8000] * BLOCK_FRAMES + incoming
        want = bytes(array("h", [frame for frame in frames for _ in range(CHANNELS)]))
        ok = say("threaded_retarget_eof",
                 not refused and got[:taken] == want and isinstance(late, RuntimeError) and error == 3,
                 "empty=%s, fade=%s, early refused=%s, late=%r, %d of %d bytes, error %d"
                 % (empty, fade, refused, late, taken, len(want), error)) and ok

    # The same late fade at a bare empty end has no earlier swap to settle.
    block = status()
    ring = bytearray(step * 2)
    sink.hold_end(True)
    try:
        audiopump.spawn(sink.Ending(_flat(8000)), 4, block, ring=ring, loop=False)
        _wait_thread(sink.end_held)
        late = _fade_outcome(_flat(-6000))
        got = bytearray(len(ring))
        taken = audiopump.drain(got)
        error = read(block)[ERROR_AT]
    finally:
        sink.hold_end(False)
        audiopump.shutdown()
    return say("threaded_retarget_eof", isinstance(late, RuntimeError) and taken == step and error == 3,
               "late fade after an empty end %r, %d bytes, error %d" % (late, taken, error)) and ok


CASES = (("identity", identity), ("alloc", alloc), ("storm", storm),
         ("driver", driver), ("unpumpable", unpumpable), ("swap", swap),
         ("writes", writes), ("reads", reads), ("tear", tear), ("fade", fade),
         ("graph", graph), ("table", table), ("tail", tail),
         ("switch", switch), ("retarget_eof", retarget_eof),
         ("fade_retarget_eof", fade_retarget_eof),
         ("retarget_room", retarget_room), ("zero_write", zero_write),
         ("converted_retarget", converted_retarget), ("ring_capacity", ring_capacity),
         ("fade_retarget_null", fade_retarget_null),
         ("fade_retarget_limit", fade_retarget_limit), ("service_limit", service_limit),
         ("csink", csink), ("hotmem", hotmem),
         ("park", park), ("park_control", park_control), ("held_final", held_final),
         ("threaded_fade_root", threaded_fade_root),
         ("threaded_hard_end", threaded_hard_end), ("threaded_fade_limit", threaded_fade_limit),
         ("threaded_fade_release", threaded_fade_release),
         ("threaded_retarget_loop", threaded_retarget_loop),
         ("threaded_retarget_eof", threaded_retarget_eof))


def main():
    args = sys.argv[1:]
    fault = None
    if "--fault" in args:
        index = args.index("--fault")
        fault = args[index + 1]
        del args[index:index + 2]
    wanted = args or [name for name, _run in CASES]

    print("audiodsp: the pump's own gates    fault: %s" % fault)
    ok = True
    for name, run in CASES:
        if name not in wanted:
            continue
        print(" %s" % name)
        ok = run(fault) and ok
    print("VERDICT:", "kept" if ok else "BROKEN")
    return 0 if ok else 1


sys.exit(main())
