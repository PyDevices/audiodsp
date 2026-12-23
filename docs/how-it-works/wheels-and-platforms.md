# Wheels and platforms

What a release builds, which platforms are proven by CI and which aren't,
and why. The steps to build and release are in
[CONTRIBUTING.md](https://github.com/PyDevices/audiodsp/blob/main/CONTRIBUTING.md#build-and-release-wheels).

## What a release builds

A release builds and validates 36 wheels. The targets are

- CPython 3.11 to 3.15, plus the free-threaded 3.15t, on manylinux_2_28
  x86_64, manylinux_2_28 aarch64, Windows AMD64, and macOS arm64 and x86_64 (30 wheels).
- CPython 3.13 to 3.14, Android API 21 arm64_v8a and x86_64: 4.
- CPython 3.13 to 3.14, Pyodide wasm32: 2.

## macOS

You can install a compiled wheel on Apple Silicon and Intel Macs with
CPython 3.11 through 3.15, including free-threaded 3.15. CI builds and installs
all six wheels on a native runner for each architecture. Each wheel imports
its native extensions and renders a block of 16-bit audio with positive and
negative samples. The unit and parity suites run on Apple Silicon.

The release workflow builds both sets of wheels on Apple Silicon, compiling
the Intel wheels for x86_64 there. CI checks rendered samples in memory.

## Linux aarch64: CI-proven and shipped

`[tool.cibuildwheel.linux]` uses `archs = ["auto64"]`, the runner's own
64-bit architecture, with `manylinux_2_28` images for both x86_64 and
aarch64. Naming `["x86_64", "aarch64"]` explicitly would make the x86_64
release runner try to build aarch64 under QEMU, which no workflow configures.
`auto64` resolves to x86_64 on an x86_64 runner and aarch64 on an ARM one, so
one config is correct everywhere.

`test-cpython.yml` proves aarch64 on native ARM runners (`ubuntu-24.04-arm`),
not under QEMU, because the bugs worth catching are the ones that differ by
architecture, and an emulator reproduces those only by accident:

- the full matrix (build, install, unit and contract tests, `validate_api`
  and the parity verifiers) runs on aarch64 for CPython 3.11 to 3.14;
- a `linux-arm-wheels` job runs the same cibuildwheel a release uses,
  compiling the extension and running each wheel's import smoke test.
  Nothing is published.

Releases ship the aarch64 wheels too, built by the release workflow on the
same kind of native ARM runner, so `pip install omnipython-audiodsp` works
on 64-bit Raspberry Pi OS and other 64-bit ARM Linux machines. They have run
on a Raspberry Pi 4 and a Pi 3 B+. A Pi 5 runs the same OS and should take the
same wheels, but nobody has tried it yet. If you do,
[open an issue](https://github.com/PyDevices/audiodsp/issues) and say what
worked.

## The same bytes within one architecture

Bit-identical audio is required **within one CPU architecture, not across
them**. No tolerance is introduced anywhere: the gate stays exact, and an
architecture that genuinely differs is held to its own recorded baseline,
accepted deliberately with its evidence written beside it. That is a stricter
regression detector than a threshold.

aarch64 is the example. At first, `verify_effects` differed on `multitap` and
`pitchshift`, the two effects that interpolate along a delay line: a
compiler's fused multiply-add changes the rounding, and AArch64 fuses by
baseline where x86-64 doesn't without `-mfma`. Forbidding contraction in
every [`src/shared/`](https://github.com/PyDevices/audiodsp/tree/main/src/shared) file that computes in float closed it (issue
[#79](https://github.com/PyDevices/audiodsp/issues/79)), so aarch64's own
baseline was removed from [`tests/parity/golden/effects_component.json`](../../tests/parity/golden/effects_component.json): it is
held to the oracle hash itself, the same one x86_64 is held to.

## What isn't built

- **musllinux** stays skipped: it doubles the Linux matrix for the Alpine
  family. aarch64 is built because its users can be named (every Pi and 64-bit
  SBC); Alpine's can't. It remains in `pyproject.toml`'s cibuildwheel `skip`
  list.
- **win32** (32-bit Windows): every Windows target here is 64-bit, and
  nothing in this repository has been built or tested 32-bit. Also in the
  `skip` list.
- **MicroPython `.mpy` on mip**: MicroPython and CircuitPython firmware builds
  the native modules from `src/` as a user module. They also build as native
  `.mpy` files for a stock MicroPython, which you
  [build and copy over yourself](../guides/install-on-stock-micropython.md);
  mip doesn't carry those. The pure-Python tier publishes to mip as source,
  because compiling it to `.mpy` would pin it to one bytecode version per
  MicroPython release.
