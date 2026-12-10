# Roadmap

audiodsp is heading toward more of the audio graph on more boards, with the
audio pump holding up under live use such as a stompbox or a stage rig.

## On stock MicroPython

- The effects, FM and sampler, MP3 and Vorbis modules as native modules for each
  architecture, so stock MicroPython installs them with mip. OmniPython firmware
  shares the pump's lock with them through a published function table.
- Ogg Vorbis leaves the default firmware and installs as a native module, once
  its tables are const. Code that decodes Vorbis installs that module first.

## One audio surface

- CircuitPython's module names behave exactly as CircuitPython's. Our additions,
  such as `Mixer.level_ramp`, a tuple `Note.filter` and 64 voices, move to our
  own modules, and code that uses them changes its imports.
- Our own modules fold into a handful of names, one per native module, with
  one filter, one reverb and one delay among them. No aliases stay behind.
- `audiopump` becomes internal: you play through `audiobusio` or `audioio`, and
  its status names go private. audiograph's node kinds get names.

## Later

- An RP2 pump driver: the pump on the RP2040's or RP2350's second core with a
  PIO I2S sink, so a Pico and an I2S DAC board such as Waveshare's Pico-Audio get
  the same off-thread audio as an ESP32 ([how a port plugs in](docs/how-it-works/pump-ports.md)).
- An LC3 codec module beside `audiomp3`, frame by frame: encode PCM to one
  frame, decode a frame (or a lost one) to PCM. Leaves room for LE Audio later.
- `audiopump.DriftResampler` converting down as well as up, with its filter's
  cutoff following the output rate, so a 48 kHz stream can play on a
  44.1 kHz output.
- `audiocore.get_buffer` filling a buffer you pass in, instead of copying each
  buffer into a new one: an MP3 played from Python makes about 176 KB of garbage
  a second that way, and the collections it causes can starve a small ring.

Bugs, and things you need that don't work yet, go to
[issues](https://github.com/PyDevices/audiodsp/issues).
