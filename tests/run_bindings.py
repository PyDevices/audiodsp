# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Run the binding tests with MicroPython's own unix test runner.

    python3 tests/run_bindings.py ../micropython ../circuitpython
    python3 tests/run_bindings.py ../micropython --hardware-profile i2s

Select a hardware profile to run only its required cases. Use MICROPY_MICROPYTHON
for another unix binary or --test-instance for a board. Add --raw to
require the stock outputs to match the beta tables exactly.

Use MicroPython v1.29.0 built as in clean-build.yml and CircuitPython
11.0.0-beta.0 for its tests only. Add --raw to see the unmodified upstream
results, including the two audiotap tests for a module audiodsp doesn't ship.

On the double-precision unix port 30 pass unchanged. They are synth_block_*,
synthlfo*, synthmath, synthio_* except synthio_biquad, wavefile_8bit_padding,
audiofilter_distortion_soft_clip and audiofilter_filter_reset_buffer.
The helper changes also bring audiofilter_filter, audiofilter_filter_biquads,
audiofilter_filter_stereo, miditrack and issue9705 into agreement.
"""

import argparse
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LOCAL = Path(__file__).resolve().parent / "bindings"

# Keep comparing against the original .exp files. For each known difference
# check the exact output too, so another error in the same test fails CI.
KNOWN = {
    # Echo has 8 fractional rate bits and lacks the 524288-frame limit.
    "audiodelays_echo_rate": "0efab54cf0c34198e553b0a1c1c1c8790274f1705170963e3ec899f6aee34fd3",
    # The mixer's initial level waits for a zero crossing, including when
    # the stereo filter starts playing noise through it.
    "audiomixer_voice_start_level": "5359bbc9b0d096dd8c8bf9c63466b39df036d79de03d9717f493b0e603c87824",
    "audiofilter_filter_stereo_biquads": "c4d794155a051fb698b6753f8b8e314db0c6c31f82ca985cdc12fd0b268d56af",
    # Note scales the attenuated side from 32767 instead of 32768. Even a
    # centred mono note loses one count on some samples, affecting RMS too.
    "synth_note_amplitude": "20b6cb8b0490da1cd75691aa284a561a311bab4a28f50ed89b2f070874986e6a",
    "synth_note_bend": "ac23943a097c93e0f7205757f6a59841e8c64c5a2a770571f269eb97c9d11644",
    "synth_note_envelope": "3e7e9e147a6cff3f4375a7647649c23a7f57f3f2db72c19770f3ff2cffd8fcb8",
    "synth_note_panning": "746fd14ea14176769d3fbfc75a1f430b61f00c3a083733feb40a562819def50c",
    "synth_note_ring": "daffbf0dc8f9cbd9b0e9e651db58d59ca08859d6d49b4e80b36babe6ff6e6fbc",
    "synthio_biquad": "c0584a6efcb35dc68c0dd5fb15a0b25a9f56a2ae2ac4fcc7caa3c636d021277b",
    # The limiter above 28000 depends on the voice count (64 versus 14).
    # The Note case also has the one-count difference above.
    "synthesizer": "93db45185dce110d25b253178751c584f220ddca090329140a2c602b62d690f9",
    "synthesizer_note": "085bc96439ebd7b2ad0abe6c9feadd7968be731a10d52b02c8e6869fe053b269",
}


# Keep the local .exp files at CircuitPython 11.0.0-beta.0 (77d5ccfb).
# Each class adds one sorted member. Each call gives the exact result below.
# Remove a row when it agrees with the reference, even if other rows differ.
KNOWN_BINDINGS = {
    "classes": {
        "audiodelays.Flanger": "mix_ramp",
        "audiomixer.Mixer": "level_ramp",
        "synthio.Synthesizer": "refused",
    },
    "arguments": {
        "Mixer.level_ramp": "0 None 8",
        "Flanger.mix_ramp": "0 None 8",
        "Synthesizer.refused": "0 AttributeError 0",
        "Synthesizer.max_polyphony": "64",
        "press15": "15 True",
        "press64": "64 True",
        "press65": "64 False",
        "refused_after_65": "1",
        "Note.filter.empty": "True True",
        "Note.filter.singleton": "True True",
        "Note.filter.tuple4": "True True",
        "Note.filter.list4": "True True",
        "get_buffer.b": "0 4 255 True (1, 1, 4, 1)",
        "get_buffer.h": "0 8 255 True (1, 1, 8, 1)",
        "get_buffer.H": "0 8 255 True (1, 0, 8, 1)",
        "get_buffer.channel": "8 8",
        "reset_buffer.channel": "None None",
        "get_structure.channel": "(1, 0, 8, 2)",
        "from_file.path": "11025",
        "MidiTrack.ticks_per_beat": "TypeError",
        # The three constructors store 0, -1 and 1 as unsigned rates.
        "RawSample.sample_rate": "0 4294967295 1",
        "MidiTrack.sample_rate": "0 4294967295 1",
        "from_file.sample_rate": "0 4294967295 1",
        "MP3Decoder.open.filepath": "None",
    },
}


# Select by build configuration. Probing for available modules would turn
# a missing driver into a pass. The unix PDMIn placeholder has no methods.
HARDWARE_PROFILES = {
    "standalone": ("standalone",),
    "unix": ("i2s", "unix_streams"),
    "i2s": ("i2s",),
    "i2s-pdm": ("i2s", "pdm"),
    "dac-pdm": ("dac", "pdm"),
}

# The stock output tables still carry these names while callers migrate.
# Keep the .exp rows at 77d5ccfb and require the full utility surface too.
OUTPUT_EXTRAS = "pump_frame_bytes retarget sink_timeouts starved status"
KNOWN_HARDWARE = {
    "i2s": {"audiobusio.I2SOut": OUTPUT_EXTRAS},
    "dac": {"audioio.AudioOut": OUTPUT_EXTRAS},
}


def surface_output(name: str, reference: list[str], differences: dict[str, str]) -> list[str]:
    """Apply only the named differences to a copy of the beta rows."""
    changes = differences.copy()
    rows = reference.copy()
    for index, line in enumerate(reference):
        label, _, value = line.partition(" ")
        if label in changes:
            change = changes.pop(label)
            if name == "classes" or name in KNOWN_HARDWARE:
                members = value.split()
                for member in change.split():
                    if member in members:
                        sys.exit(f"{label}.{member} already matches the reference")
                change = " ".join(sorted([*members, *change.split()]))
            elif change == value:
                sys.exit(f"{label} already matches the reference")
            rows[index] = f"{label} {change}"
    if changes:
        sys.exit(f"{name} missing reference rows for {', '.join(changes)}")
    return rows


def prepare(upstream: Path, dest: Path, cases: list[Path]) -> list[Path]:
    """Adapt copies of the helpers and five readers of signed 16-bit samples."""
    # issue9705 opens its MP3 relative to the test script.
    (dest.parent / "circuitpython-manual").symlink_to(upstream / "circuitpython-manual")
    dest.mkdir()
    for name in ("audiofilterhelper.py", "synthnotehelper.py"):
        # The standalone build has no ulab. Keep the same scaling and RMS
        # stride, including the helper's every-other-sample mono measurement.
        code = (upstream / "testlib" / name).read_text()
        code = code.replace("from ulab import numpy as np", "from math import sqrt")
        code = code.replace("np.int16", '"h"')
        for dtype, divisor in (('"h"', "32768.0"), ("dtype", "divisor")):
            code = code.replace(
                f"np.frombuffer(get_buffer(synth)[1], dtype={dtype}) / {divisor}",
                f"[x / {divisor} for x in array.array({dtype}, bytes(get_buffer(synth)[1]))]",
            )
        code = code.replace("np.sqrt(np.mean(seq**2))", "sqrt(sum(x*x for x in seq) / len(seq))")
        code = code.replace("samples[i::2]", "[samples[j] for j in range(i, len(samples), 2)]")
        (dest / name).write_text(code)

    prepared = []
    for case in cases:
        if case.stem.startswith("audiotap_"):
            continue
        code = case.read_text()
        if case.stem in ("audiomixer_voice_start_level", "issue9705", "miditrack",
                         "synthesizer", "synthesizer_note"):
            # get_buffer returns bytes here. These tests index individual
            # samples. synthesizer.py also has an unused ulab import.
            code = code.replace("import ulab.numpy as np", "")
            code = code.replace("audiocore.get_buffer(", "get_buffer(")
            code = """import array, audiocore
def signed_buffer(node):
    status, buf = audiocore.get_buffer(node)
    return status, array.array("h", bytes(buf))
""" + code.replace("get_buffer(", "signed_buffer(")
        target = dest / case.name
        target.write_text(code)
        shutil.copyfile(str(case) + ".exp", str(target) + ".exp")
        prepared.append(target)
    return prepared


def check_results(cases: list[Path], results: Path, sound: dict[str, str],
                  bindings: dict[str, dict[str, str]]) -> int:
    """Reject new failures, skips, changed output and unexpected passes."""
    records = json.loads((results / "_results.json").read_text())["results"]
    expected = {p.stem: "pass" for p in cases}
    expected.update(dict.fromkeys(sound.keys() | bindings.keys(), "fail"))
    actual = {Path(path).stem: status for path, status, _ in records}
    errors = 0
    for name in sorted(actual.keys() | expected.keys()):
        if actual.get(name) != expected.get(name):
            print(f"{name} expected {expected.get(name)}, got {actual.get(name)}")
        elif name in sound:
            output, = results.glob(f"*_{name}.py.out")
            if hashlib.sha256(output.read_bytes()).hexdigest() == sound[name]:
                continue
            print(f"{name} differs from the known output")
        elif name not in bindings:
            continue
        if actual.get(name) == "fail":
            output, = results.glob(f"*_{name}.py.out")
            exp = next((p.with_name(p.name + ".exp") for p in cases if p.stem == name), None)
            got = output.read_text(errors="replace").splitlines()
            want = exp.read_text(errors="replace").splitlines() if exp and exp.exists() else []
            if name in bindings:
                want = surface_output(name, want, bindings[name])
                if got == want:
                    changes = bindings[name]
                    labels = [f"{cls}.{attr}" for cls, attr in changes.items()] if name == "classes" else changes
                    print(f"{name} known differences: {', '.join(labels)}")
                    continue
            diff = difflib.unified_diff(want, got, "expected", "got", n=1, lineterm="")
            print("\n".join(list(diff)[:24]))
        errors += 1
    if errors:
        return 1
    exact = len(cases) - len(sound) - len(bindings)
    if sound:
        print(f"{exact} exact matches, {len(sound)} sound differences unchanged, "
              f"{sum(map(len, bindings.values()))} known binding rows unchanged")
    else:
        print("Hardware profile passed:", ", ".join(case.stem for case in cases))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("micropython", type=Path)
    parser.add_argument("circuitpython", type=Path, nargs="?")
    parser.add_argument("--hardware-profile", choices=HARDWARE_PROFILES)
    parser.add_argument("--test-instance", default="unix")
    parser.add_argument("--raw", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        results = Path(tmp) / "results"
        if args.hardware_profile:
            if args.circuitpython:
                parser.error("hardware profiles run separately from the upstream tests")
            names = HARDWARE_PROFILES[args.hardware_profile]
            cases = [LOCAL / "hardware" / f"{name}.py" for name in names]
            bindings = {} if args.raw else {
                name: KNOWN_HARDWARE[name] for name in names if name in KNOWN_HARDWARE
            }
            sound = {}
            options = ["-t", args.test_instance]
            env = os.environ
        else:
            if not args.circuitpython or args.test_instance != "unix":
                parser.error("supply the CircuitPython checkout for unix or select --hardware-profile")
            upstream = args.circuitpython.resolve() / "tests"
            cases = sorted(p for p in (upstream / "circuitpython").glob("*.py")
                           if p.stem.startswith(("audio", "synth", "miditrack", "wavefile", "issue9705")))
            if len(cases) != 48:
                sys.exit(f"Expected 48 audio tests from CircuitPython 11.0.0-beta.0, found {len(cases)}")
            if not args.raw:
                cases = prepare(upstream, Path(tmp) / "circuitpython", cases)
                cases.extend(sorted(LOCAL.glob("*.py")))
            sound, bindings = KNOWN, KNOWN_BINDINGS
            options = ["--keep-path", "-j2"]
            env = dict(os.environ, MICROPYPATH=str(upstream / "testlib"))
        for case in cases:
            if not Path(str(case) + ".exp").is_file():
                sys.exit(f"Missing {case}.exp")
        run = subprocess.run(
            [sys.executable, args.micropython / "tests/run-tests.py", *options, "-r", results, *cases],
            env=env, timeout=60,
        )
        if (args.raw and not args.hardware_profile) or run.returncode not in (0, 1):
            return run.returncode

        return check_results(cases, results, sound, bindings)


if __name__ == "__main__":
    sys.exit(main())
