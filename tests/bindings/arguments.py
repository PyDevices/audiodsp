# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check audio calls against CircuitPython 11.0.0-beta.0 (77d5ccfb).

Use the Unix coverage settings for debug helpers and voice count. Compare
exception types because the two interpreters word their errors differently.
"""

import os
import struct
import sys
from array import array

import audiocore
import audiodelays
import audiomixer
import audiomp3
import synthio


def result(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except (AttributeError, TypeError, ValueError, OSError) as error:
        return type(error).__name__


def attribute(label, obj, name):
    before = result(getattr, obj, name)
    write = result(setattr, obj, name, 8)
    print(label, before, write, result(getattr, obj, name))


attribute("Mixer.level_ramp", audiomixer.Mixer(), "level_ramp")
attribute("Flanger.mix_ramp", audiodelays.Flanger(), "mix_ramp")
synth = synthio.Synthesizer()
attribute("Synthesizer.refused", synth, "refused")
print("Synthesizer.max_polyphony", synth.max_polyphony)
for count in range(1, 66):
    pitch = 35 + count
    synth.press(pitch)
    if count in (14, 15, 64, 65):
        print("press%d" % count, len(synth.pressed), pitch in synth.pressed)
print("refused_after_65", result(getattr, synth, "refused"))

filters = tuple(synthio.Biquad(synthio.FilterMode.LOW_PASS, hz, 1.0)
                for hz in (400, 600, 800, 1000))
note = synthio.Note(440, filter=filters[0])
print("Note.single", note.filter is filters[0])
note.filter = None
print("Note.clear", note.filter is None)


def construct(chain):
    return synthio.Note(440, filter=chain).filter is chain


def assign(chain):
    note.filter = chain
    return note.filter is chain


for label, chain in (("empty", ()), ("singleton", filters[:1]),
                     ("tuple4", filters), ("list4", list(filters))):
    print("Note.filter.%s" % label, result(construct, chain), result(assign, chain))

# A high bit distinguishes signed from unsigned indexing even for byte views.
for code, value in (("b", -1), ("B", 255), ("h", -1), ("H", 65535)):
    data = array(code, [value, 0, 1, 2])
    raw = audiocore.RawSample(data, channel_count=2)
    audiocore.reset_buffer(raw)
    status, view = audiocore.get_buffer(raw)
    print("get_buffer.%s" % code, status, len(view), view[0],
          bytes(view) == bytes(data), audiocore.get_structure(raw))


def channel_buffer(*args):
    return len(audiocore.get_buffer(*args)[1])


print("get_buffer.channel", result(channel_buffer, raw, True),
      result(channel_buffer, raw, True, 0))
print("reset_buffer.channel", result(audiocore.reset_buffer, raw, True),
      result(audiocore.reset_buffer, raw, True, 0))
print("get_structure.channel", result(audiocore.get_structure, raw, True))

with audiocore.RawSample(data) as sample:
    print("RawSample.enter", sample.sample_rate)
print("RawSample.exit", result(getattr, sample, "sample_rate"))
raw.deinit()
print("RawSample.deinit", result(getattr, raw, "sample_rate"))


def rate(factory, *args, **kwargs):
    return factory(*args, **kwargs).sample_rate


def rates(label, factory, *args):
    print(label, *(result(rate, factory, *args, sample_rate=hz) for hz in (0, -1, 1)))


# Use valid files so that opening a path and rejecting it are distinguishable.
# Create a private directory before writing either file.
folder = "binding-files"
wav = folder + "/sample.wav"
mid = folder + "/track.mid"
track = b"\x00\xff\x2f\x00"
os.mkdir(folder)
try:
    with open(wav, "wb") as stream:
        stream.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 40, b"WAVE", b"fmt ",
                                 16, 1, 1, 8000, 8000, 1, 8, b"data", 4))
        stream.write(b"\x80" * 4)
    with audiocore.WaveFile(wav) as wave:
        print("WaveFile.path", wave.sample_rate, wave.bits_per_sample, wave.channel_count)

    with open(mid, "wb") as stream:
        stream.write(b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x00\x60MTrk\x00\x00\x00\x04" + track)
    print("from_file.path", result(rate, synthio.from_file, mid))
    print("MidiTrack.ticks_per_beat", result(rate, synthio.MidiTrack, track, 192, ticks_per_beat=96))
    rates("RawSample.sample_rate", audiocore.RawSample, data)
    rates("MidiTrack.sample_rate", synthio.MidiTrack, track, 192)
    with open(mid, "rb") as stream:
        rates("from_file.sample_rate", synthio.from_file, stream)
finally:
    for name in os.listdir(folder):
        os.remove(folder + "/" + name)
    os.rmdir(folder)

mp3 = __file__.replace("\\", "/").rsplit("/", 1)[0] + "/../parity/fixtures/rewind.mp3"
with audiomp3.MP3Decoder(mp3) as decoder:
    original = decoder.file
    print("MP3Decoder.open", decoder.open(mp3), decoder.file is not original)
    print("MP3Decoder.open.filepath", result(decoder.open, filepath=mp3))

# The standalone port also supplies extensions. Keep testing each one
# while it moves, and fail if a new export still has a fallback listed.
if sys.implementation.name == "micropython":
    import audiospace
    import audioutility
    from audiopump import Ring

    pending = {
        "audioutility.Mixer": audiomixer.Mixer,
        "audiospace.Flanger": audiodelays.Flanger,
    }

    def extension(module, name):
        key = module.__name__ + "." + name
        if key in pending:
            assert not hasattr(module, name), key
            return pending[key]
        return getattr(module, name)

    mixer = extension(audioutility, "Mixer")()
    flanger = extension(audiospace, "Flanger")()
    mixer.level_ramp = 8
    flanger.mix_ramp = 16
    assert mixer.level_ramp == 8 and flanger.mix_ramp == 16

    assert (audioutility.GET_BUFFER_DONE, audioutility.GET_BUFFER_MORE_DATA,
            audioutility.GET_BUFFER_ERROR) == (0, 1, 2)
    for code, high, signed in (("b", -1, 1), ("B", 255, 0),
                               ("h", -1, 1), ("H", 65535, 0)):
        data = array(code, [high, 2, 3, 4])
        source = audiocore.RawSample(data, channel_count=2)
        assert audioutility.reset_buffer(source) is None
        status, block = audioutility.get_buffer(source)
        assert status == audioutility.GET_BUFFER_DONE and block[0] == 255
        assert len(block) == len(bytes(data)) and bytes(block) == bytes(data)
        assert audioutility.get_structure(source) == (1, signed, len(block), 1)
        assert audioutility.reset_buffer(source, True) is None
        assert bytes(audioutility.get_buffer(source, True)[1]) == bytes(array(code, [high, 3]))
        assert audioutility.reset_buffer(source, True, 1) is None
        assert bytes(audioutility.get_buffer(source, True, 1)[1]) == bytes(array(code, [2, 4]))
        data[0] = 0
        assert block[0] == 255

    for call in (audioutility.get_buffer, audioutility.reset_buffer):
        assert result(call, source, True, 1, 0) == "TypeError"
    assert result(audioutility.get_structure, source, True) == "TypeError"
    port = audioutility.Port(source)
    source.deinit()
    assert audioutility.get_buffer(port) == (audioutility.GET_BUFFER_ERROR, None)

    # Retry the suffix in bytes. Hold the first read until the ring has
    # reused its output buffer, so a borrowed view would fail the comparison.
    data = array("h", range(12))
    source = audiocore.RawSample(data, sample_rate=8000)
    audioutility.reset_buffer(source, False, 0)
    status, block = audioutility.get_buffer(source, False, 0)
    assert status == audioutility.GET_BUFFER_DONE and len(block) == 24
    ring = Ring(sample_rate=8000, channel_count=1, frames=4, capacity=2)
    written = ring.write(block)
    assert written == 16
    status, first = audioutility.get_buffer(ring)
    assert status == audioutility.GET_BUFFER_MORE_DATA
    assert ring.write(block[written:]) == 8
    rest = b"".join(bytes(audioutility.get_buffer(ring)[1]) for _ in range(2))
    assert bytes(first) + rest == bytes(data)

# The unmodified CircuitPython oracle has no audiovoices module.
try:
    import audiovoices
except ImportError:
    assert sys.implementation.name == "circuitpython"
else:
    assert audiovoices.Note is not synthio.Note
    assert audiovoices.Synthesizer is not synthio.Synthesizer
    for chain in ((), [], filters[:1], filters, list(filters)):
        voice = audiovoices.Note(440, filter=chain)
        assert voice.filter is chain
        voice.filter = None
        voice.filter = chain
        assert voice.filter is chain
    assert result(setattr, voice, "filter", filters + filters) == "ValueError"
    assert result(setattr, voice, "filter", [None]) == "TypeError"
    poly = audiovoices.Synthesizer()
    assert poly.max_polyphony == 64
    poly.press((voice, note))
    assert poly.pressed[0] is voice and poly.pressed[1] is note
    poly.press(range(36, 98))
    assert len(poly.pressed) == 64 and poly.refused == 0
    poly.press(98)
    assert 98 not in poly.pressed and len(poly.pressed) == 64 and poly.refused == 1
    poly.release((voice, note))
    assert voice not in poly.pressed and note not in poly.pressed
    poly.release_all()
    assert not poly.pressed and poly.refused == 1

if sys.implementation.name == "circuitpython":
    assert result(construct, filters) == result(assign, filters) == "TypeError"
