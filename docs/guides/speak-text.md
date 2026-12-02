# Speak text

`picotts` reads text aloud with the SVOX Pico engine and an en-US voice,
with no network. On CPython the wheel carries the engine and the voice, so
installing it is all the setup there is:

```bash
pip install omnipython-desktop omnipython-audiodsp
```

```python
import board_peripherals
import picotts
from audiodev import AudioFormat

audio = board_peripherals.audio_out(AudioFormat(16000, 1, 16))
tts = picotts.TTS(audio)
tts.volume = 0.5
tts.say("Doctor Smith read 1,234 pages on the 1st of May.")
tts.deinit()
```

`board_peripherals` comes from `omnipython-desktop` and opens your computer's
sound output. Speech comes out at 16 kHz mono and isn't resampled, so open the
output at 16,000 Hz or the voice plays at the wrong pitch. Numbers,
abbreviations and dates are read the way you would say them.

The API is Adafruit's `adafruit_picotts`: `say(text, *, wait=True,
interrupt=False)`, `update()` in your main loop after `say(..., wait=False)`,
`stop()`, `deinit()`, and the `rate`, `pitch` and `volume` properties. You can
also hand `TTS` a voice of your own `audiomixer.Mixer` running at 16 kHz.

The same code runs on a MicroPython board with PSRAM, where `picotts` is a
firmware module and the voice is two files you copy on. The
[picotts README](https://github.com/PyDevices/omnipython-builds/tree/main/modules/picotts)
covers the board, and where every file comes from.
