// audiospace module table.
//
// SPDX-License-Identifier: MIT

#include <stdint.h>

#include "py/obj.h"
#include "py/runtime.h"

#include "audiodelays/Flanger.h"
#include "cp_compat/audiodsp_build.h"
#include "shared-bindings/audioconvolve/Convolver.h"
#include "shared-bindings/audioecho/FeedbackDelay.h"
#include "shared-bindings/audioverb/Tank.h"

//| """Add delay, reverberation and impulse responses to audio."""

static const mp_rom_map_elem_t audiospace_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audiospace) },
    AUDIODSP_BUILD_GLOBALS,

    { MP_ROM_QSTR(MP_QSTR_Flanger), MP_ROM_PTR(&audiospace_flanger_type) },
    { MP_ROM_QSTR(MP_QSTR_FeedbackDelay),
      MP_ROM_PTR(&audioecho_feedback_delay_type) },

    { MP_ROM_QSTR(MP_QSTR_Tank), MP_ROM_PTR(&audioverb_tank_type) },

    { MP_ROM_QSTR(MP_QSTR_Convolver),
      MP_ROM_PTR(&audioconvolve_convolver_type) },
    // The block size and the ceiling, so Python-side code can size a
    // convolver in partitions without hard-coding either. The CPython
    // wrapper exports the same two names.
    { MP_ROM_QSTR(MP_QSTR_FRAMES), MP_ROM_INT(AUDIODSP_CONVOLVE_FRAMES) },
    { MP_ROM_QSTR(MP_QSTR_MAX_PARTITIONS),
      MP_ROM_INT(AUDIODSP_CONVOLVE_MAX_PARTITIONS) },
};
static MP_DEFINE_CONST_DICT(audiospace_module_globals,
    audiospace_module_globals_table);

const mp_obj_module_t audiospace_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&audiospace_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_audiospace, audiospace_module);
