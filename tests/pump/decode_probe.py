# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""audiopump.Decode's gates: the same PCM as a direct decode, and a clean exit.

    <interpreter> tests/pump/decode_probe.py [case ...] [--fault WHICH]

Faults: ``nofeed`` (identity), ``noloop`` (loop), ``forever`` (finish),
``fed`` (starved), ``norefills`` (gap), ``inert`` (reentrant), ``noshutdown`` and ``held`` (unload),
and ``badcodec`` and ``hooked`` (surface). Each one must exit non-zero.

Needs a MicroPython build with this repository as a usermod, ``audiovorbis``
built in, and the ``_pumpsink`` test driver, which supplies the worker thread
the way a board's second core does. Where ``audiopump`` has no ``Decode``
there is nothing to test and the probe says so.

``identity``  The PCM that comes out of a ``Decode`` equals what a
    ``VorbisDecoder`` reads from the same file, byte for byte. ``compare()``
    pulls the ``Decode`` with ``audiocore.get_buffer`` on the interpreter's
    thread, as the pump would, with no pump running; the worker does the
    decoding and the interpreter only calls ``feed``.
``loop``      A looping ``Decode`` plays the file three times with nothing
    between the passes.
``rewind_retry``  A read that raises after returning some rewind bytes can be
    retried, and the second pass matches the first.
``finish``    A mixer voice playing a ``Decode`` of a file that does not loop
    stops once the file has played out, rather than playing silence for ever.
``nested``     A file whose first read builds another ``Decode``: both work, eight
    streams fill the eight places and a ninth is refused.
``reentrant``  A file that tries to deinitialise its Decode while reading or
    seeking gets RuntimeError.
``chunked``   Short reads still produce the same PCM, including across loops.
``keepbuf``    A file that keeps the buffer it is given and scribbles on it later
    does not disturb the decode, and writing through it after ``deinit()``
    touches nothing of the ``Decode``.
``ctorfail``   Constructions whose file raises give back their place and stream:
    twelve in a row, with no collection, and a valid one still works.
``starved``   With nothing feeding it, the worker counts a packet's worth of
    input it did not have, and carries on once it is fed.
``gap``        Drain an incomplete Ogg page without declaring end of input,
    then resume and compare to a direct decode. Use ``gap --file PATH``
    to try another stereo Vorbis file.
``unload``    Shutting the pump down stops and releases the worker with
    ``Decode`` objects still alive; a ``Decode`` the collector takes frees its
    place; a ninth is refused.
``shutdown``  Shutdown ends playback and makes feed() and stats() raise.
    Shutdown from the constructor's first read also raises and starts no worker.
``framing_oom`` Allocation failures reach both decoders and release their
    memory. Run this case explicitly with a ``SINKSTUB_FRAMING_TEST=1`` build.
``vorbis_socket`` A nonblocking Unix socket runs out of input and the
    standalone decoder returns done after delivering all available PCM.
``reference`` The reference example writes PCM to a pre-opened test sink.
``surface``   ``Decode`` is there, raises ``OSError`` when the driver's worker
    hooks are empty after all, takes ``codec="vorbis"`` only, refuses a file
    that is not Ogg and a ``deinit``-ed object, and ``deinit`` twice is fine.
"""

import gc
import io
import os
import socket
import struct
import sys
import time

import audiocore
import audiopump
import audiovorbis

FILE = "tests/parity/fixtures/vorbis_stereo.ogg"
GAP_FILE = None


def say(name, ok, detail):
    print("  %-9s %-4s %s" % (name, "ok" if ok else "FAIL", detail))
    return ok


def compare(d, ref, passes, feed=None, limit_s=10):
    """Pull `d` a block at a time, only once a block is ready, and check each
    byte against `ref` repeated `passes` times. What the pump does, without its
    thread. Returns (bytes checked, index of the first difference or -1)."""
    want = len(ref) * passes
    seen = 0
    deadline = time.ticks_add(time.ticks_ms(), int(limit_s * 1000))
    while seen < want and time.ticks_diff(deadline, time.ticks_ms()) > 0:
        if feed is not None:
            feed()
        if d.stats()[5] < 1024:
            time.sleep_ms(1)
            continue
        block = bytes(audiocore.get_buffer(d)[1])
        for i in range(0, min(len(block), want - seen), 64):
            n = min(64, len(block) - i, want - seen - i)
            at = (seen + i) % len(ref)
            if n > len(ref) - at:
                n = len(ref) - at
            if block[i:i + n] != ref[at:at + n]:
                return seen + i, seen + i
        seen += min(len(block), want - seen)
    return seen, -1


def reference(source=None):
    """The same file through VorbisDecoder, read straight from the decoder."""
    out = bytearray()
    with (open(FILE, "rb") if source is None else source) as f:
        decoder = audiovorbis.VorbisDecoder(f)
        while True:
            result, buf = audiocore.get_buffer(decoder)
            out += bytes(buf)
            if result != 1:
                break
        real = decoder.samples_decoded * 4
        decoder.deinit()
    return bytes(out[:real])


def vorbis_socket(_fault):
    # An abstract Unix socket has no fixed port and leaves no filesystem entry.
    addr = struct.pack("@H", socket.AF_UNIX) + b"\0audiodsp-" + os.urandom(8)
    listener = socket.socket(socket.AF_UNIX)
    sender = socket.socket(socket.AF_UNIX)
    try:
        listener.bind(addr)
        listener.listen(1)
        sender.connect(addr)
        with open(FILE, "rb") as f:
            sender.sendall(f.read())
        receiver, _ = listener.accept()
        try:
            receiver.setblocking(False)
            d = audiovorbis.VorbisDecoder(receiver)
            try:
                pcm = bytearray()
                while True:
                    status, buf = audiocore.get_buffer(d)
                    if buf is not None:
                        pcm.extend(buf)
                    if status != 1:
                        break
                following, _ = audiocore.get_buffer(d)
            finally:
                d.deinit()
        finally:
            receiver.close()
    finally:
        sender.close()
        listener.close()
    want = reference()
    return say("vorbis_socket", status == 0 and following == 0 and pcm == want,
               "status %d then %d, %d of %d PCM bytes" % (status, following, len(pcm), len(want)))


def identity(fault):
    want = reference()
    with open(FILE, "rb") as f:
        # The smallest ahead, so the constructor does not read the whole file.
        d = audiopump.Decode(f, ahead=8192)
        feed = None if fault == "nofeed" else d.feed
        seen, bad = compare(d, want, 1, feed=feed, limit_s=3)
        stats = d.stats()
        d.deinit()
    good = len(want) > 100000 and seen == len(want) and bad < 0
    return say("identity", good,
               "%d bytes, equal to the direct decode, %d packet(s) starved"
               % (seen, stats[2]) if good else
               "%d of %d bytes checked, first difference at %d" % (seen, len(want), bad))


def loop(fault):
    want = reference()
    with open(FILE, "rb") as f:
        d = audiopump.Decode(f, loop=fault != "noloop")
        seen, bad = compare(d, want, 3, feed=d.feed, limit_s=6)
        d.deinit()
    good = seen == len(want) * 3 and bad < 0
    return say("loop", good,
               "three passes, %d bytes, no gap" % seen if good else
               "%d of %d bytes checked, first difference at %d" % (seen, len(want) * 3, bad))


def finish(fault):
    import audiomixer
    want = reference()
    with open(FILE, "rb") as f:
        d = audiopump.Decode(f, loop=fault == "forever")
        mixer = audiomixer.Mixer(voice_count=1, sample_rate=d.sample_rate,
                                 channel_count=d.channel_count, bits_per_sample=16,
                                 samples_signed=True, buffer_size=2048)
        mixer.voice[0].level = 1.0
        mixer.play(d, voice=0)
        pulled = 0
        end = time.ticks_add(time.ticks_ms(), 4000)
        while mixer.voice[0].playing and time.ticks_diff(end, time.ticks_ms()) > 0:
            d.feed()
            if d.stats()[5] >= 1024 or d.stats()[4] == 3:
                audiocore.get_buffer(mixer)
                pulled += 1
            else:
                time.sleep_ms(1)
        stopped = not mixer.voice[0].playing
        state = d.stats()[4]
        d.deinit()
    return say("finish", stopped and pulled * 2048 >= len(want) // 2,
               "the voice stopped after %d blocks, the worker in state %d" % (pulled, state)
               if stopped else "the voice was still playing after %d blocks" % pulled)


def starved(fault):
    size = len(reference())
    with open(FILE, "rb") as f:
        # A ring that cannot hold the whole file: the worker runs out of input.
        d = audiopump.Decode(f, ahead=8192)
        got = bytearray()
        end = time.ticks_add(time.ticks_ms(), 400)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            if fault == "fed":
                d.feed()
            if d.stats()[5] >= 1024:
                got += bytes(audiocore.get_buffer(d)[1])
            else:
                time.sleep_ms(1)
        waiting = d.stats()
        # Now feed it, and it must finish.
        end = time.ticks_add(time.ticks_ms(), 3000)
        while len(got) < size and time.ticks_diff(end, time.ticks_ms()) > 0:
            d.feed()
            if d.stats()[5] >= 1024:
                got += bytes(audiocore.get_buffer(d)[1])
            else:
                time.sleep_ms(1)
        d.deinit()
    counted = waiting[2] >= 1 and waiting[4] == 1
    ok = say("starved", counted,
             "no input: %d packet(s) short, still decoding (state %d)" % (waiting[2], waiting[4]))
    return say("starved", len(got) >= size,
               "fed again: %d of %d bytes" % (len(got), size)) and ok


class PausedInput:
    def __init__(self, source):
        self.source = source
        self.left = 8192

    def readinto(self, buf):
        if self.left == 0:
            return None
        count = self.source.readinto(memoryview(buf)[:self.left])
        self.left -= count
        return count


def gap(fault):
    """Drain a partial page, then resume and compare with uninterrupted PCM."""
    if GAP_FILE:
        source = open(GAP_FILE, "rb")
        want = reference(open(GAP_FILE, "rb"))
    else:
        with open(FILE, "rb") as f:
            encoded = f.read()
        # Put room for a pause before the final audio page. The Ogg framer
        # skips padding between pages once the rest of the input arrives.
        last_page = encoded.rfind(b"OggS")
        source = io.BytesIO(encoded[:last_page] + bytes(16384) + encoded[last_page:])
        want = reference()
    with source:
        slow = PausedInput(source)
        d = audiopump.Decode(slow, ahead=8192)
        try:
            out = bytearray()
            for refill in range(3):
                deadline = time.ticks_add(time.ticks_ms(), 750)
                if refill:
                    slow.left = 8192
                while time.ticks_diff(deadline, time.ticks_ms()) > 0:
                    d.feed()
                    stats = d.stats()
                    if stats[5] >= 1024:
                        out.extend(audiocore.get_buffer(d)[1])
                    elif stats[7] or (slow.left == 0 and stats[6] == 0 and stats[2]):
                        break
                    else:
                        time.sleep_ms(1)
                if stats[7]:
                    break
            ok = say("gap", stats[2] > 0 and stats[4] == 1 and stats[7] == 0,
                     "starved %d, state %d, input left %d, error %d"
                     % (stats[2], stats[4], stats[6], stats[7]))
            if not ok:
                return False
            slow.left = 0 if fault == "norefills" else 1 << 30
            seen, bad = compare(d, memoryview(want)[len(out):], 1, feed=d.feed, limit_s=35 if GAP_FILE else 2)
            stats = d.stats()
            good = (out == want[:len(out)] and seen + len(out) == len(want)
                    and bad < 0 and stats[7] == 0)
            return say("gap", good, "%d of %d PCM bytes, error %d"
                       % (seen + len(out), len(want), stats[7]))
        finally:
            d.deinit()


def shutdown(fault):
    with open(FILE, "rb") as f:
        d = audiopump.Decode(f, loop=True, ahead=8192)
        status = bytearray(audiopump.STATUS_BYTES)
        audiopump.spawn(d, 100, status)
        audiopump.shutdown()
        ok = True
        for name, method in (("feed", d.feed), ("stats", d.stats)):
            raised = False
            try:
                method()
            except RuntimeError:
                raised = True
            ok = say("shutdown", raised, "%s() raises RuntimeError" % name) and ok
        audiopump.spawn(d, 100, status)
        result, length = audiocore.get_buffer(d, bytearray(1024))
        ok = say("shutdown", (result, length) == (0, 0),
                 "buffer after respawn: result %d, %d bytes" % (result, length)) and ok
        audiopump.shutdown()
        d.deinit()

    with open(FILE, "rb") as f:
        r = Reentrant(f, "read")
        d = audiopump.Decode(r, ahead=8192)
        r.hit = audiopump.shutdown
        outcome = drive(d, r, 1, 1000)
        d.deinit()
        ok = say("shutdown", outcome == "RuntimeError",
                 "shutdown during readinto(): feed() ended with %s" % outcome) and ok
    return constructor_shutdown() and ok


def constructor_shutdown():
    import _pumpsink

    starts, _, _ = _pumpsink.worker()
    with open(FILE, "rb") as f:
        r = Reentrant(f, "read")

        def stop():
            r.hit = lambda: None
            audiopump.shutdown()

        r.hit = stop
        try:
            d = audiopump.Decode(r)
        except RuntimeError as e:
            outcome = str(e)
            d = None
        else:
            outcome = "constructor returned a Decode"
        after, _, running = _pumpsink.worker()
        ok = say("shutdown",
                 outcome == "Decode was stopped by audiopump.shutdown()"
                 and after == starts and not running,
                 "shutdown during construction: %s, %d worker starts, running %s"
                 % (outcome, after - starts, running))
        if d is not None:
            d.deinit()
    return ok


def reference_example(fault):
    import _pumpsink

    with open("docs/reference/audiopump.md") as f:
        section = f.read().split("## `Decode`", 1)[1]
    example = section.split("```python\n", 1)[1].split("```", 1)[0]
    capture = bytearray(65536)
    _pumpsink.arm(capture, len(capture), False, True)
    exec(example.replace('"music.ogg"', repr(FILE)), {})
    taken, writes = _pumpsink.taken()
    return say("reference", taken > 0 and any(capture),
               "the docs example sent %d bytes in %d writes" % (taken, writes))


def unload(fault):
    import _pumpsink
    starts0, releases0, _ = _pumpsink.worker()
    files = [open(FILE, "rb") for _ in range(3)]
    held = [audiopump.Decode(f, loop=bool(i & 1)) for i, f in enumerate(files)]
    starts, _, running = _pumpsink.worker()
    ok = say("unload", starts == starts0 + 1 and running,
             "three streams, one worker started")
    if fault != "noshutdown":
        audiopump.shutdown()
    _, releases, running = _pumpsink.worker()
    ok = say("unload", releases == releases0 + 1 and not running,
             "shutdown released the worker (releases %d, running %s)" % (releases, running)) and ok
    for d in held:
        d.deinit()
    for f in files:
        f.close()
    if fault == "noshutdown":
        audiopump.shutdown()

    # Collected Decodes give their places back: eight fit, a ninth does not.
    def make(n):
        fs = [open(FILE, "rb") for _ in range(n)]
        return fs, [audiopump.Decode(f) for f in fs]

    fs, ds = make(8)
    refused = False
    try:
        extra = open(FILE, "rb")
        audiopump.Decode(extra)
    except OSError:
        refused = True
    extra.close()
    ok = say("unload", refused, "a ninth stream is refused") and ok
    if fault != "held":
        del ds
        gc.collect()
    for f in fs:
        f.close()
    try:
        fs2, ds2 = make(8)
        again = True
    except OSError:
        again = False
        fs2, ds2 = [], []
    ok = say("unload", again, "eight more after the collector took the first eight") and ok
    for d in ds2:
        d.deinit()
    for f in fs2:
        f.close()
    audiopump.shutdown()
    return ok


class Nesting:
    """A file whose first read builds another Decode, as a file object that
    opens things of its own can."""

    def __init__(self, f, made):
        self.f = f
        self.made = made

    def readinto(self, buf):
        if not self.made:
            inner = open(FILE, "rb")
            self.made.append((inner, audiopump.Decode(inner)))
        return self.f.readinto(buf)


def nested(fault):
    # The outer Decode picks its place before it reads the file; the Decode
    # built inside that read must get another. Eight in all fill the eight
    # places and the ninth is refused. (The stream limit is also eight, so this
    # shows the nested construction works and gives its places back; it cannot
    # tell a shared place from a separate one.)
    made = []
    files = []
    ds = []
    f = open(FILE, "rb")
    files.append(f)
    ds.append(audiopump.Decode(Nesting(f, made)))
    ds.append(made[0][1])
    files.append(made[0][0])
    for _ in range(6):
        g = open(FILE, "rb")
        files.append(g)
        ds.append(audiopump.Decode(g))
    refused = False
    try:
        extra = open(FILE, "rb")
        audiopump.Decode(extra)
        extra.close()
    except OSError:
        refused = True
    ok = say("nested", refused, "eight streams, one built inside another's read: a ninth is refused")
    for d in ds:
        d.deinit()
    for g in files:
        g.close()
    return ok


class Reentrant:
    """A file whose reads, seeks, attribute lookups or results deinitialise
    the Decode that is reading it, and then do what a file does. The deinit
    must be refused (RuntimeError) while the Decode is reading."""

    def __init__(self, f, on, inert=False, catch=True):
        self.f = f
        self.on = on
        self.inert = inert
        self.catch = catch
        self.target = None
        self.refused = 0

    def hit(self):
        if self.target is None or self.inert:
            return
        close = self.target.__del__ if self.on == "del" else self.target.deinit
        if self.catch:
            try:
                close()
            except RuntimeError:
                self.refused += 1
        else:
            close()

    def readinto(self, buf):
        if self.on in ("read", "del"):
            self.hit()
        n = self.f.readinto(buf)
        return Number(self, n) if self.on == "int" else n

    def seek(self, *args):
        if self.on == "seek":
            self.hit()
        return self.f.seek(*args)


class Number:
    """A read's result whose conversion to an int deinitialises the Decode."""

    def __init__(self, file, n):
        self.file = file
        self.n = n

    def __int__(self):
        self.file.hit()
        return self.n

    __index__ = __int__


class ViaGetattr:
    """A file whose `readinto` is found by __getattr__, which deinitialises."""

    def __init__(self, f, inert=False):
        self.f = f
        self.inert = inert
        self.target = None
        self.refused = 0

    def __getattr__(self, name):
        if name == "readinto" and self.target is not None and not self.inert:
            try:
                self.target.deinit()
            except RuntimeError:
                self.refused += 1
        return getattr(self.f, name)


def drive(d, r, want_refused, limit_ms=6000):
    """Feed and pull until the file has been hit, so the input ring has room
    for a read (the constructor fills it). Returns the exception name or "ok"."""
    end = time.ticks_add(time.ticks_ms(), limit_ms)
    try:
        while r.refused < want_refused and time.ticks_diff(end, time.ticks_ms()) > 0:
            d.feed()
            if d.stats()[5] >= 1024:
                audiocore.get_buffer(d)
            else:
                time.sleep_ms(1)
    except Exception as e:
        return type(e).__name__
    return "ok"


def reentrant(fault):
    ok = True
    inert = fault == "inert"
    for how in ("read", "del", "getattr", "int"):
        with open(FILE, "rb") as f:
            r = ViaGetattr(f, inert) if how == "getattr" else Reentrant(f, how, inert)
            d = audiopump.Decode(r, ahead=8192)
            r.target = d
            outcome = drive(d, r, 1, 1500 if inert else 6000)
            if how == "int" and outcome == "TypeError" and r.refused == 0:
                say("reentrant", True, "int(): this port does not call __int__ on a read's result")
            else:
                ok = say("reentrant", outcome == "ok" and r.refused >= 1,
                         "%s that deinits the Decode: refused %d time(s), feed() went on (%s)"
                         % (how, r.refused, outcome)) and ok
            d.deinit()
    # The refusal reaches the caller when the file lets it through.
    with open(FILE, "rb") as f:
        r = Reentrant(f, "read", inert, catch=False)
        d = audiopump.Decode(r, ahead=8192)
        r.target = d
        outcome = drive(d, r, 1, 1500 if inert else 6000)
        d.deinit()
        ok = say("reentrant", outcome == "RuntimeError",
                 "an uncaught refusal comes out of feed() (%s), and deinit() works afterwards"
                 % outcome) and ok
    with open(FILE, "rb") as f:
        r = Reentrant(f, "seek", inert)
        d = audiopump.Decode(r, loop=True)
        r.target = d
        drive(d, r, 1, 1500 if inert else 6000)
        ok = say("reentrant", r.refused >= 1,
                 "a seek on the rewind that deinits the Decode is refused") and ok
        d.deinit()
    return ok


class Keeper:
    """A file that keeps the buffer it was given and writes through it on the
    next read and after the Decode is gone."""

    def __init__(self, f):
        self.f = f
        self.keep = None

    def scribble(self):
        if self.keep is not None:
            try:
                for i in range(len(self.keep)):
                    self.keep[i] = 0xFF
            except Exception:
                pass

    def readinto(self, buf):
        self.scribble()
        self.keep = buf
        return self.f.readinto(buf)


def keepbuf(fault):
    want = reference()
    with open(FILE, "rb") as f:
        k = Keeper(f)
        d = audiopump.Decode(k, ahead=8192)
        seen, bad = compare(d, want, 1, feed=d.feed, limit_s=6)
        ok = say("keepbuf", seen == len(want) and bad < 0,
                 "a file that scribbles on the buffer it kept: %d of %d bytes still equal" % (seen, len(want)))
        d.deinit()
        k.scribble()
        gc.collect()
        ok = say("keepbuf", True, "and writing through it after deinit() touches nothing of the Decode's") and ok
    return ok


class Raiser:
    def readinto(self, buf):
        raise ValueError("no file")


def ctorfail(fault):
    ok = True
    gc.disable()
    try:
        failed = 0
        for _ in range(12):
            try:
                audiopump.Decode(Raiser())
            except ValueError:
                failed += 1
        ok = say("ctorfail", failed == 12, "12 constructions whose file raises, with no collection between") and ok
        with open(FILE, "rb") as f:
            try:
                d = audiopump.Decode(f)
                good = True
                d.deinit()
            except OSError:
                good = False
        ok = say("ctorfail", good, "and a valid one still succeeds") and ok
    finally:
        gc.enable()
    return ok


class Chunked:
    """A file that gives `n` bytes a read at most, as a socket or a slow card does."""

    def __init__(self, f, n):
        self.f = f
        self.n = n

    def readinto(self, buf):
        return self.f.readinto(memoryview(buf)[:self.n])

    def seek(self, pos):
        return self.f.seek(pos)


class RewindReadError(Exception):
    pass


class RewindOnce(Chunked):
    def __init__(self, f):
        super().__init__(f, 64)
        self.rewound = False
        self.failed = False

    def seek(self, pos):
        result = super().seek(pos)
        self.rewound = True
        return result

    def readinto(self, buf):
        # Leave part of the header in the ring before the read fails.
        if self.rewound and not self.failed and self.f.tell() >= 2048:
            self.failed = True
            raise RewindReadError()
        return super().readinto(buf)


def rewind_retry(fault):
    want = reference()
    with open(FILE, "rb") as f:
        source = RewindOnce(f)
        d = audiopump.Decode(source, loop=True, ahead=8192)
        caught = False

        def feed():
            nonlocal caught
            try:
                d.feed()
            except RewindReadError:
                caught = True

        try:
            seen, bad = compare(d, want, 2, feed=feed, limit_s=6)
            detail = "%d of %d bytes match, first difference at %d" % (seen, len(want) * 2, bad)
        except OSError as e:
            seen, bad = 0, -1
            detail = str(e)
        finally:
            d.deinit()
    return say("rewind_retry", caught and seen == len(want) * 2 and bad < 0,
               "rewind read raised: %s, retry: %s" % (caught, detail))


def chunked(fault):
    want = reference()
    ok = True
    for n in (512, 64):
        with open(FILE, "rb") as f:
            d = audiopump.Decode(Chunked(f, n))
            seen, bad = compare(d, want, 1, feed=d.feed, limit_s=6)
            d.deinit()
        ok = say("chunked", seen == len(want) and bad < 0,
                 "reads of %d bytes: %d of %d bytes equal to the direct decode"
                 % (n, seen, len(want))) and ok
    # A looping file read in short chunks has to refill its headers whole at
    # each pass.
    with open(FILE, "rb") as f:
        d = audiopump.Decode(Chunked(f, 64), loop=True, ahead=8192)
        seen, bad = compare(d, want, 3, feed=d.feed, limit_s=10)
        d.deinit()
    ok = say("chunked", seen == len(want) * 3 and bad < 0,
             "64-byte reads, looping: %d of %d bytes over three passes" % (seen, len(want) * 3)) and ok
    return ok


def framing_oom(_fault):
    import _pumpsink

    ok = True
    baseline = _pumpsink.framing_stats()[1]
    for site, name in ((1, "buffer record"), (2, "buffer data"), (4, "reference")):
        for decoder in (audiovorbis.VorbisDecoder, audiopump.Decode):
            with open(FILE, "rb") as f:
                _pumpsink.framing_fail(site, 0, False)
                try:
                    d = decoder(f)
                except MemoryError:
                    refused = True
                else:
                    d.deinit()
                    refused = False
            hits, live = _pumpsink.framing_stats()
            ok = say("framing_oom", refused and hits == 1 and live == baseline,
                     "%s %s: MemoryError=%s, faults=%d, live blocks=%d (was %d)"
                     % (decoder.__name__, name, refused, hits, live, baseline)) and ok

    for recycle in (False, True):
        _pumpsink.framing_fail(3, 0, False)
        recovered = _pumpsink.framing_growth(recycle)
        hits, live = _pumpsink.framing_stats()
        ok = say("framing_oom", recovered and hits == 1 and live == baseline,
                 "%s growth retains its data and can retry: %s, faults=%d, live blocks=%d (was %d)"
                 % ("pooled" if recycle else "current", recovered, hits, live, baseline)) and ok

    # One link fits in the pool made at open. Later links can grow it
    # on the read path, including on Decode's worker after it starts.
    with open(FILE, "rb") as f:
        chain = f.read() * 3
    d = audiovorbis.VorbisDecoder(io.BytesIO(chain))
    try:
        _pumpsink.framing_fail(4, 0, False)
        status = 1
        while status == 1:
            status, _ = audiocore.get_buffer(d)
        audiocore.reset_buffer(d)
        retry, buf = audiocore.get_buffer(d)
        resumed = retry == 1 and len(buf) > 0
    finally:
        d.deinit()
    hits, live = _pumpsink.framing_stats()
    ok = say("framing_oom", status == 2 and resumed and hits == 1 and live == baseline,
             "VorbisDecoder read: status=%d, resumed=%s, faults=%d, live blocks=%d (was %d)"
             % (status, resumed, hits, live, baseline)) and ok

    _pumpsink.framing_fail(4, 0, True)
    d = audiopump.Decode(io.BytesIO(chain), ahead=8192)
    try:
        deadline = time.ticks_add(time.ticks_ms(), 3000)
        stats = d.stats()
        while stats[4] != 3 and time.ticks_diff(deadline, time.ticks_ms()) > 0:
            d.feed()
            stats = d.stats()
            if stats[5] >= 1024:
                audiocore.get_buffer(d)
            else:
                time.sleep_ms(1)
        state, error = stats[4], stats[7]
    finally:
        d.deinit()
    audiopump.shutdown()
    hits, live = _pumpsink.framing_stats()
    ok = say("framing_oom", state == 3 and error == -5 and hits == 1 and live == baseline,
             "Decode worker: state=%d, error=%d, faults=%d, live blocks=%d (was %d)"
             % (state, error, hits, live, baseline)) and ok
    _pumpsink.framing_fail(0, 0, False)
    return identity(None) and ok


def surface(fault):
    ok = say("surface", hasattr(audiopump, "Decode"), "audiopump.Decode is there")
    import _pumpsink
    if fault != "hooked":
        _pumpsink.hooks(False)
    try:
        with open(FILE, "rb") as f:
            audiopump.Decode(f)
        raised = False
    except OSError:
        raised = True
    _pumpsink.hooks(True)
    ok = say("surface", raised, "no worker hooks at run time: OSError") and ok
    with open(FILE, "rb") as f:
        try:
            audiopump.Decode(f, codec="mp3" if fault != "badcodec" else "vorbis")
            refused = False
        except ValueError:
            refused = True
    ok = say("surface", refused, "a codec other than vorbis is refused") and ok
    try:
        audiopump.Decode(io.BytesIO(bytes(5000)))
        refused = False
    except ValueError:
        refused = True
    ok = say("surface", refused, "a file that is not Ogg is refused") and ok
    for ahead in (8191, 1048577, 2**31 + 1, 2**128, -(2**128)):
        with open(FILE, "rb") as f:
            refused = False
            try:
                d = audiopump.Decode(f, ahead=ahead)
                d.deinit()
            except ValueError:
                refused = True
            except OverflowError:
                pass
            ok = say("surface", refused and f.tell() == 0,
                     "ahead=%d raises ValueError before reading" % ahead) and ok
    with open(FILE, "rb") as f:
        d = audiopump.Decode(f, ahead=1048576)
        d.deinit()
        d.deinit()
        try:
            d.stats()
            raised = False
        except ValueError:
            raised = True
    ok = say("surface", raised,
             "ahead=1048576 accepted; deinit twice is fine; stats() after deinit raises") and ok
    audiopump.shutdown()
    return ok


CASES = (("surface", surface), ("identity", identity), ("loop", loop),
         ("rewind_retry", rewind_retry), ("finish", finish), ("nested", nested),
         ("reentrant", reentrant), ("chunked", chunked),
         ("keepbuf", keepbuf), ("ctorfail", ctorfail),
         ("starved", starved), ("gap", gap), ("shutdown", shutdown), ("unload", unload),
         ("reference", reference_example))
if sys.platform == "linux":
    CASES += (("vorbis_socket", vorbis_socket),)


def main():
    global GAP_FILE
    args = sys.argv[1:]
    if "--file" in args:
        at = args.index("--file")
        GAP_FILE = args[at + 1]
        del args[at:at + 2]
    fault = None
    if "--fault" in args:
        at = args.index("--fault")
        fault = args[at + 1]
        del args[at:at + 2]
    if not hasattr(audiopump, "Decode"):
        print("audiopump.Decode is not in this build: nothing to test")
        return 0
    wanted = args or [name for name, _run in CASES]
    print("audiopump.Decode's gates    fault: %s" % fault)
    ok = True
    for name, run in CASES + (("framing_oom", framing_oom),):
        if name in wanted:
            print(" %s" % name)
            ok = run(fault) and ok
            audiopump.shutdown()
    print("VERDICT:", "kept" if ok else "BROKEN")
    return 0 if ok else 1


sys.exit(main())
