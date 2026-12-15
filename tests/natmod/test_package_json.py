# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check that each release manifest names its native builds and dependencies."""

import json
import sys
import unittest
from pathlib import Path

NATMOD = Path(__file__).resolve().parents[2] / "natmod"
sys.path.insert(0, str(NATMOD))
import build  # noqa: E402


class PackageJson(unittest.TestCase):
    def test_native_release_matches_the_builder(self):
        manifests = sorted(NATMOD.glob("*/package.json"))
        self.assertCountEqual([path.parent.name for path in manifests], build.NATIVE_MODULES)
        for path in manifests:
            module = path.parent.name
            with self.subTest(module=module):
                package = json.loads(path.read_text(encoding="utf-8"))
                native = package["native_release"]
                self.assertEqual(package["stands_in_for"], module)
                self.assertEqual(native["module"], f"{module}.mpy")
                self.assertEqual(native["asset"], f"{module}-{{arch}}.mpy")
                # The index has one build per architecture the loader can distinguish.
                self.assertCountEqual(native["archs"], set(build.ARCHS) - build.LOADS_AS.keys())
                self.assertEqual(native["micropython"], "v1.29.0")
                self.assertEqual(native["mpy"], "6.3")
                deps = [] if module == "audiocore" else [["audiocore", "latest"]]
                if module == "audiovoices":
                    deps.append(["synthio", "latest"])
                self.assertCountEqual(package["deps"], deps)


if __name__ == "__main__":
    unittest.main()
