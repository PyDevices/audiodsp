// audiopump module table for CircuitPython.
//
// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices

#include "py/obj.h"
#include "py/runtime.h"

#include "shared-bindings/audiopump/__init__.h"
#include "shared-bindings/audiopump/DriftResampler.h"
#include "shared-bindings/audiopump/Ring.h"
#include "audiopump/audiopump_tap.h"

//| """A stream sample your code fills, played by CircuitPython's audio outputs
//|
//| The `audiopump` module has `Ring`: an audio sample you write PCM into from
//| Python, which `audiobusio`, `audioio`, `audiopwmio` and `audiomixer` pull
//| in C as they would any other sample. It lets audio computed in Python, or
//| rendered by a graph of audio nodes, play without a gap. It is not part of
//| CircuitPython upstream; it comes from PyDevices' audiodsp.
//|
//| On MicroPython, audiodsp's `audiopump` also runs the pull loop itself.
//| CircuitPython's outputs already pull, so here the module carries no pump,
//| and code written against `audiopump.Ring` runs on both.
//|
//| `_OfflineRenderer` is private: CircuitPython's `audiodev.pump.OfflineRenderer`
//| uses it to copy a block from any audio sample into a buffer you supply.
//|
//| `DriftResampler` plays a `Ring` filled on another clock (a USB or network
//| stream, a second codec) at the output's rate, steering its ratio so the
//| Ring neither runs dry nor overflows.
//|
//| `Tap` copies what goes out, for `audioanalysis.Meter` and `audioanalysis.Frontend` to read
//| in C. Here it is a sample too: ``tap.play(source)``, then play the tap::
//|
//|     tap = Tap(channel_count=2)
//|     tap.play(synth)
//|     i2s.play(tap)
//|     meter.attach(tap, synth.sample_rate)
//| """

static const mp_rom_map_elem_t audiopump_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audiopump) },
    { MP_ROM_QSTR(MP_QSTR_Ring), MP_ROM_PTR(&audiopump_ring_type) },
    { MP_ROM_QSTR(MP_QSTR__OfflineRenderer), MP_ROM_PTR(&audiopump_offlinerenderer_type) },
    { MP_ROM_QSTR(MP_QSTR_DriftResampler), MP_ROM_PTR(&audiopump_driftresampler_type) },
    { MP_ROM_QSTR(MP_QSTR_Tap), MP_ROM_PTR(&audiopump_tap_type) },
};
static MP_DEFINE_CONST_DICT(audiopump_module_globals, audiopump_module_globals_table);

const mp_obj_module_t audiopump_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&audiopump_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_audiopump, audiopump_module);
