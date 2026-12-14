// audioanalysis module table.
//
// SPDX-License-Identifier: MIT

#include "py/obj.h"
#include "py/runtime.h"

#include "audiofeatures/Frontend.h"
#include "audiometer/Meter.h"
#include "cp_compat/audiodsp_build.h"
#include "shared/audiodsp_features.h"
#include "shared/audiodsp_meter.h"

static const mp_rom_map_elem_t audioanalysis_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audioanalysis) },
    AUDIODSP_BUILD_GLOBALS,

    { MP_ROM_QSTR(MP_QSTR_Frontend), MP_ROM_PTR(&audiofeatures_frontend_type) },
    { MP_ROM_QSTR(MP_QSTR_FEATURE_SIZE), MP_ROM_INT(AUDIODSP_FEATURES_SIZE) },
    { MP_ROM_QSTR(MP_QSTR_SAMPLE_RATE), MP_ROM_INT(AUDIODSP_FEATURES_RATE) },
    { MP_ROM_QSTR(MP_QSTR_STEP_MS), MP_ROM_INT(AUDIODSP_FEATURES_STEP_MS) },
    { MP_ROM_QSTR(MP_QSTR_quantize), MP_ROM_PTR(&audiofeatures_quantize_obj) },

    { MP_ROM_QSTR(MP_QSTR_Meter), MP_ROM_PTR(&audiometer_meter_type) },
    { MP_ROM_QSTR(MP_QSTR_MAX_BANDS), MP_ROM_INT(AUDIODSP_METER_MAX_BANDS) },
    { MP_ROM_QSTR(MP_QSTR_db_byte), MP_ROM_PTR(&audiometer_db_byte_obj) },
};
static MP_DEFINE_CONST_DICT(audioanalysis_module_globals,
    audioanalysis_module_globals_table);

const mp_obj_module_t audioanalysis_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&audioanalysis_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_audioanalysis, audioanalysis_module);
