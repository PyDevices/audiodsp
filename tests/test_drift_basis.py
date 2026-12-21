# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check the downsampling coefficient basis and its frequency response."""

import importlib.util
import math
from pathlib import Path
import re
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def coefficients(rate_ratio, max_ppm):
    text = (ROOT / "src/shared/audiodsp_drift_basis.h").read_text()
    arrays = re.findall(r"\{([^}]+)\}", text)
    sinc, window = [np.array([int(x) for x in re.findall(r"-?\d+", a)],
                             dtype=np.float32) for a in arrays]
    phase = np.arange(129, dtype=np.int32)[:, None]
    tap = np.arange(32, dtype=np.int32)[None, :]
    distance = abs((tap - 15) * 128 - phase)
    nyquist = np.float32(np.float32(0.5) * np.float32(rate_ratio) /
                         (np.float32(1) + np.float32(max_ppm) * np.float32(1e-6)))
    cutoff = np.float32(nyquist - np.float32(0.085))
    x = distance.astype(np.float32) * cutoff
    index = x.astype(np.int32)
    row = (sinc[index] + (x - index.astype(np.float32)) *
           (sinc[index + 1] - sinc[index])) * window[distance]
    # C sums in tap order in float32.
    total = np.zeros(129, dtype=np.float32)
    for k in range(32):
        total += row[:, k]
    return row / total[:, None], float(nyquist)


class TestDownsamplingBasis(unittest.TestCase):
    def test_response_at_rate_and_drift_limits(self):
        for ratio in (0.5, 44100 / 48000, 0.99999):
            for ppm in (0, 10000):
                with self.subTest(ratio=ratio, max_ppm=ppm):
                    h, nyquist = coefficients(ratio, ppm)
                    t = np.arange(32)[None, :] - 15 - np.arange(129)[:, None] / 128
                    for frequency, lower, upper in ((nyquist - 0.17, -0.1, 0.1),
                                                    (nyquist, -200, -55)):
                        response = abs((h * np.exp(-2j * math.pi * frequency * t)).sum(axis=1))
                        db = 20 * np.log10(np.maximum(response, 1e-12))
                        self.assertGreater(db.min(), lower)
                        self.assertLess(db.max(), upper)
                    self.assertLess(np.max(abs(h.sum(axis=1) - 1)), 1e-6)
                    for frequency in np.linspace(0, nyquist - 0.17, 33):
                        response = abs((h * np.exp(-2j * math.pi * frequency * t)).sum(axis=1))
                        self.assertGreater(response.min(), 10 ** (-0.1 / 20))
                        self.assertLess(response.max(), 10 ** (0.1 / 20))
                    # Both drift signs put Nyquist at or above this bound.
                    for frequency in np.linspace(nyquist, 0.5, 33):
                        response = abs((h * np.exp(-2j * math.pi * frequency * t)).sum(axis=1))
                        self.assertLess(response.max(), 10 ** (-55 / 20))

    def test_generated_basis_matches(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        try:
            spec = importlib.util.spec_from_file_location("design_drift_basis", ROOT / "tools/design_drift_basis.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual((ROOT / "src/shared/audiodsp_drift_basis.h").read_text(), module.render())
        finally:
            sys.path.pop(0)


if __name__ == "__main__":
    unittest.main()
