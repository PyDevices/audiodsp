# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check that the native modules play the same samples as the built-in ones.

    python tests/natmod/verify_native.py --mpy-dir ../micropython \\
        --built-in path/to/micropython-with-audiodsp --stock path/to/micropython

Builds every native module for this computer with `natmod/build.py`, then runs
each parity probe twice: on a unix MicroPython with audiodsp compiled in, and on
one without it that loads the `.mpy` files. Every line the two print has to
match. Both interpreters need the same float type, which on unix is double.

Use `--without-vorbis` in place of `--stock` to compare decoded PCM with
audiocore built in and only audiovorbis loaded from an .mpy file.

With `--fault`, one comb filter in the native `audiofreeverb` is a sample too
long and the first decoded sample of each `audiomp3` and `audiovorbis` block is
nudged by a bit, and the check has to fail.
"""

import argparse
import concurrent.futures
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROBES = ROOT / "tests" / "parity"
# What natmod/build.py builds, and what it doesn't yet. A probe that uses one of
# the second kind is skipped.
NATIVE = (
    "audiocore", "synthio", "audiomixer", "audiofilters", "audiodelays", "audiofreeverb", "audiospeed",
    "audiospace", "audiotone", "audioutility", "audiovoices",
    "audiomp3", "audiovorbis",
)
NOT_NATIVE = re.compile(
    r'^\s*(?:(?:import|from)\b.*\b|MODULE = .*")'
    r"(audioanalysis|audiopump|audiograph)\b", re.M)


def build(source, mpy_dir, out, jobs, modules):
    """Build the selected native modules from `source` and return their folder."""
    subprocess.run(
        [sys.executable, str(source / "natmod" / "build.py"), "--mpy-dir", str(mpy_dir),
         "--arch", "x64", "--out", str(out), "-j", str(jobs), *modules], check=True, timeout=900)
    return out / "x64"


def with_fault(scratch):
    """Copy the sources and plant the reverb and decoder faults."""
    copy = scratch / "source"
    for folder in ("natmod", "src", "third_party"):
        shutil.copytree(ROOT / folder, copy / folder)
    for item in ("DEPENDENCIES.lock", "patches", "scripts"):
        os.symlink(ROOT / item, copy / item)
    if (ROOT / ".deps").is_dir():
        os.symlink(ROOT / ".deps", copy / ".deps")
    shutil.copy(ROOT / "VERSION", copy)
    faults = (
        (copy / "src" / "shared" / "audiodsp_freeverb.c", "{1116, 1188,", "{1117, 1188,"),
        (copy / "src" / "shared" / "audiodsp_vorbis.c",
         "return got / (long)((size_t)v->channels * sizeof(int16_t));",
         "pcm[0] ^= 1; return got / (long)((size_t)v->channels * sizeof(int16_t));"),
        (copy / "src" / "audiomp3" / "MP3Decoder.c",
         "self->samples_decoded += frame_buffer_size_bytes / sizeof(int16_t);",
         "buffer[0] ^= 1; self->samples_decoded += frame_buffer_size_bytes / sizeof(int16_t);"),
    )
    for file, before, after in faults:
        text = file.read_text()
        if text.count(before) != 1:
            raise SystemExit(f"{file.name} has changed: the fault no longer fits")
        file.write_text(text.replace(before, after))
    return copy


def run(micropython, probe, native=None):
    """Run a probe and return its exit code, output and errors."""
    path = [ROOT, ROOT / "lib", ROOT / "tests" / "support", ROOT / "tests" / "vendor"]
    env = dict(os.environ, MICROPYPATH=":".join(str(p) for p in ([native] if native else []) + path))
    extra = ["--no-pump"] if probe.name == "vorbis_probe.py" else []
    got = subprocess.run([str(micropython), "-X", "heapsize=64M", str(probe), *extra],
                         cwd=ROOT, env=env, capture_output=True, timeout=300)
    return got.returncode, got.stdout, got.stderr


def first_difference(want, got):
    """Show the first line two outputs don't share."""
    for a, b in itertools.zip_longest(want.decode().splitlines(), got.decode().splitlines()):
        if a != b:
            return "%.120r, not %.120r" % (b, a)
    return "only the exit code"


def compare(built_in, stock, native, jobs):
    """Run every probe on both interpreters, and count what matched."""
    probes, skipped, failed, matched = [], [], [], 0
    for probe in sorted(PROBES.glob("*_probe.py")):
        needs = NOT_NATIVE.search(probe.read_text())
        if needs:
            skipped.append("%s uses %s" % (probe.name, needs.group(1)))
        else:
            probes.append(probe)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        pairs = pool.map(lambda p: (p, run(built_in, p), run(stock, p, native)), probes)
        for probe, want, got in pairs:
            if want[0] or not want[1]:
                failed.append("%s doesn't run with the modules built in: %s" % (probe.name, (want[1] + want[2]).decode()[-300:]))
            elif want[:2] != got[:2]:
                failed.append("%s differs (exit %d): %s" % (probe.name, got[0], first_difference(want[1], got[1])))
            else:
                matched += 1
    return matched, skipped, failed


def compare_vorbis(built_in, without_vorbis, native, scratch):
    """Compare PCM from built-in audiocore with either decoder."""
    check = """
import sys
sys.path[:] = []
import audiocore
try:
    import audiovorbis
except ImportError:
    pass
else:
    raise AssertionError("audiovorbis is already built in")
"""
    env = dict(os.environ, MICROPYPATH="")
    subprocess.run([without_vorbis, "-c", check], env=env, check=True, timeout=10)

    fixture = PROBES / "fixtures" / "vorbis_stereo.ogg"
    probe = PROBES / "vorbis_decode.py"
    renders = []
    for interpreter, label, path in ((built_in, "built-in", ""), (without_vorbis, "native", str(native))):
        pcm = scratch / f"{label}.raw"
        result = subprocess.run([interpreter, probe, fixture, pcm], env=dict(env, MICROPYPATH=path),
                                capture_output=True, timeout=30)
        if result.returncode:
            print(f"FAILED: {label} Vorbis decode: {(result.stdout + result.stderr).decode().strip()}")
            return 1
        renders.append((result.stdout.strip(), pcm.read_bytes()))

    (want_info, want_pcm), (got_info, got_pcm) = renders
    if not want_pcm or want_info != got_info or want_pcm != got_pcm:
        first = next((i for i, (want, got) in enumerate(zip(want_pcm, got_pcm)) if want != got),
                     min(len(want_pcm), len(got_pcm)))
        print(f"FAILED: native Vorbis PCM differs at byte {first} "
              f"(built-in {len(want_pcm)} bytes, native {len(got_pcm)} bytes; {want_info!r} vs {got_info!r})")
        return 1
    print(f"Native Vorbis with built-in audiocore matches: {len(got_pcm)} PCM bytes "
          f"(rate, channels, frames: {got_info.decode()})")
    return 0


def main():
    """Parse the command line, build, and compare."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mpy-dir", type=Path, help="the MicroPython checkout both were built from")
    parser.add_argument("--built-in", type=Path, required=True, help="a unix MicroPython with audiodsp compiled in")
    runtime = parser.add_mutually_exclusive_group(required=True)
    runtime.add_argument("--stock", type=Path, help="a unix MicroPython without audiodsp")
    runtime.add_argument("--without-vorbis", type=Path, help="a unix MicroPython with audiodsp except audiovorbis")
    parser.add_argument("--native-vorbis", type=Path, help="a prebuilt audiovorbis.mpy for --without-vorbis")
    parser.add_argument("--fault", action="store_true", help="plant a fault, which has to be caught")
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 1,
                        help="number of compiler jobs and probe pairs to run concurrently")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.native_vorbis:
        if not args.without_vorbis or args.fault:
            parser.error("--native-vorbis requires --without-vorbis and a file that already contains any planted fault")
    elif not args.mpy_dir:
        parser.error("--mpy-dir is required when building native modules")
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        if args.without_vorbis:
            native = scratch / "vorbis"
            native.mkdir()
            if args.native_vorbis:
                mpy = args.native_vorbis
            else:
                source = with_fault(scratch) if args.fault else ROOT
                mpy = build(source, args.mpy_dir.resolve(), scratch / "out", args.jobs,
                            ("audiovorbis",)) / "audiovorbis.mpy"
            shutil.copyfile(mpy, native / "audiovorbis.mpy")
            return compare_vorbis(args.built_in.resolve(), args.without_vorbis.resolve(), native, scratch)
        source = with_fault(scratch) if args.fault else ROOT
        native = build(source, args.mpy_dir.resolve(), scratch / "out", args.jobs, NATIVE)
        matched, skipped, failed = compare(args.built_in.resolve(), args.stock.resolve(), native, args.jobs)
        if not args.fault:
            gc_probe = ROOT / "tests" / "natmod" / "gc_decode_probe.py"
            code, out, err = run(args.stock.resolve(), gc_probe, native)
            if code != 0:
                failed.append("%s failed (exit %d): %s" % (
                    gc_probe.name, code, (out + err).decode()[-300:]))
    for line in skipped:
        print("skipped:", line)
    for line in failed:
        print("FAILED:", line)
    print("%d probes match, %d differ, %d skipped" % (matched, len(failed), len(skipped)))
    return 1 if failed or not matched else 0


if __name__ == "__main__":
    sys.exit(main())
