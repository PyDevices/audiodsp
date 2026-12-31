# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from setuptools import Extension, setup
from setuptools.command.build_py import build_py

# The parity gates hash PCM bit-exactly against the CircuitPython oracle,
# and Linux (gcc) and Windows (MSVC) builds agree with it. On macOS arm64,
# clang's default -ffp-contract=on fuses multiply-adds into fmadd (baseline
# on AArch64, so contraction actually happens there, unlike x86-64 without
# -mfma), which perturbs last-ulp float results and broke verify_effects.
# Scoped to macOS the way the single-precision cell scoped its own flags
# (clean-build.yml): turn contraction off so every shipped wheel computes
# the same bits the oracle blessed.
MACOS_COMPILE_ARGS = ["-ffp-contract=off"] if sys.platform == "darwin" else []

# _audiodsp.__version__ used to be a literal in the C, and drifted from VERSION
# the first time VERSION moved. There is one version here, and it is this file.
VERSION = Path(__file__).parent.joinpath("VERSION").read_text().strip()

# The commit this wheel was built from, for `_audiodsp.__revision__`. The board
# builds compute the same thing in micropython.mk / micropython.cmake; see
# src/cp_compat/audiodsp_build.h for why it is computed and never stored, and why
# "unknown" is the honest answer outside a checkout rather than an error.
try:
    REVISION = subprocess.run(
        ["git", "-C", str(Path(__file__).parent), "describe", "--tags",
         "--match", "v[0-9]*", "--always", "--dirty", "--abbrev=7"],
        capture_output=True, text=True, check=True).stdout.strip() or "unknown"
except (OSError, subprocess.CalledProcessError):
    REVISION = "unknown"

HERE = Path(__file__).parent
MP3_DIR = HERE / ".deps" / "mp3" / "src"
# Helix's sources, as micropython.mk lists them. buffers.c is compiled through
# src/audiomp3/mp3_buffers.c, which hands it this extension's allocator.
MP3_SOURCES = ["bitstream.c", "dct32.c", "dequant.c", "dqchan.c", "huffman.c",
               "hufftabs.c", "imdct.c", "mp3dec.c", "mp3tabs.c", "polyphase.c",
               "scalfact.c", "stproc.c", "subband.c", "trigtabs.c"]


def pinned(want):
    """The clone URL and commit DEPENDENCIES.lock pins for ``want``."""
    lock = (HERE / "DEPENDENCIES.lock").read_text().split("\n")
    _, url, rev = next(fields for fields in (line.split() for line in lock
                                             if line.strip() and not line.startswith("#"))
                       if fields[0] == want)
    return url, rev


def fetch_pinned(want):
    """Put the commit DEPENDENCIES.lock pins for ``want`` under .deps/<want>.

    What scripts/fetch_deps.sh does, in Python, so a build on Windows needs
    no shell. An sdist already carries the sources and skips this.
    """
    url, rev = pinned(want)
    dest = HERE / ".deps" / want

    def git(*args):
        subprocess.run(["git", "-C", str(dest), *args], check=True)

    if not (dest / ".git").is_dir():
        dest.mkdir(parents=True, exist_ok=True)
        git("init", "-q")
        git("remote", "add", "origin", url)
    # A pin can move to another repository; fetch from the one the lock names.
    git("remote", "set-url", "origin", url)
    git("fetch", "-q", "--depth", "1", "origin", rev)
    git("checkout", "-qf", rev)
    return dest


def fetch_mp3():
    """Put the pinned Adafruit_MP3 under .deps/mp3, with patches/adafruit_mp3/."""
    dest = fetch_pinned("mp3")

    def git(*args):
        subprocess.run(["git", "-C", str(dest), *args], check=True)

    for patch in sorted((HERE / "patches" / "adafruit_mp3").glob("*.patch")):
        applied = subprocess.run(["git", "-C", str(dest), "apply", "--reverse", "--check", str(patch)],
                                 capture_output=True).returncode == 0
        if not applied:
            git("apply", str(patch))


# audiomp3 needs the MP3 decoder. AUDIODSP_OPTIONAL_DEPS=1 builds without it,
# as it does for the board builds; otherwise a failed fetch fails the build,
# so no wheel ships without the module.
MP3_EXTENSION = {}
if os.environ.get("AUDIODSP_OPTIONAL_DEPS") != "1":
    if not (MP3_DIR / "mp3dec.c").is_file():
        fetch_mp3()
    MP3_EXTENSION = {
        "sources": ["src/cpython/audiodsp_mp3.c", "src/audiomp3/mp3_buffers.c"]
        + [".deps/mp3/src/" + name for name in MP3_SOURCES],
        "include_dirs": [".deps/mp3/src"],
        # mp3dec.h stops at an unknown platform unless told to take the
        # portable one. On every platform a wheel is built for, that is the
        # path assembly.h already takes, and the one x86-64 boards' builds use.
        "define_macros": [("AUDIODSP_HAVE_MP3", "1"), ("MP3DEC_GENERIC", "1")],
    }

# picotts: text to speech on the SVOX Pico engine (Apache-2.0), the same module
# MicroPython firmware builds. The engine, its CPython binding and picotts.py
# come from the picotts repository at the commit DEPENDENCIES.lock pins; the
# en-US voice comes from the URLs in that tree's voices/en-US.json, checked
# against the hashes here. The wheel carries the voice inside the
# picotts package, which is where picotts.py looks for it, so speaking needs
# no download. AUDIODSP_OPTIONAL_DEPS=1 leaves picotts out, as it does mp3.
PICOTTS_DIR = HERE / ".deps" / "picotts"
PICOTTS_VOICE = HERE / ".deps" / "picotts_voice"
VOICE_SHA256 = {
    "en_US_ta.bin": "3a2a4d23de2a44dbbff50f69dcb9486be53b6d0a871d77cdc35f45c3e25e82aa",
    "en_US_lh0_sg.bin": "d6946526696d9eb085f7b23b1fbdf7a9986caca658b645e9eb73c6514fd4789d",
}


def voice_ok(path):
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == VOICE_SHA256[path.name]


def fetch_voice():
    """Download the en-US voice files under .deps/picotts_voice, checked."""
    PICOTTS_VOICE.mkdir(parents=True, exist_ok=True)
    for dest, url in json.loads((PICOTTS_DIR / "voices" / "en-US.json").read_text())["urls"]:
        path = PICOTTS_VOICE / dest.split("/")[-1]
        if voice_ok(path):
            continue
        with urllib.request.urlopen(url) as response:
            path.write_bytes(response.read())
        if not voice_ok(path):
            path.unlink()
            raise RuntimeError("picotts voice file %s does not match its hash" % path.name)


PICOTTS_EXTENSIONS = []
if os.environ.get("AUDIODSP_OPTIONAL_DEPS") != "1":
    if not (PICOTTS_DIR / "src" / "cpython" / "_picotts.c").is_file() or (
        # A checkout from before the pin moved; an sdist has no .git and keeps what it carries.
        (PICOTTS_DIR / ".git").is_dir()
        and subprocess.run(["git", "-C", str(PICOTTS_DIR), "rev-parse", "HEAD"], capture_output=True,
                           text=True).stdout.strip() != pinned("picotts")[1]
    ):
        fetch_pinned("picotts")
    if not all(voice_ok(PICOTTS_VOICE / name) for name in VOICE_SHA256):
        fetch_voice()
    svox = PICOTTS_DIR / "third_party" / "svox"
    PICOTTS_EXTENSIONS = [
        Extension(
            "_picotts",
            sources=[(PICOTTS_DIR / "src" / "cpython" / "_picotts.c").relative_to(HERE).as_posix()]
            + sorted(path.relative_to(HERE).as_posix() for path in svox.glob("*.c")),
            include_dirs=[svox.relative_to(HERE).as_posix()],
            # The engine's file-less platform: picotts.py reads the voice and
            # hands it over in memory, as on a board.
            # _picotts.__revision__ names the picotts commit.
            define_macros=[("PICO_PLATFORM", "PICO_CIRCUITPY"),
                           ("PICOTTS_REVISION", '"%s"' % pinned("picotts")[1][:7])],
            # Third-party C, built as it came: its warnings are not ours to fix.
            extra_compile_args=(["/w"] if sys.platform == "win32" else ["-w"]) + MACOS_COMPILE_ARGS,
        )
    ]

class build_py_with_stubs(build_py):
    """Install each module's type stub beside the module (PEP 561).

    Every wrapper module installs as a top-level ``audiocore.py`` and so on, so
    its stub goes in an ``audiocore-stubs`` folder, which type checkers search
    for. The folder's ``__init__.pyi`` is the one ``src/<module>/<module>.pyi``
    the repository keeps, copied at build time. Every ``src/*/*.pyi`` is taken,
    so a module that gains a stub ships it with no change here.
    """

    def run(self):
        super().run()
        for stub in sorted((HERE / "src").glob("*/*.pyi")):
            target = Path(self.build_lib) / (stub.stem + "-stubs")
            target.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stub, target / "__init__.pyi")
        if PICOTTS_EXTENSIONS:
            self.copy_picotts()

    def copy_picotts(self):
        """Lay out the picotts package: picotts.py as its __init__, the voice
        beside it, and the stubs for it and for _picotts."""
        package = Path(self.build_lib) / "picotts"
        package.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PICOTTS_DIR / "py" / "picotts.py", package / "__init__.py")
        shutil.copyfile(PICOTTS_DIR / "picotts.pyi", package / "__init__.pyi")
        (package / "py.typed").write_text("")
        for name in VOICE_SHA256:
            shutil.copyfile(PICOTTS_VOICE / name, package / name)
        # Apache-2.0 asks for the licence and the engine's NOTICE to travel
        # with the engine and the voice.
        shutil.copyfile(PICOTTS_DIR / "third_party" / "svox" / "LICENSE", package / "LICENSE")
        shutil.copyfile(PICOTTS_DIR / "third_party" / "svox" / "NOTICE", package / "NOTICE")
        shutil.copyfile(PICOTTS_DIR / "NOTICE", package / "PICOTTS-NOTICE")
        stubs = Path(self.build_lib) / "_picotts-stubs"
        stubs.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PICOTTS_DIR / "_picotts.pyi", stubs / "__init__.pyi")


setup(
    cmdclass={"build_py": build_py_with_stubs},
    ext_modules=[
        Extension(
            "_audiodsp",
            sources=[
                "src/cpython/_audiodsp.c",
                "src/shared/audiodsp_sample.c",
                "src/shared/audiodsp_port.c",
                "src/shared/audiodsp_pump_lock.c",
                "src/shared/audiodsp_rawsample.c",
                "src/shared/audiodsp_synth_dsp.c",
                "src/shared/audiodsp_envelope.c",
                "src/shared/audiodsp_distortion.c",
                "src/shared/audiodsp_biquad.c",
                "src/shared/audiodsp_echo.c",
                "src/shared/audiodsp_phaser.c",
                "src/shared/audiodsp_chorus.c",
                "src/shared/audiodsp_multitap.c",
                "src/shared/audiodsp_pitchshift.c",
                "src/shared/audiodsp_freeverb.c",
                "src/shared/audiodsp_dynamics.c",
                "src/shared/audiodsp_splitter.c",
                "src/shared/audiodsp_midside.c",
                "src/shared/audiodsp_remix.c",
                "src/shared/audiodsp_cast.c",
                "src/shared/audiodsp_multiply.c",
                "src/shared/audiodsp_suboctave.c",
                "src/shared/audiodsp_feedback_delay.c",
                "src/shared/audiodsp_rbj.c",
                "src/shared/audiodsp_filter_f32.c",
                "src/shared/audiodsp_shaper.c",
                "src/shared/audiodsp_samplehold.c",
                "src/shared/audiodsp_drift.c",
                "src/shared/audiodsp_ladder.c",
                "src/shared/audiodsp_oscillator.c",
                "src/shared/audiodsp_trig.c",
                "src/shared/audiodsp_fft.c",
                "src/shared/audiodsp_convolve.c",
                "src/shared/audiodsp_tank.c",
                "src/shared/audiodsp_modal.c",
                "src/shared/audiodsp_fm.c",
                "src/shared/audiodsp_sampler.c",
                "src/shared/audiodsp_meter.c",
                "src/shared/audiodsp_graph.c",
                "src/shared/audiodsp_graph_overdrive.c",
                # Xiph's Tremor, included into this one file from
                # third_party/tremor; docs/reference/vorbis.md.
                "src/shared/audiodsp_vorbis.c",
                # TensorFlow Lite Micro's microfrontend and kissfft, included
                # into this one file from third_party; audioanalysis's speech frontend.
                "src/shared/audiodsp_microfrontend.c",
                "src/shared/audiodsp_features.c",
            ] + MP3_EXTENSION.get("sources", []),
            include_dirs=["src", "third_party/microfrontend", "third_party/kissfft"]
            + MP3_EXTENSION.get("include_dirs", []),
            define_macros=[("AUDIODSP_VERSION", '"%s"' % VERSION),
                           ("AUDIODSP_REVISION", '"%s"' % REVISION)]
            + MP3_EXTENSION.get("define_macros", []),
            extra_compile_args=MACOS_COMPILE_ARGS,
        )
    ] + PICOTTS_EXTENSIONS
)
