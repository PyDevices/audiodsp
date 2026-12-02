# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Our two hand-written bindings per module must expose the same surface.

audiodsp carries each of its nine own modules twice: `src/<module>/*.c` binds it
for MicroPython, and `src/circuitpython/shared-bindings/<module>/*.c`
binds it for the patched CircuitPython build. They are separate files with
separate locals dicts, and until this file existed nothing held them to each
other.

**Three changes drifted in one day.** On 2026-09-09 `gain_smooth_ms`
(audiodsp#61), `feedback_gain_corrected` (audiodsp#62) and `Convolver.latency`
(audiodsp#44) all went into the MicroPython binding and not the CircuitPython
one, and `deinit()` on thirteen node types (audiodsp#58/#60/#63) did the same -
so three closed issues were closed on two of three targets. Every one was found
by the *first* three-way `verify_dsp` run rather than by a check, which is
audiodsp#75. Three in a day is a pattern, and the fourth is cheaper to prevent
than to find.

## What this compares, and what it deliberately does not

It reads the `MP_QSTR_` keys out of every locals dict in both bindings and
requires the sets to match, type for type. That catches a method or property
added to one side and not the other, which is what all four instances were.

It does not compare *behaviour* - two bindings can expose the same names and do
different things. That is `verify_dsp`'s job: every target renders the probes
identically. Nor does it compare argument lists, which are not in the locals
dict. Both are worth having and neither is here; this is the cheap half that
would have caught every instance so far.

`AUDIOSAMPLE_FIELDS` is a macro rather than a key, so its presence is compared
as a name of its own: a binding that dropped it would lose `sample_rate`,
`bits_per_sample` and `channel_count` in one line without any key changing.
"""

import glob
import os
import re

import _audiodsp
import importlib
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

#: The fourteen modules that are ours. Upstream CircuitPython has no counterpart to
#: any of them, which is why we carry two bindings rather than one.
MODULES = ("audiobiquad", "audioconvolve", "audiodynamics", "audioecho",
           "audioladder", "audiomath", "audiomodal", "audiooscillator",
           "audioroute", "audiosampler", "audioshaper", "audioverb",
           "audiovorbis", "audiograph")

#: Types that are not audio nodes, so the deinit rule below is not theirs.
#: `audiograph.Graph` is never played and never pulled: it renders into a
#: buffer its caller owns, holds nothing another object reads, and is freed by
#: the collector like any other object.
NOT_NODES = {"audiograph_graph"}

#: Both spellings are in use: audiodsp's MicroPython bindings mostly say
#: `_locals_table` and the CircuitPython ones `_locals_dict_table`. A regex that
#: knew only one of them matched nothing on one side and reported every type as
#: "only in CircuitPython" - which looked like a catastrophic finding and was a
#: broken pattern.
TABLE = re.compile(
    r"static const mp_rom_map_elem_t\s+(\w+?)_locals(?:_dict)?_table\[\]\s*"
    r"=\s*\{(.*?)\n\};", re.DOTALL)
KEY = re.compile(r"MP_ROM_QSTR\(MP_QSTR_(\w+)\)")


def surfaces(paths, skip):
    """`{type prefix: set of exposed names}` across a binding's source files."""
    found = {}
    for path in sorted(paths):
        if os.path.basename(path) == skip:
            continue
        text = pathlib.Path(path).read_text()
        for match in TABLE.finditer(text):
            keys = set(KEY.findall(match.group(2)))
            if "AUDIOSAMPLE_FIELDS" in match.group(2):
                keys.add("<AUDIOSAMPLE_FIELDS>")
            found[match.group(1)] = keys
    return found


def micropython_surfaces(module):
    return surfaces(glob.glob(str(ROOT / "src" / module / "*.c")), "module.c")


def circuitpython_surfaces(module):
    return surfaces(
        glob.glob(str(ROOT / "src" / "circuitpython" / "shared-bindings"
                      / module / "*.c")), "__init__.c")


class TheTwoBindingsExposeTheSameSurface(unittest.TestCase):

    def test_the_tables_are_found_at_all(self):
        """A control, because the failure mode of this file is a regex that
        matches nothing and then agrees with itself. Both sides must yield the
        twenty types.

        The count is deliberately a literal rather than a comparison of the two
        sides against each other: a node added to one binding and not the other
        would make both sides agree on thirteen and this test is what says how
        many there are meant to be. It went from fourteen to fifteen when
        `audioshaper.SampleHold` landed (audiodsp#97), and to sixteen with
        `audioroute.Port` -- which is the first node the live-audio-path
        spike added, and the first one whose two bindings differ on
        purpose: the MicroPython copy takes the pump lock around `play()`
        and `deinit()` and the CircuitPython copy has no lock to take.
        The surface is the same, which is all this file compares. Seventeen
        with `audiovorbis.VorbisDecoder`, whose two bindings differ the same
        way. Twenty with `audiosampler.SampleBuffer`, twenty-one with
        `audiooscillator.Oscillator`, twenty-two with `audiograph.Graph`."""
        micropython = {}
        circuitpython = {}
        for module in MODULES:
            micropython.update(micropython_surfaces(module))
            circuitpython.update(circuitpython_surfaces(module))
        self.assertEqual(len(micropython), 22, sorted(micropython))
        self.assertEqual(len(circuitpython), 22, sorted(circuitpython))

    def test_every_type_exists_on_both_sides(self):
        for module in MODULES:
            with self.subTest(module=module):
                micropython = set(micropython_surfaces(module))
                circuitpython = set(circuitpython_surfaces(module))
                self.assertEqual(
                    micropython, circuitpython,
                    "a type bound on one target and not the other: "
                    "MicroPython only %s, CircuitPython only %s"
                    % (sorted(micropython - circuitpython),
                       sorted(circuitpython - micropython)))

    #: Names MicroPython's binding has alone, by type. A Graph's finaliser
    #: gives back memory a driver handed it (`mem_alloc_graph`), which only
    #: the MicroPython binding ever takes.
    MICROPYTHON_ONLY = {"audiograph_graph": {"__del__"}}

    def test_every_type_exposes_the_same_names(self):
        """The one that would have caught all four of the day's instances."""
        for module in MODULES:
            micropython = micropython_surfaces(module)
            circuitpython = circuitpython_surfaces(module)
            for name in sorted(set(micropython) & set(circuitpython)):
                with self.subTest(type=name):
                    alone = self.MICROPYTHON_ONLY.get(name, set())
                    # The control: an exemption for a name that isn't there is stale.
                    self.assertLessEqual(alone, micropython[name])
                    self.assertEqual(
                        micropython[name] - alone, circuitpython[name],
                        "%s exposes different names on the two targets: "
                        "MicroPython only %s, CircuitPython only %s"
                        % (name,
                           sorted(micropython[name] - circuitpython[name]),
                           sorted(circuitpython[name] - micropython[name])))

    def test_every_node_type_has_deinit_on_both_sides(self):
        """Named rather than implied, because it is the instance that let three
        closed issues be closed on two targets of three."""
        for module in MODULES:
            for label, surface in (("MicroPython", micropython_surfaces(module)),
                                   ("CircuitPython",
                                    circuitpython_surfaces(module))):
                for name, keys in sorted(surface.items()):
                    if name in NOT_NODES:
                        continue
                    with self.subTest(target=label, type=name):
                        self.assertIn("deinit", keys)
                        self.assertIn("__enter__", keys)
                        self.assertIn("__exit__", keys)



class TheCircuitPythonRingIsThePumpsRing(unittest.TestCase):
    """`audiopump.Ring` and `audiopump.DriftResampler` are bound twice too: `src/audiopump/audiopump_ring.c`
    for MicroPython, where the pump pulls it, and
    `src/circuitpython/shared-bindings/audiopump/Ring.c` for
    CircuitPython, where the board's audio output does. The point of the
    CircuitPython one is that a producer written against either runs on both,
    so the two must expose the same names. DriftResampler is the same: its
    MicroPython binding is `src/audiopump/audiopump_drift.c`.

    It is held here by name rather than through `MODULES`, because the rest of
    MicroPython's `audiopump` (the pump itself, `Events`) has no
    CircuitPython counterpart on purpose. `Tap` has one binding that both
    build, `src/audiopump/audiopump_tap.c`, so there is nothing to compare. `from_usb` is MicroPython's only:
    it needs a USB device stack that streams into a C sink, which
    CircuitPython's does not."""

    MICROPYTHON_ONLY = {"from_usb"}

    def test_the_two_rings_expose_the_same_names(self):
        micropython = surfaces([str(ROOT / "src" / "audiopump" / "audiopump_ring.c"),
                                str(ROOT / "src" / "audiopump" / "audiopump_drift.c")], "")
        circuitpython = circuitpython_surfaces("audiopump")
        # The control: both tables are found, so agreement means something.
        both = ["audiopump_driftresampler", "audiopump_ring"]
        self.assertEqual(sorted(micropython), both)
        self.assertEqual(sorted(circuitpython), both)
        self.assertIn("write", circuitpython["audiopump_ring"])
        self.assertIn("target", circuitpython["audiopump_driftresampler"])
        self.assertEqual(
            micropython["audiopump_ring"] - self.MICROPYTHON_ONLY,
            circuitpython["audiopump_ring"])
        self.assertEqual(micropython["audiopump_driftresampler"],
                         circuitpython["audiopump_driftresampler"])

    def test_the_circuitpython_module_carries_the_ring_resampler_and_tap(self):
        source = (ROOT / "src" / "circuitpython" / "shared-bindings"
                  / "audiopump" / "__init__.c").read_text()
        table = re.search(r"globals_table\[\]\s*=\s*\{(.*?)\n\};", source, re.DOTALL)
        self.assertIsNotNone(table)
        # The key of each entry, not its value: `__name__`'s value is a qstr too.
        keys = re.findall(r"\{\s*MP_ROM_QSTR\(MP_QSTR_(\w+)\)", table.group(1))
        self.assertEqual(sorted(keys), ["DriftResampler", "Ring", "Tap", "__name__"])

    def test_the_circuitpython_build_compiles_it(self):
        glue = (ROOT / "circuitpython.mk").read_text()
        modules = re.search(r"AUDIODSP_CP_MODULES :=(.*?)\n\n", glue, re.DOTALL)
        self.assertIsNotNone(modules)
        self.assertIn("audiopump", modules.group(1).split())

class EveryModuleSaysWhichAudiodspItIs(unittest.TestCase):
    """audiodsp#55: a firmware has to be able to name the audiodsp it was built
    from, and `os.uname().version` answers for MicroPython only.

    The point of testing it here rather than trusting nine edits: a module added
    later, or one whose globals table is rewritten, fails this instead of
    shipping unmarked. That was the actual failure mode -- on 2026-09-09 a
    firmware built from a throwaway source tree during a pin move could not be
    attributed to any commit, because nothing in it recorded one.

    Upstream's modules are not checked here. `audiocore`, `audiomp3`,
    `audiopump` and `synthio` carry the marker too, so a firmware with only
    those can still be attributed; the other upstream modules stay as
    CircuitPython has them.

    **The CircuitPython spike bindings are also excluded, on purpose.** They
    have the same globals-table shape and could carry the marker, but the CP
    build has no `-DAUDIODSP_*` plumbing and does not need any: that binary is a
    local comparison artifact, not shipped firmware, and its exact bytes are
    already pinned with written provenance in
    `tests/test_voice_ceiling_consistency.py`. This is a scope decision and not
    an instance of the drift audiodsp#75 is about -- that issue is about
    functional surface (a method or an option present on one binding and not the
    other), and build metadata is not that.
    """

    #: The one line each module.c carries; see src/cp_compat/audiodsp_build.h.
    MARKER = "AUDIODSP_BUILD_GLOBALS"

    def test_every_one_of_our_modules_carries_the_marker(self):
        for module in MODULES:
            with self.subTest(module=module):
                source = (ROOT / "src" / module / "module.c").read_text()
                self.assertIn(
                    self.MARKER, source,
                    "%s/module.c does not expose __version__/__revision__, so a "
                    "firmware built with it cannot be attributed" % module)

    def test_the_python_twins_answer_the_same_way(self):
        for module in MODULES:
            with self.subTest(module=module):
                twin = importlib.import_module(module)
                self.assertEqual(twin.__version__, _audiodsp.__version__)
                self.assertEqual(twin.__revision__, _audiodsp.__revision__)

    def test_upstream_modules_are_left_alone(self):
        """The control: this suite must not pass by marking everything."""
        for module in ("audiodelays", "audiofilters", "audiomixer"):
            with self.subTest(module=module):
                source = (ROOT / "src" / module / "module.c").read_text()
                self.assertNotIn(self.MARKER, source)

    def test_the_version_is_not_a_placeholder(self):
        """`__version__` comes from the VERSION file and is always available."""
        self.assertNotEqual(_audiodsp.__version__, "0.0.0+unknown")

    def test_the_revision_is_real_when_the_build_could_know_it(self):
        """`unknown` is a real answer for a wheel, and a bug in a checkout build.

        `__revision__` identifies a BUILD; `__version__` identifies a RELEASE.
        A published wheel is built by `python -m build`, which builds from an
        unpacked sdist with no `.git`, so `git describe` cannot run and the
        honest answer is `unknown` -- the version already names that artifact
        exactly. Firmware and in-place builds do run from a checkout, and that is
        the case audiodsp#55 needed: attributing a board digest to a commit.

        So this asserts the value only when the extension under test was built
        from this checkout, and skips otherwise. It cost a red release run
        (v0.4.0, every OS and Python) by asserting the value unconditionally --
        CI installs a wheel, so `unknown` was correct there and the test was
        wrong.
        """
        try:
            described = subprocess.run(
                ["git", "-C", str(ROOT), "describe", "--always", "--dirty",
                 "--abbrev=7"],
                capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout, so no revision is knowable")
        if not described:
            self.skipTest("git described nothing")
        # Built in place, or installed from a wheel elsewhere? "Elsewhere" is
        # not the same as "outside the checkout": `.gitignore` blesses a venv
        # per worktree (`.venv-*/`) and clean-build.yml makes a `.ci-venv` in
        # the checkout, so an INSTALLED wheel routinely lands under ROOT and
        # `is_relative_to(ROOT)` alone called it an in-place build. An
        # extension inside site-packages is installed however deep in the tree
        # that site-packages happens to sit.
        built = pathlib.Path(_audiodsp.__file__).resolve()
        installed = any(part in ("site-packages", "dist-packages")
                        for part in built.parts)
        try:
            in_tree = built.is_relative_to(ROOT.resolve())
        except AttributeError:                      # Python < 3.9
            in_tree = str(ROOT.resolve()) in str(built)
        if not in_tree or installed:
            self.skipTest("_audiodsp was installed, not built from this tree; "
                          "`unknown` is correct for a wheel")
        # NOT an equality check against `described`. The revision is compiled in,
        # so it names the commit the extension was BUILT at, and goes stale the
        # moment anything is committed after it -- an equality bar would fail on
        # every commit until someone rebuilt, which trains people to ignore it.
        # What is worth asserting is that the mechanism produced something.
        self.assertNotEqual(_audiodsp.__revision__, "unknown")
        self.assertTrue(_audiodsp.__revision__.strip())


if __name__ == "__main__":
    unittest.main()
