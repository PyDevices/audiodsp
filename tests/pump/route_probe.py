# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""The three things around the pump: its ring, its queue, its tap -- and
the port that must fault instead of recursing.

    <interpreter> tests/pump/route_probe.py [case ...] [--fault WHICH]

Cases: ``ring``, ``granular``, ``underrun``, ``overrun``, ``events``,
``tap``, ``port`` (all by default).
Faults: ``flip`` (ring), ``drop`` (underrun, overrun and events),
``short`` (tap), ``latch`` (port). Each must make this exit non-zero.

Everything here is measured on bytes, not on a description of bytes: the
ring case compares what came out of the sink against what went in, the tap
case compares the tap's window against the tail of the same sink file, and
the events case renders the same scheduled bar twice and compares the C's
own FNV-1a digest.

Written for the build ``clean-build.yml`` makes, and run on CPython too; it
needs no platform driver. One planted fault is native-only: ``deep_loop
--fault deeper`` proves audiocore's pull-depth cap, and CPython has no such
cap -- a ring there is caught when Python's own recursion limit is reached.
"""

import os
import struct
import sys
from array import array

import audiocore
import audiomixer
import audiovoices
import audiopump
import audioutility
import synthio

RATE = 48000
CHANNELS = 2
BLOCK_FRAMES = 256
BLOCK_BYTES = BLOCK_FRAMES * CHANNELS * 2

TMP = os.getenv("PUMP_PROBE_TMP")
if TMP is None:
    try:
        import tempfile
        TMP = tempfile.gettempdir()
    except ImportError:      # MicroPython
        TMP = "/tmp"

#: ``audiopump.fault()``'s code for a graph that leads back into itself.
FAULT_LOOP = 5

#: Blocks the looped pull is given. The source is four blocks long and the
#: mixer hands out one block at a time, so the loop is traversed well inside
#: this and the pull stops the moment it is.
LOOP_BLOCKS = 40


def status():
    return bytearray(audiopump.STATUS_BYTES)


def words(block):
    return struct.unpack_from("<%dQ" % audiopump.STATUS_WORDS, block, 0)


def say(name, ok, detail):
    print("  %-9s %-4s %s" % (name, "ok" if ok else "FAIL", detail))
    return ok


def tone(frames=BLOCK_FRAMES * 4, step=97):
    data = array("h", bytes(2 * frames * CHANNELS))
    for index in range(frames):
        value = ((index * step) % 4096) - 2048
        for channel in range(CHANNELS):
            data[index * CHANNELS + channel] = value
    return data


def sample(step=97, frames=BLOCK_FRAMES * 4):
    return audiocore.RawSample(tone(frames=frames, step=step),
                               sample_rate=RATE, channel_count=CHANNELS)


def mixer_on(source):
    mixer = audiomixer.Mixer(voice_count=1, sample_rate=RATE,
                             channel_count=CHANNELS, bits_per_sample=16,
                             samples_signed=True, buffer_size=2 * BLOCK_BYTES)
    mixer.voice[0].level = 1.0
    mixer.play(source, voice=0, loop=True)
    return mixer


def pull(tail, blocks, sink=None):
    block = status()
    if sink is None:
        audiopump.pull(tail, blocks, block)
    else:
        audiopump.pull(tail, blocks, block, sink)
    return words(block)


# --- the ring --------------------------------------------------------------


def pattern_bytes(blocks):
    """Bytes that do not repeat inside the run.

    `(index * 7 + 11) & 0xFF` looks fine and has a period of 256, which is
    a whole number of blocks -- so a comparison that lost half its window
    still matched the other half, and `--fault short` read as green. The
    high byte of the index breaks the period.
    """
    data = bytearray()
    for index in range(blocks * BLOCK_BYTES):
        data.append(((index * 7 + 11) ^ (index >> 8)) & 0xFF)
    return data


def digest(data):
    """FNV-1a 64, the same hash the pump keeps in its status block."""
    value = 0xCBF29CE484222325
    for byte in data:
        value = ((value ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return value


def ring(fault):
    """What the interpreter pushes in is what the pump pulls out.

    The ring is how a stream with no audiosample behind it -- a decoder, a
    network feed, a file the pump may not touch -- reaches the pump. The
    comparison is against a hash of the bytes that went in, computed here
    in Python, against the hash the C kept of every byte it pulled. No file
    sink: that belongs to the platform driver, and this has to hold on a
    build that has none.
    """
    blocks = 6
    queue = audiopump.Ring(sample_rate=RATE, channel_count=CHANNELS,
                           frames=BLOCK_FRAMES, capacity=blocks + 2)
    pattern = pattern_bytes(blocks)
    wrote = queue.write(memoryview(pattern))
    if fault == "flip":
        pattern[99] ^= 0x01

    got = pull(queue, blocks)
    want = digest(pattern[:wrote])
    same = got[2] == want and wrote == len(pattern) and got[1] == wrote
    return say("ring", same,
               "%d bytes in, %d out, digest %016x / %016x"
               % (wrote, got[1], want, got[2]))


def ring_granularity(fault):
    """A partial frame is refused outright rather than half-written."""
    queue = audiopump.Ring(sample_rate=RATE, channel_count=CHANNELS,
                           frames=BLOCK_FRAMES, capacity=4)
    refused = [n for n in (1, 2, 3) if queue.write(bytes(n)) != 0]
    took = queue.write(bytes(7))          # 7 bytes -> one whole 4-byte frame
    return say("granular", not refused and took == 4,
               "sub-frame writes accepted: %s; a 7-byte write took %d"
               % (refused or "none", took))


def ring_underrun(fault):
    """A producer that falls behind costs whole blocks of silence, counted,
    and loses nothing it had already written.

    A stream from a network arrives late in lumps. The ring holds a block
    and a half, the pump asks for three: the first block is the stream, the
    next two are silence and two underruns, and the half block is still in
    the ring. Topped up, it comes out next, in order.
    """
    queue = audiopump.Ring(sample_rate=RATE, channel_count=CHANNELS,
                           frames=BLOCK_FRAMES, capacity=4)
    pattern = pattern_bytes(2)
    half = BLOCK_BYTES + BLOCK_BYTES // 2
    queue.write(memoryview(pattern)[:half])

    first = pull(queue, 3)
    want_first = digest(bytes(pattern[:BLOCK_BYTES]) + bytes(2 * BLOCK_BYTES))
    held = queue.level()
    counts = queue.stats()

    if fault == "drop":
        queue.clear()                 # what a ring that discards would do
    queue.write(memoryview(pattern)[half:])
    pull(queue, 1)
    after = queue.stats()

    ok = say("underrun", first[2] == want_first and counts[3] == 2
             and counts[2] == 2 * BLOCK_BYTES,
             "3 blocks from 1.5 queued: digest %016x / %016x, %d underruns,"
             " %d bytes of silence" % (first[2], want_first, counts[3],
                                       counts[2]))
    return say("held", held == BLOCK_BYTES // 2
               and after[7] == digest(pattern) and after[1] == len(pattern),
               "%d bytes held through the gap; %d of %d out, digest %016x /"
               " %016x" % (held, after[1], len(pattern), after[7],
                           digest(pattern))) and ok


def ring_overrun(fault):
    """A write that does not fit is short, says so, and is counted.

    A producer that keeps the remainder and offers it again loses nothing:
    six blocks pushed through a ring two blocks deep, one pull between
    writes, arrive whole and in order. The overruns are counted, and no
    write ever blocks. ``--fault drop`` is the producer that believes every
    write took everything.
    """
    queue = audiopump.Ring(sample_rate=RATE, channel_count=CHANNELS,
                           frames=BLOCK_FRAMES, capacity=2)
    pattern = pattern_bytes(6)
    view = memoryview(pattern)
    pos = 0
    short = 0
    rounds = 0
    while pos < len(pattern) and rounds < 64:
        rounds += 1
        took = queue.write(view[pos:pos + 3 * BLOCK_BYTES // 2])
        if took < min(3 * BLOCK_BYTES // 2, len(pattern) - pos):
            short += 1
        pos += 3 * BLOCK_BYTES // 2 if fault == "drop" else took
        pull(queue, 1)
    while queue.level() >= BLOCK_BYTES:
        pull(queue, 1)
    stats = queue.stats()
    want = digest(pattern)
    return say("overrun", stats[7] == want and stats[1] == len(pattern)
               and short > 0 and stats[4] == short,
               "%d short writes, %d overruns counted; %d of %d bytes out,"
               " digest %016x / %016x" % (short, stats[4], stats[1],
                                         len(pattern), stats[7], want))


# --- the queue -------------------------------------------------------------


def events(fault):
    """A scheduled bar is the same audio every time it is played.

    The queue exists so the groove stops depending on when Python gets round
    to it. The proof is that two runs of the same schedule, rendered on this
    thread with nothing else happening, give the same digest -- and that the
    queue says it applied everything it took.
    """
    digests = []
    counts = []
    for run in range(2):
        synth = synthio.Synthesizer(sample_rate=RATE, channel_count=CHANNELS)
        queue = audiopump.Events(capacity=64)
        audiopump.events(queue)
        envelope = synthio.Envelope(attack_time=0.005, decay_time=0.05,
                                    release_time=0.1, attack_level=0.9,
                                    sustain_level=0.5)
        notes = [synthio.Note(frequency=freq, envelope=envelope)
                 for freq in (220.0, 277.18, 329.63, 440.0)]
        for index, note in enumerate(notes):
            if fault == "drop" and run == 1 and index == 2:
                continue                   # one note never scheduled
            queue.at(index * 4096 + 512, audiopump.PRESS, synth, note)
            queue.at(index * 4096 + 3000, audiopump.RELEASE, synth, note)
        block = status()
        audiopump.pull(synth, 80, block)
        audiopump.events(None)
        digests.append(words(block)[2])
        counts.append(queue.stats())
    same = digests[0] == digests[1]
    applied = counts[0][1]
    return say("events", same and applied > 0 and counts[0][4] == 0,
               "digest %016x / %016x, %d applied, %d late, %d dropped"
               % (digests[0], digests[1], applied, counts[0][2], counts[0][4]))


# --- the tap ---------------------------------------------------------------


def tap(fault):
    """What the tap reads is what actually went out.

    A meter, a scope or a recorder must not be in the audio path to see the
    audio. The tap is a lossy ring the pump writes every block into; this
    fills the graph from a ring whose contents are known byte for byte, so
    the tap's window can be held against the tail of exactly those bytes.
    """
    blocks = 8
    window_blocks = 4
    queue = audiopump.Ring(sample_rate=RATE, channel_count=CHANNELS,
                           frames=BLOCK_FRAMES, capacity=blocks + 2)
    pattern = pattern_bytes(blocks)
    wrote = queue.write(memoryview(pattern))

    probe = audiopump.Tap(frames=window_blocks * BLOCK_FRAMES)
    audiopump.tap(probe)
    pull(queue, blocks)
    audiopump.tap(None)

    window = bytearray(window_blocks * BLOCK_BYTES)
    got = probe.readinto(window)
    if fault == "short":
        got = got // 2
    tail = bytes(pattern[wrote - got:]) if got else b""
    same = got > 0 and bytes(window[:got]) == tail
    ok = say("tap", same,
             "%d bytes of tap against the last %d of %d pulled: %s"
             % (got, len(tail), wrote, "same" if same else "DIFFERENT"))

    # audiodsp#120. Nothing is going out now, and a second read must say so
    # rather than hand back the same window again. It used to answer with
    # history for ever, which read as "still playing" to anything that asked.
    stale = probe.readinto(window)
    if fault == "stale":
        # What it used to do: hand the same window back. The row must then
        # fail, which is what shows the row is reading the fix and not just
        # agreeing with itself.
        stale = len(window)
    ok = say("tap stale", stale == 0,
             "a second read with nothing pulled in between returned %d bytes"
             % (stale,)) and ok

    # And the control: pull again and the tap is live again, so the mark is
    # not a latch that switches a tap off after one read.
    queue.write(memoryview(pattern_bytes(2)))
    audiopump.tap(probe)
    pull(queue, 2)
    audiopump.tap(None)
    again = probe.readinto(window)
    ok = say("tap live", again > 0,
             "after two more blocks the tap read %d bytes" % (again,)) and ok
    return ok


# --- the port --------------------------------------------------------------


def port(fault):
    """A port pulled while already inside itself must fault, not recurse.

    The mistake reads like an improvement -- ``self._output =
    Wrap(self._output)`` on something that is already a port -- and what it
    builds is a graph that leads back through itself. Pulling it recurses:
    on a desktop a stack overflow and a core dump, on a board the pump
    thread never returning and the audio stopping dead with nothing printed.
    Every node in the ring is native, so no Python guard can see it.

    Both doors into the guard are checked, told apart by when they fire.
    A ring of ports faults on block 0 -- the pull walks into it. A looping
    mixer voice faults blocks later, because it rewinds its source before it
    asks for it, and that rewind is ``reset_buffer``: a port that guards
    only ``get_buffer`` still recurses there, and the C says so at the top
    of ``audioroute_port_reset_buffer``.
    """
    blocks = 120
    bare = mixer_on(sample())
    plain = audioutility.Port(mixer_on(sample()))
    bare_words = pull(bare, blocks)
    plain_words = pull(plain, blocks)
    transparent = bare_words[2] == plain_words[2]

    # Two loops, told apart by WHEN they fault rather than by the code they
    # set, which is the same for either. Reaching the end of this at all is
    # half the check: unguarded, either one is a stack overflow here and a
    # pump thread that never returns on a board.
    #
    # The source also has to RUN OUT inside the pull window, or the loop is
    # never traversed and the guard never has anything to catch -- a
    # RawSample hands back its whole buffer in one call, and a longer one
    # let the first draft of this read as green.
    doors = {}

    # A ring of ports and nothing else: the first pull walks straight into
    # it, before a block of audio exists.
    audiopump.lock_reset()
    first = audioutility.Port(sample())
    second = audioutility.Port(sample())
    first.play(second)
    second.play(first)
    got = pull(first, LOOP_BLOCKS)
    doors["pull"] = (got[24], got[0], got[5])

    # The rewind. `mixer.play()` primes the voice while the port's source is
    # still the RawSample, so four blocks of audio come out before the voice
    # needs more -- and a LOOPING voice rewinds its source before it asks
    # for it, which is reset_buffer, not get_buffer. That is the one a guard
    # on the pull alone leaves in place.
    audiopump.lock_reset()
    looped = audioutility.Port(sample())
    mixer = audiomixer.Mixer(voice_count=1, sample_rate=RATE,
                             channel_count=CHANNELS, bits_per_sample=16,
                             samples_signed=True,
                             buffer_size=2 * BLOCK_BYTES)
    mixer.voice[0].level = 1.0
    mixer.play(looped, voice=0, loop=True)
    looped.play(mixer)                     # the loop closes here
    got = pull(looped, LOOP_BLOCKS)
    doors["rewind"] = (got[24], got[0], got[5])

    faulted = all(code == FAULT_LOOP and err != 0
                  for code, _at, err in doors.values())
    # The rewind must fire AFTER the primed blocks and the pull on the
    # first one. Same-block faults for both would mean one construction was
    # standing in for the other and the other was never tried.
    distinct = doors["pull"][1] == 0 < doors["rewind"][1]

    # The flag is not a latch: take the loop out and the port works again.
    audiopump.lock_reset()
    if fault != "latch":
        looped.play(mixer_on(sample()))
    again = pull(looped, blocks)
    recovered = (again[0] == blocks and again[5] == 0
                 and again[2] == plain_words[2])

    ok = transparent and faulted and distinct and recovered
    return say("port", ok,
               "transparent=%s fault=%d at block %d (the pull) / "
               "fault=%d at block %d (a rewind) recovered=%s"
               % (transparent, doors["pull"][0], doors["pull"][1],
                  doors["rewind"][0], doors["rewind"][1], recovered))


def deep_loop(fault):
    """audiodsp#110. A ring entered at a node that is NOT the Port.

    `audioutility.Port` has carried its own re-entrancy flag since it was
    written, so the `port` case above -- which pulls the Port -- always
    faulted. Pulling the **Mixer** of a Mixer -> Port -> Mixer ring did not:
    it recursed until the C stack ran out, a core dump on a desktop and a
    board that never came back. A Component that wraps its own output builds
    exactly that ring.

    The guard is a depth counter in audiocore's funnel, which every node in
    the palette pulls its source through, so it covers the thirty node types
    without a flag in each.

    Two rows, and the second is why the first means anything: a ring must
    fault, and a legitimately DEEP chain must not. A guard that simply
    faulted every time would pass the first row for the wrong reason.

    `--fault deeper` builds the second chain PAST the cap -- 40 Ports against
    AUDIOSAMPLE_MAX_PULL_DEPTH's 32 -- and still asserts it comes back clean.
    That must fail, and failing is what proves the cap is a real number
    rather than one the guard never reaches.
    """
    audiopump.lock_reset()

    # The ring, entered at the Mixer. mixer -> port -> mixer.
    port = audioutility.Port(sample())
    mixer = mixer_on(port)
    port.play(mixer)
    got = pull(mixer, LOOP_BLOCKS)
    rang = got[24] == FAULT_LOOP and got[5] != 0
    ok = say("deep loop", rang,
             "a Mixer -> Port -> Mixer ring pulled AT THE MIXER: fault=%d "
             "err=%d at block %d" % (got[24], got[5], got[0]))

    # The control: a chain deeper than anything real, with no ring in it.
    # AUDIOSAMPLE_MAX_PULL_DEPTH is 32, so 20 nodes leaves an honest graph
    # room -- which is the claim. 40 is past it, and the fault run asserts
    # the same clean result there so that the cap has to be reachable.
    #
    # The numbers are not arbitrary and the first attempt got them wrong: at
    # a cap of 64 the fault chain of 80 segfaulted before the guard fired,
    # because the C stack ran out first. That is the measurement the cap is
    # set from.
    audiopump.lock_reset()
    stages = 40 if fault == "deeper" else 20
    chain = sample()
    for _stage in range(stages):
        chain = audioutility.Port(chain)
    got = pull(chain, 4)
    # No LOOP fault and at least one block out. Not "four blocks and err 0":
    # a RawSample hands back its whole buffer in one call, so a chain over one
    # is DONE after a block and that is the source's shape, not the guard's.
    clean = got[24] != FAULT_LOOP and got[0] > 0
    ok = say("deep chain", clean,
             "%d Ports with no ring in them: fault=%d err=%d blocks=%d"
             % (stages, got[24], got[5], got[0])) and ok
    return ok


def excitation(strike_at, frames=BLOCK_FRAMES * 16):
    """Two clicks: one at the head and one at `strike_at`.

    A modal bank is a filter, not a generator -- it rings what is fed INTO
    it. Feeding silence and setting gains produces nothing at all, which is
    what the first version of this case measured. So the first click arrives
    while the gains are still zero (the bank must stay silent) and the second
    arrives with the strike (it must ring).
    """
    values = array("h", bytes(frames * CHANNELS * 2))
    for at in (0, strike_at):
        for channel in range(CHANNELS):
            values[at * CHANNELS + channel] = 20000
    return audiocore.RawSample(values, sample_rate=RATE,
                               channel_count=CHANNELS)


def _tap_peak(probe, window):
    """Peak magnitude in the tap's window, -1 if it had nothing new."""
    got = probe.readinto(window)
    if got == 0:
        return -1
    peak = 0
    for at in range(0, got, 2):
        value = window[at] | (window[at + 1] << 8)
        if value >= 32768:
            value -= 65536
        peak = max(peak, abs(value))
    return peak


def strike(fault):
    """audiocomponents#94. A strike on a modal bank can be held to a frame.

    A strike there is a retune of a node that is already running -- writing
    the mode gains injects the energy the moment the excitation arrives -- so
    it is a C state change and not a press, and no queue could hold it back
    until it had a frame of its own. `acoustickit` is `schedulable=False` for
    that reason and no other.

    Three claims, in the order they matter:

      same    two runs of one schedule render the same bytes, which is what
              "scheduled" has to mean at all;
      late    the bank is SILENT through a click that arrives before the
              strike's frame, and rings on the one that arrives with it;
      choke   a scheduled CHOKE empties a bank that is ringing out, which is
              what a closing hi-hat does to the open one.

    `--fault early` moves the strike to frame 0, so the first click rings
    too and the "silent before" row fails. Without it the determinism row
    would pass on a bank that struck immediately and prove nothing about
    when.
    """
    modes = 4
    table = array("f")
    for partial in range(modes):
        table.extend((220.0 * (partial + 1), 0.45, 0.35))

    # The excitation is fixed; only WHEN the strike is scheduled moves. Under
    # --fault early the strike lands at frame 0, so the first click rings and
    # the "before" window stops being silent -- which is the row failing. Tie
    # the clicks to `at` instead and the two coincide at 0, the window before
    # them is empty, and the row passes for want of anything to measure.
    click_at = 4 * BLOCK_FRAMES
    at = 0 if fault == "early" else click_at

    def fresh():
        node = audiovoices.Bank(modes=modes, sample_rate=RATE,
                               channel_count=CHANNELS, mix=1.0, gain=1.0)
        node.set_modes([(220.0 * (p + 1), 0.45, 0.0) for p in range(modes)])
        node.play(excitation(click_at))
        return node

    digests = []
    for _run in range(2):
        bank = fresh()
        queue = audiopump.Events(capacity=8)
        audiopump.events(queue)
        queue.at(at, audiopump.STRIKE, bank, table)
        block = status()
        audiopump.pull(bank, 12, block)
        audiopump.events(None)
        digests.append(words(block)[2])
    ok = say("strike", digests[0] == digests[1],
             "two runs of one schedule: %016x / %016x"
             % (digests[0], digests[1]))

    # One pull, one window spanning the strike: `audiopump.pull()` restarts
    # the frame clock, so two pulls would put the strike's frame in both of
    # them and measure nothing.
    blocks = 8
    bank = fresh()
    queue = audiopump.Events(capacity=8)
    audiopump.events(queue)
    queue.at(at, audiopump.STRIKE, bank, table)
    probe = audiopump.Tap(frames=blocks * BLOCK_FRAMES)
    audiopump.tap(probe)
    audiopump.pull(bank, blocks, status())
    window = bytearray(blocks * BLOCK_BYTES)
    got = probe.readinto(window)
    audiopump.tap(None)
    audiopump.events(None)

    half = (click_at // BLOCK_FRAMES) * BLOCK_BYTES
    before = max((abs(struct.unpack_from("<h", window, i)[0])
                  for i in range(0, min(half, got), 2)), default=0)
    after = max((abs(struct.unpack_from("<h", window, i)[0])
                 for i in range(half, got, 2)), default=0)
    ok = say("strike late", got > 0 and before == 0 and after > 0,
             "peak over the %d block(s) before its frame=%d, over the %d "
             "after=%d" % (half // BLOCK_BYTES, before,
                           (got - half) // BLOCK_BYTES, after)) and ok

    # The choke. Strike at once, let it ring out with nothing more feeding
    # it, then empty it.
    bank = audiovoices.Bank(modes=modes, sample_rate=RATE,
                           channel_count=CHANNELS, mix=1.0, gain=1.0)
    bank.set_modes([(220.0 * (p + 1), 2.0, 0.35) for p in range(modes)])
    bank.play(excitation(0))
    probe = audiopump.Tap(frames=2 * BLOCK_FRAMES)
    audiopump.tap(probe)
    queue = audiopump.Events(capacity=8)
    audiopump.events(queue)
    audiopump.pull(bank, 4, status())
    ringing = _tap_peak(probe, window)
    queue.at(0, audiopump.CHOKE, bank)
    audiopump.pull(bank, 4, status())
    silenced = _tap_peak(probe, window)
    audiopump.tap(None)
    audiopump.events(None)
    ok = say("strike choke", ringing > 0 and silenced == 0,
             "ringing peak=%d, after a scheduled CHOKE=%d"
             % (ringing, silenced)) and ok
    return ok
def refused(fault):
    """audiodsp#127, and audiocomponents#96. A SCHEDULED press that finds no
    free channel is counted, not lost.

    The live path was never the whole story: `audiopump_apply_press` throws
    away what `synthio_span_change_note` returns, so a press applied from the
    queue with every channel held left no trace at all. An 8-step gate over
    8-note chords lost 488 presses on juno106 and 1976 on solina before
    anything could say so.

    One counter answers for both paths, because both come through
    `change_note`. This schedules more presses than there are channels,
    without releasing any, and reads `synth.refused`.

    `--fault deaf` asserts the counter stays at zero, which must fail.
    """
    synth = audiovoices.Synthesizer(sample_rate=RATE, channel_count=CHANNELS)
    ceiling = synth.max_polyphony
    over = 9
    queue = audiopump.Events(capacity=ceiling + over + 4)
    audiopump.events(queue)
    notes = [audiovoices.Note(frequency=110.0 + step)
             for step in range(ceiling + over)]
    notes[0] = synthio.Note(frequency=110.0)
    for index, note in enumerate(notes):
        # All at frame 0 and never released, so the last `over` of them
        # arrive at a synthesizer with every channel held.
        queue.at(0, audiopump.PRESS, synth, note)
    audiopump.pull(synth, 4, status())
    stats = queue.stats()
    pressed = synth.pressed
    assert len(pressed) == ceiling and all(n is held for n, held in zip(notes, pressed))
    queue.at(0, audiopump.RELEASE, synth, notes[1])
    audiopump.pull(synth, 1, status())
    assert notes[1] not in synth.pressed and notes[0] in synth.pressed
    audiopump.events(None)

    counted = 0 if fault == "deaf" else synth.refused
    # The queue applied every event: a refused press is an event that landed
    # perfectly and had nowhere to put its note, which is a different number
    # from the queue's own `refused`.
    applied = stats[1]
    return say("refused", counted == over and applied == len(notes),
               "%d scheduled presses into %d channels: synth.refused=%d "
               "(want %d), queue applied %d of %d"
               % (len(notes), ceiling, counted, over, applied, len(notes)))


CASES = (("ring", ring), ("granular", ring_granularity),
         ("underrun", ring_underrun), ("overrun", ring_overrun),
         ("events", events), ("tap", tap), ("port", port),
         ("deep_loop", deep_loop), ("refused", refused),
         ("strike", strike))


def main():
    args = sys.argv[1:]
    fault = None
    if "--fault" in args:
        index = args.index("--fault")
        fault = args[index + 1]
        del args[index:index + 2]
    wanted = args or [name for name, _run in CASES]

    print("audiodsp: the ring, the queue, the tap and the port   fault: %s"
          % fault)
    ok = True
    for name, run in CASES:
        if name not in wanted:
            continue
        ok = run(fault) and ok
    print("VERDICT:", "kept" if ok else "BROKEN")
    return 0 if ok else 1


sys.exit(main())
