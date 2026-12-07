# MP3 decoding speed

How fast `audiomp3.MP3Decoder` decodes on a small board, and what slows it
down. The figures are from a classic ESP32, the slowest chip audiodsp's MP3
decoder is built for.

## On a classic ESP32

A classic ESP32 at 240 MHz decodes a 44.1 kHz stereo MP3 at about 3.3 times
real time while it streams Bluetooth audio. That leaves about 70% of the core
for the rest of the program. A 22.05 kHz stereo file or a 44.1 kHz mono one
needs about half the work.

| File | Nothing else running | Bluetooth A2DP streaming | Stream suspended |
|---|---|---|---|
| 44.1 kHz stereo, 128 kb/s | 3.5x to 3.7x | 3.3x | 3.4x to 3.7x |
| 22.05 kHz stereo, 64 kb/s | 6.9x to 7.5x | 6.3x | 6.9x to 7.4x |
| 44.1 kHz mono, 64 kb/s | 7.3x to 8.1x | 6.6x | 7.3x to 8.1x |

Decoding each file and writing it to a `btclassic.AudioSource` that streams to
a speaker played all three in real time with no underruns.

Bluetooth costs the decoder about 10%.

## What takes it below real time

Two things on the board can take more than the decoder needs.

**The decoder's buffers in PSRAM.** The decoder works in about 24 kB of
buffers. On a classic ESP32 with PSRAM, the firmware puts them in internal RAM
only while 48 kB more stays free for Wi-Fi, Bluetooth and DMA, so a new decoder
needs about 72 kB of internal RAM free. With less, they go to PSRAM, where
decoding has run at half speed in more than half of the runs measured.

**A large Python heap.** `audiocore.get_buffer` copies every buffer it returns,
as CircuitPython's does, so a Python loop that pulls a decoder allocates about
4.6 kB per 44.1 kHz stereo frame. On a heap that holds 1.5 MB of live objects,
each garbage collection took 0.3 to 0.45 seconds. A sample played by the audio
pump or a mixer is pulled in C and doesn't allocate.

With an app loaded first, leaving 1.5 MB of its objects in the heap and 50 kB
of internal RAM free, the same loop measured:

| File | Bluetooth A2DP streaming | Stream suspended |
|---|---|---|
| 44.1 kHz stereo, 128 kb/s | 0.77x | 1.13x |
| 22.05 kHz stereo, 64 kb/s | 1.66x | 2.48x |
| 44.1 kHz mono, 64 kb/s | 1.85x | 2.65x |

Writing those files to the Bluetooth stream in that state underran on all
three, so a lower rate helps but isn't enough on its own. On a busy classic
ESP32, make the decoder while 72 kB of internal RAM is free and reuse it for
each file (assign `file` or call `open`), and keep the Python heap small.

## What doesn't make it faster

On Xtensa and RISC-V chips the decoder is built from its portable C, without
assembly. On the ESP32 that costs nothing: GCC already compiles the decoder's
32-bit fractional multiply to the chip's single `mulsh` instruction, and its
multiply-accumulate to `mull` and `mulsh`. A hand-written version of the
two compiled larger.

Running the decoder's per-frame functions from IRAM instead of flash would
take about 16.7 kB of IRAM. A classic ESP32 firmware with Bluetooth Classic
has about 3 kB of IRAM left, so the decoder stays in flash.

## How it was measured

The board was an ESP32-PICO-V3-02 (240 MHz, 2 MB PSRAM, flash and PSRAM at
80 MHz) running audiodsp 0.6.18. The test files are 12 seconds of the same
music, encoded at each rate. Each figure is the file's length divided by the
time a loop of `audiocore.get_buffer(decoder)` took to decode all of it, read
from a file on the board's flash. Wi-Fi was off. The sink was a Windows PC
receiving A2DP.
