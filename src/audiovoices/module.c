// audiovoices module table.
//
// SPDX-License-Identifier: MIT

#include "py/obj.h"

#include "audiofm/Patch.h"
#include "audiofm/Synth.h"
#include "audiomodal/Bank.h"
#include "audiooscillator/Oscillator.h"
#include "audiosampler/SampleBuffer.h"
#include "audiosampler/Sampler.h"
#include "audiosampler/SamplerVoice.h"
#include "cp_compat/audiodsp_build.h"
#include "audiovoices/voices.h"

static const mp_rom_map_elem_t audiovoices_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audiovoices) },
    AUDIODSP_BUILD_GLOBALS,
    #ifndef AUDIODSP_NATIVE_MODULE
    { MP_ROM_QSTR(MP_QSTR_Note), MP_ROM_PTR(&audiovoices_note_type) },
    { MP_ROM_QSTR(MP_QSTR_Synthesizer), MP_ROM_PTR(&audiovoices_synthesizer_type) },
    #endif

    { MP_ROM_QSTR(MP_QSTR_Sampler), MP_ROM_PTR(&audiosampler_sampler_type) },
    { MP_ROM_QSTR(MP_QSTR_SamplerVoice),
      MP_ROM_PTR(&audiosampler_samplervoice_type) },
    { MP_ROM_QSTR(MP_QSTR_SampleBuffer),
      MP_ROM_PTR(&audiosampler_samplebuffer_type) },
    // The block size, the two ceilings and the three loop modes, so a reader
    // writes a SoundFont's sampleModes value straight in. The CPython wrapper
    // exports the same six names.
    { MP_ROM_QSTR(MP_QSTR_FRAMES), MP_ROM_INT(AUDIODSP_SAMPLER_FRAMES) },
    { MP_ROM_QSTR(MP_QSTR_MAX_FRAMES),
      MP_ROM_INT(AUDIODSP_SAMPLER_MAX_FRAMES) },
    { MP_ROM_QSTR(MP_QSTR_SAMPLER_MAX_VOICES),
      MP_ROM_INT(AUDIODSP_SAMPLER_MAX_VOICES) },
    { MP_ROM_QSTR(MP_QSTR_LOOP_NONE), MP_ROM_INT(AUDIODSP_SAMPLER_LOOP_NONE) },
    { MP_ROM_QSTR(MP_QSTR_LOOP_FOREVER),
      MP_ROM_INT(AUDIODSP_SAMPLER_LOOP_FOREVER) },
    { MP_ROM_QSTR(MP_QSTR_LOOP_UNTIL_RELEASE),
      MP_ROM_INT(AUDIODSP_SAMPLER_LOOP_UNTIL_RELEASE) },

    { MP_ROM_QSTR(MP_QSTR_Oscillator),
      MP_ROM_PTR(&audiooscillator_oscillator_type) },
    { MP_ROM_QSTR(MP_QSTR_SAW), MP_ROM_INT(AUDIODSP_OSCILLATOR_SAW) },
    { MP_ROM_QSTR(MP_QSTR_PULSE), MP_ROM_INT(AUDIODSP_OSCILLATOR_PULSE) },
    { MP_ROM_QSTR(MP_QSTR_TRIANGLE),
      MP_ROM_INT(AUDIODSP_OSCILLATOR_TRIANGLE) },
    { MP_ROM_QSTR(MP_QSTR_SINE), MP_ROM_INT(AUDIODSP_OSCILLATOR_SINE) },

    { MP_ROM_QSTR(MP_QSTR_Bank), MP_ROM_PTR(&audiomodal_bank_type) },
    // The block size, the ceiling and the decay bounds, so Python-side code
    // can size a bank and clamp a mode table without hard-coding any of
    // them. The CPython wrapper exports the same four names.
    //
    // The two decay bounds are in MILLISECONDS and are integers, where
    // `set_mode` takes seconds as a float. That looks inconsistent and is
    // deliberate: a float in a module table needs a `mp_obj_float_t` in ROM,
    // and both bounds are exact integers of milliseconds, so the conversion
    // has no rounding to get wrong and the constant costs nothing.
    { MP_ROM_QSTR(MP_QSTR_MAX_MODES), MP_ROM_INT(AUDIODSP_MODAL_MAX_MODES) },
    { MP_ROM_QSTR(MP_QSTR_MIN_DECAY_MS), MP_ROM_INT(1) },
    { MP_ROM_QSTR(MP_QSTR_MAX_DECAY_MS), MP_ROM_INT(30000) },

    { MP_ROM_QSTR(MP_QSTR_Synth), MP_ROM_PTR(&audiofm_synth_type) },
    { MP_ROM_QSTR(MP_QSTR_Patch), MP_ROM_PTR(&audiofm_patch_type) },
    { MP_ROM_QSTR(MP_QSTR_Operator), MP_ROM_PTR(&audiofm_operator_type) },
    { MP_ROM_QSTR(MP_QSTR_FM_MAX_VOICES), MP_ROM_INT(AUDIODSP_FM_MAX_VOICES) },
};
static MP_DEFINE_CONST_DICT(audiovoices_module_globals,
    audiovoices_module_globals_table);

const mp_obj_module_t audiovoices_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&audiovoices_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_audiovoices, audiovoices_module);
