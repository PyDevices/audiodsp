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
        packages = {
            path.parent.name: json.loads(path.read_text(encoding="utf-8"))
            for path in NATMOD.glob("*/package.json")
        }
        self.assertCountEqual(packages.keys(), build.NATIVE_MODULES)
        loader_archs = set(build.ARCHS) - build.LOADS_AS.keys()
        published_archs = set()
        for module, package in packages.items():
            with self.subTest(module=module):
                native = package["native_release"]
                self.assertEqual(package["stands_in_for"], module)
                self.assertEqual(native["module"], f"{module}.mpy")
                self.assertEqual(native["asset"], f"{module}-{{arch}}.mpy")
                # The index has one build per architecture the loader can distinguish.
                archs = set(native["archs"])
                self.assertCountEqual(native["archs"], archs)
                self.assertLessEqual({"x64", "xtensawin", "rv32imc"}, archs)
                self.assertLessEqual(archs, loader_archs)
                published_archs.update(archs)
                self.assertEqual(native["micropython"], "v1.29.0")
                self.assertEqual(native["mpy"], "6.3")
                deps = [] if module == "audiocore" else [["audiocore", "latest"]]
                if module == "audiovoices":
                    deps.append(["synthio", "latest"])
                self.assertCountEqual(package["deps"], deps)
                for dependency, _ in deps:
                    self.assertLessEqual(archs, set(packages[dependency]["native_release"]["archs"]))
        self.assertEqual(published_archs, loader_archs)
        for arch in build.ARCHS:
            loader = build.LOADS_AS.get(arch, arch)
            selected = {name for name, package in packages.items()
                        if loader in package["native_release"]["archs"]}
            expected = ({"audiocore", "audiovorbis"}
                        if arch in {"armv6m", "armv7emsp"} else set(build.NATIVE_MODULES))
            self.assertEqual(selected, expected, arch)


if __name__ == "__main__":
    unittest.main()
