# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Check that the installed macOS wheel renders audio."""

import platform

import audiocore
import synthio


def main() -> None:
    synth = synthio.Synthesizer(sample_rate=8000)
    synth.press(69)
    status, samples = audiocore.get_buffer(synth)
    assert status == 1 and samples.format == "h" and len(samples) == 256
    low, high = min(samples), max(samples)
    assert low < 0 < high, (low, high)
    print(f"Python {platform.python_version()} {platform.machine()}: "
          f"rendered {len(samples)} samples, min={low}, max={high}")


if __name__ == "__main__":
    main()
