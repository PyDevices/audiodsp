# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""audioutility: the traits and the surface the renders cannot check.

`tests/parity/route_probe.py`, `route_dry_probe.py` and `midside_probe.py` pin
what this module renders across the three targets. What is left for here is
what a render cannot say: the argument forms, the errors, the source behaviours
only a Python-defined audiosample can produce, and the numeric traits.

`docs/how-it-works/correctness-standard.md` is what this file implements for `audioutility`:
the module is ours - upstream CircuitPython has no counterpart - so it is held
to three-target agreement plus the traits below, never to a previous version of
its own output.

## The traits, with their bars

| ID | Trait | Bar |
|---|---|---|
| R1 | Taps may be named, and the count and indices are bounded | raises |
| R2 | Every tap reads the same stream | exact |
| R3 | A tap keeps its splitter alive | no collection |
| R4 | A dry source yields silence, not an end | exact |
| R5 | A tap can feed another node | renders |
| R6 | MidSide presents itself as a stereo sample | exact |
| R7 | `width=1` is the identity, through the active path | exact, at the rails |
| R8 | `width=0` collapses to mono | exact |
| R9 | The width clamps to its rails | exact |
| R10 | `set()` moves the width mid-stream | exact |
| R11 | A mono source passes through | exact |
| R12 | A block bigger than the ring survives whole | exact, frame for frame |
| R13 | A Port hands back its source's own bytes and result | exact |
| R14 | A Port re-points only to a matching source, and forwards a reset | raises / exact |
| R15 | A mono tap's buffer is the tap's own: its next pull rewrites it | exact |
| R16 | `Splitter.clear()` drops what nobody read, and reads nothing | exact, frame for frame |
| R17 | `Port.play(after=)` plays the old source on for that many frames and switches at the start of the next pull; one nothing has pulled since it was pointed at its source switches at once, and pointing it at the same source again is not a new start | exact, pull for pull |

R7 is this module's form of the identity trait
(`docs/how-it-works/correctness-standard.md`): an exact answer through the DSP rather than a
bypass, which is where an arithmetic overflow shows and a range check does not.

R12 is audiodsp#87, and it is a trait rather than a render case because no
render would have caught it: the ring is 8192 frames and every probe here feeds
blocks smaller than that. `get_buffer` takes no length, so a source hands back
what it has -- a `RawSample` over a 9600-frame table returns all 9600 -- and
writing the lot lapped every cursor including the one about to read. The first
1408 frames were destroyed before any tap saw them and the stream had a seam at
8192. The material is a per-frame ramp for that reason: a dropped or repeated
frame reads as an index rather than as a click.
"""

import unittest
from array import array

import audiocore
import audiotone
import audioutility

SAMPLE_RATE = 48000


def source(frames=800, level=9000):
    values = array("h")
    for frame in range(frames):
        for channel in range(2):
            values.append(((frame * (61 + channel * 13)) % 2001 - 1000)
                          * level // 1000)
    return audiocore.RawSample(values, sample_rate=SAMPLE_RATE,
                               channel_count=2)


class Dry:
    """An audiosample that yields one buffer and is then finished."""

    def __init__(self, blocks=1):
        self.sample_rate = SAMPLE_RATE
        self.bits_per_sample = 16
        self.channel_count = 2
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = 1024
        self._left = blocks

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        pass

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        if self._left <= 0:
            return audioutility.GET_BUFFER_DONE, memoryview(b"")
        self._left -= 1
        block = array("h", (((index * 37) % 2001) - 1000 for index in range(512)))
        return audioutility.GET_BUFFER_MORE_DATA, memoryview(block)

class Counting:
    """An audiosample handing out `frames`-frame blocks of a stereo ramp
    that carries each frame's index, for ever, and counting its pulls."""

    def __init__(self, frames, channels=2):
        self.sample_rate = SAMPLE_RATE
        self.bits_per_sample = 16
        self.channel_count = channels
        self.samples_signed = True
        self.single_buffer = False
        self.max_buffer_length = frames * 2 * channels
        self._frames = frames
        self.position = 0
        self.pulls = 0

    def _reset_buffer(self, single_channel_output=False, audio_channel=0):
        pass

    def _get_buffer(self, single_channel_output=False, audio_channel=0):
        self.pulls += 1
        block = array("h")
        for frame in range(self.position, self.position + self._frames):
            block.extend([frame % 30000] * self.channel_count)
        self.position += self._frames
        return audioutility.GET_BUFFER_MORE_DATA, memoryview(block)


def first_frame(tap):
    """The index the next block a tap hands out starts on."""
    return array("h", bytes(audiocore.get_buffer(tap)[1]))[0]


class SplitterTest(unittest.TestCase):
    def test_taps_may_be_named(self):
        # The original took the count positionally only; a keyword reads far
        # better at the call sites in the effects library.
        splitter = audioutility.Splitter(source(), taps=3)
        self.assertIsNot(splitter.tap(0), splitter.tap(2))
        self.assertIs(splitter.tap(1), splitter.tap(1))

    def test_the_tap_count_is_bounded(self):
        for count in (0, -1, 5):
            with self.assertRaises(ValueError):
                audioutility.Splitter(source(), count)

    def test_tap_indices_are_bounded(self):
        splitter = audioutility.Splitter(source(), 2)
        for index in (-1, 2, 99):
            with self.assertRaises(ValueError):
                splitter.tap(index)

    def test_every_tap_reads_the_same_stream(self):
        splitter = audioutility.Splitter(source(), 4)
        blocks = []
        for index in range(4):
            blocks.append(bytes(audiocore.get_buffer(splitter.tap(index))[1]))
        self.assertEqual(len(set(blocks)), 1)
        self.assertNotEqual(blocks[0], bytes(len(blocks[0])))

    def test_a_tap_keeps_its_splitter_alive(self):
        # Handing a tap to a Mixer and dropping every other name for the
        # Splitter is the ordinary case, not an unusual one: the tap has to
        # own the ring it reads from.
        import gc
        tap = audioutility.Splitter(source(), 2).tap(0)
        gc.collect()
        self.assertNotEqual(bytes(audiocore.get_buffer(tap)[1]), b"")

    def test_a_dry_source_yields_silence_not_an_end(self):
        splitter = audioutility.Splitter(Dry(blocks=1), 2)
        first = splitter.tap(0)
        self.assertNotEqual(bytes(audiocore.get_buffer(first)[1]),
                            bytes(audioutility.CHUNK_FRAMES * 4))
        for _ in range(2):
            result, data = audiocore.get_buffer(first)
            self.assertEqual(result, audioutility.GET_BUFFER_MORE_DATA)
            self.assertEqual(bytes(data), bytes(audioutility.CHUNK_FRAMES * 4))

    def test_a_block_bigger_than_the_ring_survives_whole(self):
        """R12, audiodsp#87. 9600 frames into an 8192-frame ring.

        Each frame carries its own index, so what this asserts is not "some
        audio came out" but that frame N out is frame N in, for all 9600.
        Before the fix the tap's first frame was source frame 1408.
        """
        frames = 9600
        self.assertGreater(frames, audioutility.RING_FRAMES)
        table = array("h")
        for frame in range(frames):
            value = frame - 15000
            table.extend((value, value))
        splitter = audioutility.Splitter(
            audiocore.RawSample(table, sample_rate=SAMPLE_RATE,
                                channel_count=2), 2)
        tap = splitter.tap(0)
        out = array("h")
        # Bounded by construction. A tap hands back at least one frame per
        # call, so this is many times what is needed, and a regression that
        # stopped producing fails here rather than running for ever.
        for _ in range(frames):
            if len(out) >= frames * 2:
                break
            out.extend(array("h", bytes(audiocore.get_buffer(tap)[1])))
        self.assertGreaterEqual(len(out), frames * 2, "the tap stopped early")
        got = out[:frames * 2:2]
        # Found and reported by hand rather than with assertEqual on two
        # 9600-element lists: unittest formats that failure with difflib, which
        # takes minutes on sequences this long and reads like a hang.
        for index in range(frames):
            if got[index] != index - 15000:
                self.fail(
                    "frame %d is source frame %d, not %d -- %d frames of the "
                    "block were lost (audiodsp#87)"
                    % (index, got[index] + 15000, index,
                       got[index] + 15000 - index))

    def test_a_block_that_fits_the_ring_is_unchanged(self):
        """The control: the remainder path must not disturb the normal case.

        Anything up to one ring is written in a single pass and leaves no
        remainder, so the source is pulled exactly when it was before.
        """
        splitter = audioutility.Splitter(source(frames=800), 2)
        tap = splitter.tap(0)
        first = bytes(audiocore.get_buffer(tap)[1])
        self.assertEqual(len(first), audioutility.CHUNK_FRAMES * 4)
        self.assertNotEqual(first, bytes(len(first)))

    def test_clear_drops_what_nobody_read(self):
        """R16. A graph a bypass stopped pulling comes back on new audio.

        A source handing out 1000-frame buffers leaves 744 frames in the
        ring after one 256-frame chunk per tap. Without `clear()` the taps
        come back on frame 256, audio from before the pause; with it they
        start on the source's next buffer, frame 1000, and the source is not
        pulled by the clear itself.
        """
        for channels in (1, 2):
            with self.subTest(channels=channels):
                feed = Counting(1000, channels)
                splitter = audioutility.Splitter(feed, taps=2)
                for index in (0, 1):
                    self.assertEqual(first_frame(splitter.tap(index)), 0)
                self.assertEqual(feed.pulls, 1)
                splitter.clear()
                self.assertEqual(feed.pulls, 1)
                for index in (0, 1):
                    self.assertEqual(first_frame(splitter.tap(index)), 1000)
                self.assertEqual(feed.pulls, 2)

    def test_clear_drops_a_remainder_bigger_than_the_ring(self):
        # A source buffer the ring could not take whole: the rest is held
        # outside the ring (audiodsp#87), and clear() lets that go too.
        feed = Counting(audioutility.RING_FRAMES + 1000)
        splitter = audioutility.Splitter(feed, taps=1)
        self.assertEqual(first_frame(splitter.tap(0)), 0)
        splitter.clear()
        self.assertEqual(first_frame(splitter.tap(0)),
                         (audioutility.RING_FRAMES + 1000) % 30000)
        self.assertEqual(feed.pulls, 2)

    def test_clear_without_a_pull_changes_nothing(self):
        # Nothing taken yet: the taps start on frame 0 as a fresh one does.
        feed = Counting(1000)
        splitter = audioutility.Splitter(feed, taps=2)
        splitter.clear()
        self.assertEqual(feed.pulls, 0)
        self.assertEqual(first_frame(splitter.tap(1)), 0)

    def test_clear_on_a_released_splitter_raises(self):
        splitter = audioutility.Splitter(source(), taps=2)
        splitter.deinit()
        with self.assertRaises(ValueError):
            splitter.clear()

    def test_a_tap_can_feed_a_dynamics(self):
        splitter = audioutility.Splitter(source(), 2)
        node = audiotone.Dynamics(audiotone.DYN_COMPRESS,
                                      sample_rate=SAMPLE_RATE,
                                      threshold_db=-30.0)
        node.play(splitter.tap(1))
        data = bytes(audiocore.get_buffer(node)[1])
        self.assertEqual(len(data), audiotone.FRAMES * 4)
        self.assertNotEqual(data, bytes(len(data)))


class MidSideTest(unittest.TestCase):
    def test_it_presents_itself_as_a_stereo_sample(self):
        node = audioutility.MidSide(sample_rate=SAMPLE_RATE)
        self.assertEqual(node.sample_rate, SAMPLE_RATE)
        self.assertEqual(node.channel_count, 2)
        self.assertEqual(node.bits_per_sample, 16)
        self.assertTrue(node.samples_signed)

    def test_an_unknown_option_is_refused(self):
        node = audioutility.MidSide(source())
        with self.assertRaises(TypeError):
            node.set(depth=0.5)

    def test_a_bad_channel_count_is_refused(self):
        with self.assertRaises(ValueError):
            audioutility.MidSide(channel_count=3)

    def test_width_one_is_the_identity(self):
        values = array("h", (((index * 37) % 65536) - 32768
                             for index in range(1024)))
        node = audioutility.MidSide(
            audiocore.RawSample(values, sample_rate=SAMPLE_RATE,
                                channel_count=2), width=1.0)
        data = bytes(audiocore.get_buffer(node)[1])
        self.assertEqual(data, values.tobytes()[:len(data)])

    def test_width_zero_collapses_to_mono(self):
        node = audioutility.MidSide(source(), width=0.0)
        block = array("h")
        block.frombytes(bytes(audiocore.get_buffer(node)[1]))
        for index in range(0, len(block), 2):
            self.assertEqual(block[index], block[index + 1])

    def test_the_width_clamps_to_its_rails(self):
        def render(width):
            node = audioutility.MidSide(source(), width=width)
            return bytes(audiocore.get_buffer(node)[1])
        self.assertEqual(render(-4.0), render(0.0))
        self.assertEqual(render(9.0), render(2.0))

    def test_set_moves_the_width_mid_stream(self):
        node = audioutility.MidSide(source(), width=1.0)
        audiocore.get_buffer(node)
        node.set(width=0.0)
        block = array("h")
        block.frombytes(bytes(audiocore.get_buffer(node)[1]))
        for index in range(0, len(block), 2):
            self.assertEqual(block[index], block[index + 1])

    def test_a_mono_source_passes_through(self):
        values = array("h", (((index * 53) % 2001) - 1000
                             for index in range(600)))
        node = audioutility.MidSide(
            audiocore.RawSample(values, sample_rate=SAMPLE_RATE,
                                channel_count=1), width=2.0, channel_count=1)
        data = bytes(audiocore.get_buffer(node)[1])
        self.assertEqual(data, values.tobytes()[:len(data)])

    def test_a_dry_source_yields_silence_not_an_end(self):
        node = audioutility.MidSide(Dry(blocks=1), width=1.5)
        self.assertNotEqual(bytes(audiocore.get_buffer(node)[1]), b"")
        for _ in range(2):
            result, data = audiocore.get_buffer(node)
            self.assertEqual(result, audioutility.GET_BUFFER_MORE_DATA)
            self.assertEqual(bytes(data),
                             bytes(audioutility.MIDSIDE_FRAMES * 4))

    def test_a_tap_can_feed_a_midside(self):
        splitter = audioutility.Splitter(source(), 2)
        node = audioutility.MidSide(width=0.0)
        node.play(splitter.tap(1))
        data = bytes(audiocore.get_buffer(node)[1])
        self.assertEqual(len(data), audioutility.MIDSIDE_FRAMES * 4)
        self.assertNotEqual(data, bytes(len(data)))

    def test_surface_is_the_native_one(self):
        # The native MidSide has no stop() and no `playing`; the twin had
        # both (audiodsp#178). A source is changed with play().
        node = audioutility.MidSide(source(), width=0.5)
        self.assertFalse(hasattr(node, "stop"))
        self.assertFalse(hasattr(node, "playing"))
        node.play(source())
        self.assertNotEqual(bytes(audiocore.get_buffer(node)[1]),
                            bytes(audioutility.MIDSIDE_FRAMES * 4))


class PortTest(unittest.TestCase):
    def test_a_port_is_its_source(self):
        """R13: the bytes and the result are the source's, pull for pull."""
        direct = source()
        port = audioutility.Port(source())
        for _ in range(3):
            want = audiocore.get_buffer(direct)
            got = audiocore.get_buffer(port)
            self.assertEqual(got[0], want[0])
            self.assertEqual(bytes(got[1]), bytes(want[1]))
        self.assertEqual(port.sample_rate, SAMPLE_RATE)
        self.assertEqual(port.channel_count, 2)

    def test_play_re_points_and_refuses_a_mismatch(self):
        """R14: play() swaps the source, keeps the object, and refuses a
        source of another rate or width; a reset reaches the source."""
        first, second = source(400), source(400, level=3000)
        port = audioutility.Port(first)
        audiocore.get_buffer(port)
        port.play(second)
        self.assertIs(port.source, second)
        self.assertEqual(bytes(audiocore.get_buffer(port)[1]),
                         bytes(audiocore.get_buffer(source(400, 3000))[1]))
        audiocore.reset_buffer(port)
        self.assertEqual(bytes(audiocore.get_buffer(port)[1]),
                         bytes(audiocore.get_buffer(source(400, 3000))[1]))
        mono = audiocore.RawSample(array("h", [0] * 64),
                                   sample_rate=SAMPLE_RATE)
        with self.assertRaises(ValueError):
            port.play(mono)
        with self.assertRaises(ValueError):
            port.play(audiocore.RawSample(array("h", [0] * 64),
                                          sample_rate=22050, channel_count=2))
        with self.assertRaises(ValueError):
            audioutility.Port(None)
        self.assertIs(port.source, second)

    def test_play_after_waits_for_the_frames(self):
        """R17: the switch waits for `after` frames, then for the next
        pull; `source` is the old one until then, a `play()` before then
        replaces it, and a port nothing has pulled switches at once. A
        `play()` of the source it already plays is not a new start."""
        def constant(value):
            return audiocore.RawSample(array("h", [value] * 512),
                                       sample_rate=SAMPLE_RATE,
                                       channel_count=2)

        def firsts(port, pulls):
            return [array("h", bytes(audiocore.get_buffer(port)[1]))[0]
                    for _ in range(pulls)]

        a, b, c = constant(1000), constant(2000), constant(3000)
        port = audioutility.Port(a)
        port.play(b, after=300)
        self.assertIs(port.source, b)
        port = audioutility.Port(a)
        firsts(port, 1)
        port.play(b, after=256)
        self.assertEqual(firsts(port, 1), [1000])
        self.assertIs(port.source, a)
        self.assertEqual(firsts(port, 2), [2000, 2000])
        port = audioutility.Port(a)
        firsts(port, 1)
        port.play(b, after=300)
        firsts(port, 1)
        port.play(c, after=300)
        self.assertEqual(firsts(port, 3), [1000, 1000, 3000])
        port = audioutility.Port(a)
        firsts(port, 1)
        port.play(a)
        port.play(b, after=256)
        self.assertIs(port.source, a)
        self.assertEqual(firsts(port, 2), [1000, 2000])
        with self.assertRaises(ValueError):
            port.play(a, after=-1)

    def test_deinit_lets_the_source_go(self):
        port = audioutility.Port(source())
        port.deinit()
        with self.assertRaises(ValueError):
            audiocore.get_buffer(port)
        with self.assertRaises(ValueError):
            port.play(source())


class MonoTapTest(unittest.TestCase):
    def test_the_next_pull_rewrites_the_buffer_a_borrower_holds(self):
        """R15, audiodsp#178: the native mono tap hands out one buffer of its
        own, so a buffer taken from it reads the NEXT pull's frames once the
        tap is pulled again. This target used to hand out a fresh copy."""
        values = array("h", [frame for frame in range(1024)])
        split = audioutility.Splitter(audiocore.RawSample(
            values, sample_rate=SAMPLE_RATE), taps=1)
        tap = split.tap(0)
        # `_borrow` is how one node takes another's buffer inside a graph
        # (a mixer voice's priming fetch); `get_buffer` hands a script a
        # copy on every target.
        held = audiocore._borrow(tap)[1]
        first = bytes(held)
        second = bytes(audiocore.get_buffer(tap)[1])
        self.assertNotEqual(first, second)
        self.assertEqual(bytes(held), second)

if __name__ == "__main__":
    unittest.main()
