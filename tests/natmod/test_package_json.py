# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check that the Vorbis release manifest names native build outputs."""

import json
import sys
import unittest
from pathlib import Path

NATMOD = Path(__file__).resolve().parents[2] / "natmod"
sys.path.insert(0, str(NATMOD))
import build  # noqa: E402


class PackageJson(unittest.TestCase):
    def test_native_release_matches_the_builder(self):
        package = json.loads((NATMOD / "audiovorbis" / "package.json").read_text(encoding="utf-8"))
        native = package["native_release"]
        module = package["stands_in_for"]
        self.assertEqual(module, "audiovorbis")
        self.assertIn(module, build.NATIVE_MODULES)
        self.assertEqual(native["module"], f"{module}.mpy")
        self.assertEqual(native["asset"], f"{module}-{{arch}}.mpy")
        # Publish one build per architecture that MicroPython can distinguish.
        self.assertCountEqual(native["archs"], set(build.ARCHS) - build.LOADS_AS.keys())
        self.assertEqual(native["micropython"], "v1.29.0")
        self.assertEqual(native["mpy"], "6.3")


if __name__ == "__main__":
    unittest.main()
