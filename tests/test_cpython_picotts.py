# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""picotts on CPython speaks with the voice the wheel carries.

The hash below is the unix MicroPython build's render of TEXT, by a fresh
engine in pieces of 160 samples. The engine here is the same SVOX C, so the
samples must match exactly. TTS is driven the way an audio output drives it:
something pulls the mixer it plays into, buffer by buffer.
"""

import hashlib
import unittest

import _picotts
import audiocore
import picotts

TEXT = "Hello from Micro Python. The time is ten thirty."
#: From MicroPython's unix build with --modules picotts, rendering TEXT.
MICROPYTHON_SHA256 = "a835f6ac9c1b09d29a14789db4fd28926b83d23f115be50e4033405d2de7eb69"
MICROPYTHON_BYTES = 131328


class Output:
    """An audio output that remembers what it was told to play, and how often
    it was serviced."""

    def __init__(self):
        self.sample = None
        self.playing = False
        self.serviced = 0

    def play(self, sample, loop=False):
        self.sample = sample
        self.playing = True

    def stop(self):
        self.playing = False

    def service(self):
        self.serviced += 1


def peak(pcm):
    return max(abs(v) for v in memoryview(pcm).cast("h"))


class PicottsTest(unittest.TestCase):
    def test_engine_matches_micropython(self):
        folder = picotts._voice_dir(None, "en-US")
        with open(folder + "/en_US_ta.bin", "rb") as f:
            ta = f.read()
        with open(folder + "/en_US_lh0_sg.bin", "rb") as f:
            sg = f.read()
        engine = _picotts.Engine(ta, sg, bytearray(1100000))
        engine.start(TEXT.encode() + b"\0")
        buf = _picotts.samples(160)
        pcm = bytearray()
        while engine.speaking:
            n = engine.render(buf)
            pcm += buf.tobytes()[: 2 * n]
        engine.deinit()
        self.assertEqual(len(pcm), MICROPYTHON_BYTES)
        self.assertEqual(hashlib.sha256(pcm).hexdigest(), MICROPYTHON_SHA256)

    def test_samples_are_signed_16_bit(self):
        s = _picotts.samples(4)
        self.assertEqual((s.format, len(s)), ("h", 4))
        s[1] = -1234
        self.assertEqual(s.tolist(), [0, -1234, 0, 0])
        with self.assertRaises(ValueError):
            _picotts.samples(0)
        self.assertEqual(_picotts.psram(), -1)

    def test_tts_speaks_through_a_mixer(self):
        out = Output()
        tts = picotts.TTS(out)
        self.assertEqual(tts.sample_rate, 16000)
        tts.say(TEXT, wait=False)
        pcm = bytearray()
        idle = 0
        while idle < 10:
            tts.update()
            pcm += audiocore.get_buffer(out.sample)[1]
            idle = 0 if tts.speaking else idle + 1
        tts.deinit()
        # An output pulled on the interpreter thread is serviced while TTS works.
        self.assertGreater(out.serviced, 0)
        # The mixer plays silence while TTS buffers the sentence, then the
        # sentence: about 3 s of it, below full scale.
        loud = [i for i in range(0, len(pcm), 320) if peak(pcm[i:i + 320]) > 1000]
        seconds = (loud[-1] - loud[0]) / 32000
        self.assertTrue(2.0 < seconds < 6.0, seconds)
        self.assertTrue(3000 < peak(pcm) < 32700, peak(pcm))

    def test_deinit_twice_and_after(self):
        tts = picotts.TTS(Output())
        tts.deinit()
        tts.deinit()


if __name__ == "__main__":
    unittest.main()
