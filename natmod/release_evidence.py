# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Validate native release assets and their evidence."""

import hashlib
import json
from pathlib import Path


def validate(asset, header):
    asset = Path(asset)
    data = asset.read_bytes()
    record = json.loads(Path(str(asset) + ".json").read_text(encoding="utf-8"))
    expected = {"asset": asset.name, "sha256": hashlib.sha256(data).hexdigest(),
                "object_repr": record.get("object_repr")}
    if data[:3] != header or record != expected or record["object_repr"] not in ("A", "B", "C", "D"):
        raise ValueError(f"{asset}: invalid native release evidence or header")
