# Use audiodsp on stock MicroPython

You can add audiodsp to the MicroPython firmware you download from
micropython.org, without building a firmware. Each module is a native `.mpy`
file you copy to the board, and it plays the same samples as the one compiled
into a firmware.

## Install the ready-made Vorbis decoder

Once an audiodsp release includes the native files and the OmniPython index
lists it, you can install the decoder from your OmniPython firmware:

```python
import omip as mip

mip.install("audiovorbis")
import audiovorbis
```

You need `audiocore` in your firmware or installed separately. On stock
MicroPython, you can also download the file for your architecture from the
[audiodsp release](https://github.com/PyDevices/audiodsp/releases) and copy it to
`/lib/audiovorbis.mpy`. The ready-made files target MicroPython v1.29.0 on
`x64`, `xtensawin`, `rv32imc`, `rv32imafc`, `armv6m` and `armv7emsp`.
The release includes `audiocore` for the same architectures. Each file must
match your firmware’s object representation as well as its architecture and
`.mpy` version; the release sidecar records the representation. For example,
representation-A files are incompatible with representation-C firmware.
For index installs, use a representation-aware installer such as
`mcuctl omip` from mcuctl v0.3.1rc18 or `omip` from OmniPython v0.10.0rc20.

Build the other modules on a computer.

## Build the modules

You need a checkout of the MicroPython release your board runs, 1.29 or later,
the compiler for your board's chip, and two Python packages:

```sh
git clone https://github.com/PyDevices/audiodsp
git clone --depth 1 --branch v1.29.0 https://github.com/micropython/micropython
python -m pip install pyelftools ar
cd audiodsp
python natmod/build.py --mpy-dir ../micropython --arch xtensawin --out build-natmod \
    audiocore synthio audiomixer audiospace
```

| Your board | `--arch` | Compiler |
|---|---|---|
| ESP32-S3, ESP32 | `xtensawin` | `xtensa-esp32-elf-gcc`, which comes with ESP-IDF |
| ESP32-P4 | `rv32imafc` | `riscv64-unknown-elf-gcc` with picolibc |
| ESP32-C3, ESP32-C6 | `rv32imc` | `riscv64-unknown-elf-gcc` with picolibc |
| RP2040 | `armv6m` | `arm-none-eabi-gcc` with newlib |
| RP2350 in ARM mode, Cortex-M4 with a single-precision FPU | `armv7emsp` | `arm-none-eabi-gcc` with newlib |
| Linux on x86-64 | `x64` | `gcc` |

The synthesis and effects modules have run on an ESP32-S3 with stock MicroPython
v1.29.0, and on Linux. Those and the two decoders, `audiomp3` and `audiovorbis`,
have run on an ESP32-P4 with a v1.30 preview. The v1.29.0 downloads for the P4
don't start on chip revision 3. The `rv32imc` build of `audiovorbis` has run on
an ESP32-P4 too, not yet on a C3 or C6. Neither decoder has played a file on an
ESP32-S3. An ESP32-S2 has no floating-point unit, so the `xtensawin` files
aren't for it.

On Debian and Ubuntu the RISC-V compiler is
`apt install gcc-riscv64-unknown-elf picolibc-riscv64-unknown-elf`.

`audiocore` always goes on the board: the others find it when you import them.
`name=a+b` puts the classes of several modules in one file, so
`effects=audiospace+audiotone` makes an `effects.mpy`.

## Put them on the board

```sh
mpremote mkdir :lib
mpremote cp build-natmod/xtensawin/*.mpy :lib/
```

Then import them as you would anywhere else:

```python
import audiocore
import synthio

synth = synthio.Synthesizer(sample_rate=22050)
synth.press(69)
print(len(audiocore.get_buffer(synth)[1]))  # 512
```

## What to expect

- **Memory.** On an ESP32 or an ESP32-S3 the code goes into the chip's executable
  RAM. An S3 with stock v1.29.0 has about 150 KB of it free: `audiocore`,
  `synthio`, `audiomixer` and several effects fit, but not every module at once
  (`audiovorbis` adds 30 KB of code and 45 KB of tables; `audiomp3` adds 23 KB
  of code and 14 KB of tables, and both allocate their working state from
  MicroPython's heap). On an ESP32-P4 the code goes into PSRAM, where there is
  plenty.
- **Speed.** On an ESP32-S3, three `synthio` notes through a delay and a reverb
  take 23% of the time available at 22,050 Hz mono, and 71% at 44,100 Hz stereo.
  On an ESP32-P4 they take 12% and 31%, and decoding a 44,100 Hz stereo file
  takes 7%, for Ogg Vorbis or MP3.
  Build for an ESP32-P4 with `rv32imafc`, which uses its floating-point unit:
  an `rv32imc` build does its float maths in software. The ready-made Vorbis
  decoder is `rv32imc` and loses almost nothing by it, as it decodes in integers.
- **What isn't there.** `audioanalysis`, `audiograph` and
  `audiopump` aren't built this way. Without the pump, your program feeds
  the sound out itself, with `audiocore.get_buffer()` and `machine.I2S`.

[Install](../get-started/install.md) has the other ways to get audiodsp.
