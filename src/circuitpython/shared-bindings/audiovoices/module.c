// audiovoices module table.
//
// SPDX-License-Identifier: MIT

#include <stdint.h>

#include "py/obj.h"
#include "py/runtime.h"

#include "audiofm/Patch.h"
#include "audiofm/Synth.h"
#include "cp_compat/audiodsp_build.h"
#include "audiovoices/voices.h"
#include "shared-bindings/audiomodal/Bank.h"
#include "shared-bindings/audiooscillator/Oscillator.h"
#include "shared-bindings/audiosampler/SampleBuffer.h"
#include "shared-bindings/audiosampler/Sampler.h"
#include "shared-bindings/audiosampler/SamplerVoice.h"

//| """Generate audio from samples, oscillators, resonators and FM voices."""

//| FRAMES: int
//| """Frames in one output block by default (256)."""
//|
//| MAX_FRAMES: int
//| """The most frames a block may carry (1024)."""
//|
//| SAMPLER_MAX_VOICES: int
//| """The most voices one Sampler may carry (128)."""
//|
//| LOOP_NONE: int
//| """Play to the end of the buffer and stop (SoundFont sampleModes 0)."""
//|
//| LOOP_FOREVER: int
//| """Loop ``[loop_start, loop_end)`` until released or stopped (1)."""
//|
//| LOOP_UNTIL_RELEASE: int
//| """Loop while held; on release, play on past the loop to the end (3)."""
//|

//| SAW: int
//| PULSE: int
//| TRIANGLE: int
//| SINE: int
//|
//| FM_MAX_VOICES: int
//| """The maximum polyphony of the six-operator FM synth."""

static const mp_rom_map_elem_t audiovoices_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audiovoices) },
    AUDIODSP_BUILD_GLOBALS,
    { MP_ROM_QSTR(MP_QSTR_Note), MP_ROM_PTR(&audiovoices_note_type) },
    { MP_ROM_QSTR(MP_QSTR_Synthesizer), MP_ROM_PTR(&audiovoices_synthesizer_type) },

    { MP_ROM_QSTR(MP_QSTR_Sampler), MP_ROM_PTR(&audiosampler_sampler_type) },
    { MP_ROM_QSTR(MP_QSTR_SamplerVoice),
      MP_ROM_PTR(&audiosampler_samplervoice_type) },
    { MP_ROM_QSTR(MP_QSTR_SampleBuffer),
      MP_ROM_PTR(&audiosampler_samplebuffer_type) },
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
