// audiotone module table.
//
// SPDX-License-Identifier: MIT

#include "py/obj.h"
#include "py/objtuple.h"

#include "audiobiquad/AllPass.h"
#include "audiobiquad/Biquad.h"
#include "audiodynamics/Dynamics.h"
#include "audioladder/Ladder.h"
#include "audioshaper/SampleHold.h"
#include "audioshaper/Waveshaper.h"
#include "cp_compat/audiodsp_build.h"
#include "shared/audiodsp_filter_f32.h"

// The mode numbers as a tuple, so a caller can walk them the way the CPython
// twin's audiotone.MODES is walked.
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
    { MP_ROM_QSTR(MP_QSTR_FRAMES),
      MP_ROM_INT(AUDIODSP_FILTER_F32_FRAMES) },
    { MP_ROM_QSTR(MP_QSTR_MAX_STAGES),
      MP_ROM_INT(AUDIODSP_FILTER_F32_MAX_STAGES) },
    { MP_ROM_QSTR(MP_QSTR_MODES), MP_ROM_PTR(&audiobiquad_modes_tuple) },

    { MP_ROM_QSTR(MP_QSTR_Waveshaper),
      MP_ROM_PTR(&audioshaper_waveshaper_type) },
    // The other half of lo-fi: the waveshaper quantises the value, the hold
    // quantises the time. It is here rather than on `audiospeed.SpeedChanger`
    // because that module is a CircuitPython port -- see SampleHold.h.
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
