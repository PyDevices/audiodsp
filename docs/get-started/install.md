# Install

Pick the channel that matches where your code runs: a desktop with CPython,
a MicroPython build, or a CircuitPython build. Once it's installed,
[your first program](first-program.md) renders a block of audio.

## CPython 3.11 or later

**CPython 3.11+** installs from PyPI:

```sh
python -m pip install omnipython-audiodsp
```

On macOS, pip uses a compiled wheel on Apple Silicon (arm64) and Intel
(x86_64) Macs. See [Wheels and platforms](../how-it-works/wheels-and-platforms.md)
for the Python versions and architectures with wheels.

This gets you `audiocore`, `synthio`, `audiomixer`, `audiofilters`,
`audiodelays`, `audiofreeverb`, `audiospeed`, `audiomp3`, `audioanalysis`,
`audiospace`, `audiotone`, `audioutility`, `audiovoices`, `audiopump`,
`audiovorbis`, `audiograph` and the [Python packages](../reference/modules.md#beside-the-core)
`audiocomponent`, `audiodsp_util` and `audiorender`.
`audiomp3` decodes with the Helix C decoder a board's firmware compiles, so a
file decodes to the same bytes here as on a board. The distribution declares no *required*
runtime dependencies and does not itself publish an `audiodsp` import; its
version is the `VERSION` file, which is also what `_audiodsp.__version__`
reports.


`audiorender` is the exception, and it is opt-in: it is numpy throughout,
so numpy comes with the `render` extra rather than with the wheel, keeping
the core dependency-free for boards and wasm:

```sh
python -m pip install "omnipython-audiodsp[render]"
```


The instrument and effect libraries, `audioinstruments` and `audioeffects`,
are not part of this distribution. They live in the
[audioinstruments](https://github.com/PyDevices/audioinstruments) and
[audioeffects](https://github.com/PyDevices/audioeffects) repositories as
their own packages, each depending on `omnipython-audiodsp`; see each
repository for how to install it.

To render on several threads, see
[Render on several threads](../guides/run-the-audio-pump.md#render-on-several-threads).

## MicroPython 1.29 or later

To keep the firmware you have, copy audiodsp on as native modules instead:
[Use audiodsp on stock MicroPython](../guides/install-on-stock-micropython.md).

**MicroPython 1.29 or later** takes this repository with one line in the
manifest your build already uses. Clone it anywhere, fetch its two pinned
native dependencies, and include its [manifest.py](../../manifest.py):

```sh
git clone https://github.com/PyDevices/audiodsp ~/build/audiodsp
~/build/audiodsp/scripts/fetch_deps.sh
```

```python
include("/home/you/build/audiodsp/manifest.py")
```

On unix the manifest to edit is `ports/unix/variants/standard/manifest.py`; on
esp32 and rp2 it is usually `ports/<port>/boards/manifest.py`, unless your
board brings its own. Then build the way you always do. The include brings in
the audiodsp C modules and freezes no Python.
If your build needs `ulab`, include it separately.

`fetch_deps.sh` puts the `mp3` decoder under `.deps/`, pinned by
[DEPENDENCIES.lock](../../DEPENDENCIES.lock); the mp3 glue looks there first and
falls back to a sibling checkout beside this repo. On a unix build, `synthio`, `audiomp3`
and `audiopump` all import.


If you would rather not edit the MicroPython tree, write a manifest of your
own and pass it as `FROZEN_MANIFEST=`. That replaces the port's default, so
include the default too (`include("$(PORT_DIR)/variants/standard/manifest.py")`
on unix, `include("$(PORT_DIR)/boards/manifest.py")` on esp32) or you lose
`asyncio` and the port's other frozen modules.

To build without `mp3`, skip the fetch and set `AUDIODSP_OPTIONAL_DEPS=1` on
the **build** step — `micropython.mk`/`micropython.cmake` read it, not
`fetch_deps.sh`, and on CMake ports it is an *environment* variable, not a
`-D` cache entry.

To fit a firmware into less flash, name the modules it needs in
`AUDIODSP_MODULES` and leave the rest out. Choose each group by its import
name. The build includes its dependencies and always includes `audiocore`.

```sh
make AUDIODSP_MODULES="audioanalysis"        # unix, windows
cmake -DAUDIODSP_MODULES="audioanalysis" ...  # esp32, rp2
```

On a CMake port a board can set it in its own `.cmake` file instead, with
`set(AUDIODSP_MODULES audioanalysis)`. A module left out isn't
compiled, so importing it raises `ImportError`. Leave the variable unset and
every module is built.

To drop one or two modules and keep the rest, name them in
`AUDIODSP_LEAVE_OUT` instead:

```sh
make AUDIODSP_LEAVE_OUT="audiovorbis"        # unix, windows
cmake -DAUDIODSP_LEAVE_OUT="audiovorbis" ...  # esp32, rp2
```

On every port it can also be an environment variable. A module that another
one needs stays in, and `AUDIODSP_MODULES` wins when you set both.

To install [`audiocomponent`](../reference/modules.md#audio-components),
use `mip.install("github:PyDevices/audiodsp/lib/audiocomponent")` after
`import mip`. This copies only the Python code.

**Older than 1.29?** Manifests there have no `c_module()`, so do not include
this one; use `USER_C_MODULES`. On esp32 and rp2 point it at this checkout;
on a Make port point it at the directory that *contains* the checkout, which
builds every module in that directory.

MicroPython's
[manifest reference](https://docs.micropython.org/en/v1.29.0/reference/manifest.html)
explains `include()` and `c_module()`, and
[omnipython-builds](https://github.com/PyDevices/omnipython-builds)
keeps ready-made manifests and boards for several PyDevices modules at once.

## CircuitPython 11

Every module that is audiodsp's own builds into CircuitPython 11 as a user C
module from this repository's `micropython.mk`:

```sh
make BOARD=... USER_C_MODULES=/path/to/audiodsp
```

Run that in a CircuitPython port. For the Python component API, copy
[`lib/audiocomponent/__init__.py`](../../lib/audiocomponent/__init__.py) to
`/lib/audiocomponent/__init__.py`.

Your sounds play through CircuitPython's
own `audiobusio`, `audioio` and `audiopwmio`; `audiocore`, `synthio`,
`audiomixer` and the effects modules stay CircuitPython's. One module
differs there: `audiopump` has no pump, only `Ring`, `DriftResampler` and
`Tap` (see [Play computed audio](../guides/play-computed-audio.md)), and a
`Tap` is a sample you play your audio through, so `audioanalysis.Meter` and
`audioanalysis.Frontend` can read it ([Meter levels](../guides/meter-levels.md#on-circuitpython)).
