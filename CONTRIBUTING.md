# Contributing

Bugs, and things you need that don't work yet, go to
[issues](https://github.com/PyDevices/audiodsp/issues). Planned work is in
[ROADMAP.md](ROADMAP.md). A documentation correction, a focused CPython
fixture or a well-bounded module change is a good first pull request.

[How it works](docs/how-it-works/index.md) maps the repository: what each
directory holds, how one graph runs on three targets, and where the
boundaries are.

## Build from source

For CPython, build and install the wheel from a checkout:

```sh
python -m pip install build numpy
python -m build
python -m pip install dist/*.whl
```

For MicroPython and CircuitPython, build the way
[Install](docs/get-started/install.md) describes, with your checkout in place
of a clone. The `mp3` decoder that `audiomp3` wraps is fetched, not
vendored:

```sh
scripts/fetch_deps.sh
```

It puts the decoder under `.deps/` at the commit [DEPENDENCIES.lock](DEPENDENCIES.lock)
pins.

## Test

CI runs the CPython fixture tests and the parity gates whose goldens live in
this repository:

```sh
python -m unittest discover -s tests -p "test_*.py"
python tests/parity/verify_acceptance.py
python tests/parity/verify_effects.py
python tests/parity/verify_streaming.py
python tests/parity/verify_biquad.py
python tests/parity/verify_mixdown_knee.py
python -m flake8
```

Run the tests for the module you changed rather than the whole suite: the
full run is long. The deeper parity checks need built interpreters and the
pinned CircuitPython oracle beside this checkout, so CI doesn't run them and
you don't need them for a first contribution.
[The correctness standard](docs/how-it-works/correctness-standard.md) says
what each module is held to, and
[Keeping in step with CircuitPython](docs/dev/upstream-and-parity.md) says how
to build the oracle and run the deeper gates.

### Check the hardware bindings

A MicroPython port can expose its native drivers through
[`audioutility`](docs/reference/analysis-and-utilities.md#audioutility).
Define each supported flag as the C symbol of the driver's
`const mp_obj_type_t` when compiling audiodsp. Leave the flag undefined
where the driver is absent.

| Flag | Export |
| --- | --- |
| `AUDIODSP_I2SOUT_TYPE` | `audioutility.I2SOut` |
| `AUDIODSP_AUDIOOUT_TYPE` | `audioutility.AudioOut` |
| `AUDIODSP_I2SIN_TYPE` | `audioutility.I2SIn` |

[The Unix build](.github/workflows/clean-build.yml) links the audioif
drivers in a separate binary. To check that binary, run

```sh
MICROPY_MICROPYTHON=../micropython/ports/unix/build-hardware/micropython \
  python tests/run_bindings.py ../micropython --hardware-profile unix
```

Choose `standalone` for a build without drivers. For a board, add
`--test-instance port:<device>` and choose `i2s` for I2S playback and capture,
`i2s-pdm` for both plus a PDM microphone, or `dac-pdm` for DAC playback and
PDM capture. The board checks inspect the classes without opening pins.
Only `unix` exercises the desktop constructors and records test frames.

The [expected class members](tests/bindings/hardware) come from CircuitPython
11.0.0-beta.0 and the extended drivers. The [runner](tests/run_bindings.py)
checks the extra members still present on the stock outputs separately.
Add `--raw` to require the exact CircuitPython output tables instead.
A missing driver or a skipped test fails the selected profile.

## Rules that keep the port honest

- **Don't modify the CircuitPython oracle.** The `circuitpython` line in
  `DEPENDENCIES.lock` is what every parity golden is measured against. Edit CircuitPython's own
  sources for it and parity quietly means something else. Moving the pin is a
  resync with upstream, done deliberately: see
  [Keeping in step with CircuitPython](docs/dev/upstream-and-parity.md).
- **Extend CircuitPython, don't change it.** New modules live in `src/` and
  build into CircuitPython as a user C module through `circuitpython.mk`. They
  never shadow or rewrite one of CircuitPython's.
- **Don't re-capture a parity golden casually.** A fix that is right can still
  change one; say what independent evidence shows it is right.
- **Don't move the dependency pins** (`DEPENDENCIES.lock`, which holds the CircuitPython oracle too)
  without saying why.
- **A fix for a bug that also exists upstream** goes in this repository's
  targets only, recorded in
  [the upstream record](docs/dev/upstream-record.md), with what a user sees
  in [Where audiodsp differs from CircuitPython](docs/how-it-works/upstream-diff.md).
  Open an issue before adding a new deviation from CircuitPython.

## Build and release wheels

`omnipython-audiodsp` is a native CPython distribution. `python -m build` makes
a local source archive and wheel.

A GitHub Release `vX.Y.Z`, matching the `VERSION` file (which is also where
`_audiodsp.__version__` comes from), starts the organization's reusable
publishing workflow. The pin is the `@publishing-vN` ref in
`.github/workflows/publish-release-packages.yml`, with
`build-kind: native-and-wasm`. It builds and validates exactly the number of
wheels `expected-wheel-count` names in that file. If the count changes, change
it in the same pull request.
[Wheels and platforms](docs/how-it-works/wheels-and-platforms.md) lists what
that is and what it leaves out.

Every release, pre-releases included, then goes to PyPI. That upload is the
`pypi` job in this repository's own `publish-release-packages.yml`, not in the
reusable workflow, because PyPI's Trusted Publishing only matches the workflow
that runs the upload.

After publication, run `python scripts/check_pypi_install.py` on
fresh Linux and Windows hosts. It takes an optional version and defaults to
the one in `VERSION`; it builds a bare environment and one with the `[render]`
extra.

## License

audiodsp is MIT licensed; see [LICENSE](LICENSE).

The attribution that goes with it lives in [NOTICE](NOTICE). Substantial
portions of this code are ported from CircuitPython under its own MIT
license. CircuitPython is a trademark of Adafruit Industries, and this
project is not affiliated with or endorsed by them. The vendored test corpus
under [`tests/vendor/`](tests/vendor/) carries its own licenses. The two are separate files on
purpose: GitHub and PyPI only detect the license when LICENSE holds the MIT
text and nothing else, so please don't fold NOTICE back into it. `NOTICE` is
in setuptools' default `license-files` glob, so it ships in the wheel and
sdist alongside `LICENSE`.

The Helix MP3 decoder that `audiomp3` wraps is RPSL/RCSL-licensed, not MIT.
[`scripts/fetch_deps.sh`](scripts/fetch_deps.sh) fetches it, carried unmodified per upstream's own
terms; it isn't part of this repository. See
[the upstream record](docs/dev/upstream-record.md#audiomp3-license).

The Tremor Vorbis decoder that `audiovorbis` wraps is in this repository, in
[third_party/tremor](third_party/tremor), under Xiph.Org's BSD-3-Clause
license ([COPYING](third_party/tremor/COPYING)), which travels with the
wheel.

## Native module groups

Put a new export in its group's `module.c` table and in the matching stub
and CPython module. The class implementations live in their existing
directories under `src/`. When changing build selection, keep the group
patterns and dependencies in `micropython.mk` and `micropython.cmake` in
step with the CircuitPython bindings. See [the module reference](docs/reference/modules.md).
