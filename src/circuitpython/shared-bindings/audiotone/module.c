// audiotone module table.
//
// SPDX-License-Identifier: MIT

#include <stdint.h>

#include "py/obj.h"
#include "py/runtime.h"

#include "cp_compat/audiodsp_build.h"
#include "shared-bindings/audiobiquad/AllPass.h"
#include "shared-bindings/audiobiquad/Biquad.h"
#include "shared-bindings/audiodynamics/Dynamics.h"
#include "shared-bindings/audioladder/Ladder.h"
#include "shared-bindings/audioshaper/SampleHold.h"
#include "shared-bindings/audioshaper/Waveshaper.h"

//| """Filter, shape and control the dynamics of audio."""

static const mp_rom_obj_tuple_t audiobiquad_modes_tuple = {
    { &mp_type_tuple },
    7,
    {
        MP_ROM_INT(AUDIODSP_BIQUAD_F32_LOW_PASS),
        MP_ROM_INT(AUDIODSP_BIQUAD_F32_HIGH_PASS),
        MP_ROM_INT(AUDIODSP_BIQUAD_F32_BAND_PASS),
        MP_ROM_INT(AUDIODSP_BIQUAD_F32_NOTCH),
        MP_ROM_INT(AUDIODSP_BIQUAD_F32_PEAKING_EQ),
        MP_ROM_INT(AUDIODSP_BIQUAD_F32_LOW_SHELF),
        MP_ROM_INT(AUDIODSP_BIQUAD_F32_HIGH_SHELF),
    },
};

//| DYN_COMPRESS: int
//| """Reduce level above the threshold by ``ratio``, with a soft ``knee_db``."""
//|
//| DYN_LIMIT: int
//| """Hold the level at the threshold."""
//|
//| DYN_EXPAND: int
//| """Push level below the threshold further down, to a floor of -60 dB
//| unless ``depth_db`` names another one."""
//|
//| DYN_GATE: int
//| """Close hard below the threshold, to a floor of -80 dB unless
//| ``depth_db`` names another one. With ``hold_ms`` set it closes through a
//| four-stage envelope instead."""
//|
//| DYN_TRANSIENT: int
//| """Shape attacks and sustains by comparing a fast and a slow detector."""

static const mp_rom_map_elem_t audiotone_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audiotone) },
    AUDIODSP_BUILD_GLOBALS,

    { MP_ROM_QSTR(MP_QSTR_Biquad), MP_ROM_PTR(&audiobiquad_biquad_type) },
    { MP_ROM_QSTR(MP_QSTR_AllPass), MP_ROM_PTR(&audiobiquad_allpass_type) },
    { MP_ROM_QSTR(MP_QSTR_LOW_PASS),
      MP_ROM_INT(AUDIODSP_BIQUAD_F32_LOW_PASS) },
    { MP_ROM_QSTR(MP_QSTR_HIGH_PASS),
      MP_ROM_INT(AUDIODSP_BIQUAD_F32_HIGH_PASS) },
    { MP_ROM_QSTR(MP_QSTR_BAND_PASS),
      MP_ROM_INT(AUDIODSP_BIQUAD_F32_BAND_PASS) },
    { MP_ROM_QSTR(MP_QSTR_NOTCH), MP_ROM_INT(AUDIODSP_BIQUAD_F32_NOTCH) },
    { MP_ROM_QSTR(MP_QSTR_PEAKING_EQ),
      MP_ROM_INT(AUDIODSP_BIQUAD_F32_PEAKING_EQ) },
    { MP_ROM_QSTR(MP_QSTR_LOW_SHELF),
      MP_ROM_INT(AUDIODSP_BIQUAD_F32_LOW_SHELF) },
    { MP_ROM_QSTR(MP_QSTR_HIGH_SHELF),
      MP_ROM_INT(AUDIODSP_BIQUAD_F32_HIGH_SHELF) },
    { MP_ROM_QSTR(MP_QSTR_FRAMES), MP_ROM_INT(AUDIODSP_FILTER_F32_FRAMES) },
    { MP_ROM_QSTR(MP_QSTR_MAX_STAGES),
      MP_ROM_INT(AUDIODSP_FILTER_F32_MAX_STAGES) },
    { MP_ROM_QSTR(MP_QSTR_MODES), MP_ROM_PTR(&audiobiquad_modes_tuple) },

    { MP_ROM_QSTR(MP_QSTR_Waveshaper),
      MP_ROM_PTR(&audioshaper_waveshaper_type) },
    { MP_ROM_QSTR(MP_QSTR_SampleHold),
      MP_ROM_PTR(&audioshaper_samplehold_type) },

    { MP_ROM_QSTR(MP_QSTR_Ladder), MP_ROM_PTR(&audioladder_ladder_type) },

    { MP_ROM_QSTR(MP_QSTR_Dynamics), MP_ROM_PTR(&audiodynamics_dynamics_type) },

    { MP_ROM_QSTR(MP_QSTR_DYN_COMPRESS),
      MP_ROM_INT(AUDIODSP_DYNAMICS_COMPRESS) },
    { MP_ROM_QSTR(MP_QSTR_DYN_LIMIT), MP_ROM_INT(AUDIODSP_DYNAMICS_LIMIT) },
    { MP_ROM_QSTR(MP_QSTR_DYN_EXPAND), MP_ROM_INT(AUDIODSP_DYNAMICS_EXPAND) },
    { MP_ROM_QSTR(MP_QSTR_DYN_GATE), MP_ROM_INT(AUDIODSP_DYNAMICS_GATE) },
    { MP_ROM_QSTR(MP_QSTR_DYN_TRANSIENT),
      MP_ROM_INT(AUDIODSP_DYNAMICS_TRANSIENT) },
};
static MP_DEFINE_CONST_DICT(audiotone_module_globals,
    audiotone_module_globals_table);

const mp_obj_module_t audiotone_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&audiotone_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_audiotone, audiotone_module);
