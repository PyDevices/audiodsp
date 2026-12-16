# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""CircuitPython-compatible Freeverb streaming effect."""

from array import array as _array

import _audiodsp

from audiofilters import _Effect
from audiofilters import _FilterChain
from audiofilters import _mix_down
from audiofilters import _sat16
from audiofilters import _value


class Freeverb(_Effect):
    __slots__ = ("roomsize", "damp", "mix",)

    _process_silence = True

    def __init__(self, *, roomsize=None, damp=None, pre_filter=None, post_filter=None, mix=None, buffer_size=512, sample_rate=8000, bits_per_sample=16, samples_signed=True, channel_count=1):
        if not samples_signed: raise ValueError("Freeverb requires signed samples")
        if bits_per_sample != 16: raise ValueError("bits_per_sample must be 16")
        self.roomsize = 0.5 if roomsize is None else roomsize
        self.damp = 0.5 if damp is None else damp
        self.mix = 0.5 if mix is None else mix
        self._init_format(buffer_size=buffer_size, sample_rate=sample_rate, bits_per_sample=bits_per_sample, samples_signed=samples_signed, channel_count=channel_count)
        # One bank of combs and all-passes per channel. CircuitPython 10.3.0
        # allocated the right-channel bank and then ran both channels
        # through the left one; upstream fixed that in 6dddbda87
        # (11.0.0-alpha.1), and so does this.
        banks = 2 if self.channel_count == 2 else 1
        self._banks = banks
        self._comb = _array("h", (0 for _ in range(11024 * banks)))
        self._comb_indices = _array("I", (0 for _ in range(8 * banks)))
        self._comb_filters = _array("h", (0 for _ in range(8 * banks)))
        self._allpass = _array("h", (0 for _ in range(1563 * banks)))
        self._allpass_indices = _array("I", (0 for _ in range(4 * banks)))
        self.pre_filter = pre_filter
        self.post_filter = post_filter

    def _reset_state(self):
        self._pre_filter.reset()
        self._post_filter.reset()

    @property
    def pre_filter(self):
        return self._pre_filter.obj

    @pre_filter.setter
    def pre_filter(self, value):
        self._pre_filter = _FilterChain(value)

    @property
    def post_filter(self):
        return self._post_filter.obj

    @post_filter.setter
    def post_filter(self, value):
        self._post_filter = _FilterChain(value)

    def _process_filtered(self, data, roomsize, damp, mix):
        samples = memoryview(data).cast("h")
        # The filter lane stays fixed for a run even in stereo. The bank
        # starts on the left each run and alternates with every sample.
        channel = len(samples) % self.channel_count
        output = _array("h", [0]) * len(samples)
        if self._pre_filter:
            for index, sample in enumerate(samples):
                output[index] = self._pre_filter.process(channel, sample)
            data = output
        effects = _audiodsp.freeverb_s16(
            data, self._comb, self._comb_indices, self._comb_filters,
            self._allpass, self._allpass_indices, roomsize, damp, mix,
            self._banks, True,
        )
        mix *= 2.0
        dry = int(min(2.0 - mix, 1.0) * 32767)
        wet = int(min(mix, 1.0) * 32767)
        for index, effect in enumerate(memoryview(effects).cast("h")):
            effect = self._post_filter.process(channel, effect)
            word = _sat16(samples[index] * dry, 15) + _sat16(effect * 30 * wet, 15)
            output[index] = _mix_down(word)
        return output.tobytes()

    def _process(self, data):
        if not data:
            return data
        from synthio import _advance_blocks
        _advance_blocks(self.sample_rate,
                        len(data) // (self.channel_count * 2))
        roomsize = min(1.0, max(0.0, _value(self.roomsize)))
        damp = min(1.0, max(0.0, _value(self.damp)))
        mix = min(1.0, max(0.0, _value(self.mix)))
        if self._pre_filter or self._post_filter:
            self._pre_filter.tick(self.sample_rate)
            self._post_filter.tick(self.sample_rate)
            return self._process_filtered(data, roomsize, damp, mix)
        return _audiodsp.freeverb_s16(
            data, self._comb, self._comb_indices, self._comb_filters,
            self._allpass, self._allpass_indices, roomsize, damp, mix,
            self._banks,
        )


__all__ = ("Freeverb",)
