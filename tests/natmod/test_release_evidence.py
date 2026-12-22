# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check native release asset and evidence validation."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "natmod"))
import build  # noqa: E402
import release_evidence as evidence  # noqa: E402


class ReleaseEvidenceTest(unittest.TestCase):
    def test_compiler_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.h"
            tool = build.Toolchain("x64", Path(tmp), None, Path(tmp))
            tool.includes = ["-include", str(config)]
            definitions = "\n".join(f"#define MICROPY_OBJ_REPR_{c} {n}" for n, c in enumerate("ABCD"))
            for letter in "ABCD":
                config.write_text(definitions + f"\n#define MICROPY_OBJ_REPR MICROPY_OBJ_REPR_{letter}\n")
                self.assertEqual(tool.object_repr_probe(), f"enum {{ NATMOD_OBJECT_REPR_{letter} }};\n")
            for invalid in ("", "MISSING_NAME", "9"):
                config.write_text(definitions + (f"\n#define MICROPY_OBJ_REPR {invalid}\n" if invalid else "\n"))
                with self.assertRaises(build.BuildError):
                    tool.object_repr_probe()

    def test_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            asset = Path(tmp) / "audiocore-x64.mpy"
            asset.write_bytes(b"M\x06\x03payload")
            sidecar = Path(str(asset) + ".json")
            record = {"asset": asset.name, "sha256": hashlib.sha256(asset.read_bytes()).hexdigest(), "object_repr": "A"}
            sidecar.write_text(json.dumps(record))
            evidence.validate(asset, b"M\x06\x03")
            for key, value in (("asset", "other.mpy"), ("sha256", "0" * 64), ("object_repr", "Z")):
                sidecar.write_text(json.dumps({**record, key: value}))
                with self.assertRaises(ValueError):
                    evidence.validate(asset, b"M\x06\x03")
            sidecar.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                evidence.validate(asset, b"wrong")
            asset.write_bytes(b"M\x06\x03changed")
            with self.assertRaises(ValueError):
                evidence.validate(asset, b"M\x06\x03")
            sidecar.unlink()
            with self.assertRaises(FileNotFoundError):
                evidence.validate(asset, b"M\x06\x03")


if __name__ == "__main__":
    unittest.main()
