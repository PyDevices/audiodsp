# Roadmap

audiodsp is heading toward more of the audio graph on more boards, with the
audio pump holding up under live use such as a stompbox or a stage rig.

## Later

- An RP2 pump driver: the pump on the second core with an I2S (PIO) sink, so
  RP2 boards get the same off-thread audio as ESP32. See
  [docs/how-it-works/pump-ports.md](docs/how-it-works/pump-ports.md) for how a port plugs in.
- An LC3 codec module beside `audiomp3`, frame by frame: encode PCM to one
  frame, decode a frame (or a lost one) to PCM. Leaves room for LE Audio later.
- `audiopump.DriftResampler` converting down as well as up, with its filter's
  cutoff following the output rate, so a 48 kHz stream can play on a
  44.1 kHz output.
- `audiometer` and `audiofeatures` on CircuitPython-compatible boards, so
  level meters and spectrum displays work there too.
- `audiofm` on CircuitPython-compatible boards: the same six-operator FM
  voices and bank loading that MicroPython-compatible boards and the desktop
  have now.

Bugs, and things you need that don't work yet, go to
[issues](https://github.com/PyDevices/audiodsp/issues).
