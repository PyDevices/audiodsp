// audiocore module table. New code (not a port): CircuitPython wires its
// module globals through its own build-time manifest system instead of a
// single registration file like this one.
//
// get_buffer/reset_buffer/get_structure are ported from CircuitPython's
// shared-bindings/audiocore/__init__.c, where they're gated behind
// CIRCUITPY_AUDIOCORE_DEBUG (docs-hidden, off in CP's default config).
// Unconditional here: this is exactly the primitive
// the oracle-diffing test strategy needs -- a Python-level
// way to pull raw PCM out of *any* audiosample (RawSample, WaveFile, and
// every other audiosample-shaped type) without needing a real
// output device or a Mixer wired up yet.
//
// SPDX-FileCopyrightText: Copyright (c) 2017 Scott Shawcroft for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#include <string.h>

#include "audiocore/RawSample.h"
#include "audiocore/WaveFile.h"
#include "audiocore/__init__.h"
#include "cp_compat/audiodsp_build.h"
#include "shared/audiodsp_core_api.h"
#include "shared/audiodsp_pump_lock.h"

#include "py/obj.h"
#ifdef AUDIODSP_NATIVE_MODULE
#include "py/objarray.h"
#endif
#include "py/runtime.h"

// A pump thread cannot raise. Check here before entering the graph.
static audiosample_base_t *audiocore_check(mp_obj_t sample_in) {
    audiosample_base_t *sample = audiosample_check(sample_in);
    audiosample_check_for_deinit(sample);
    return sample;
}

static mp_obj_t audiocore_get_buffer(size_t n_args, const mp_obj_t *args) {
    mp_obj_t sample_in = args[0];
    audiosample_base_t *sample = audiocore_check(sample_in);
    mp_buffer_info_t dest;
    if (n_args == 2) {
        mp_get_buffer_raise(args[1], &dest, MP_BUFFER_WRITE);
    }
    uint8_t *buffer = NULL;
    uint32_t buffer_length = 0;
    audioio_get_buffer_result_t gbr = audiosample_get_buffer(sample_in,
        false, 0, &buffer, &buffer_length);

    mp_obj_t result[2] = { mp_obj_new_int_from_uint(gbr), mp_const_none };

    if (n_args == 2) {
        if (gbr != GET_BUFFER_ERROR && buffer_length > dest.len) {
            mp_raise_ValueError(MP_ERROR_TEXT("buffer too small"));
        }
        if (gbr != GET_BUFFER_ERROR && buffer_length) {
            memmove(dest.buf, buffer, buffer_length);
        }
        result[1] = mp_obj_new_int_from_uint(gbr == GET_BUFFER_ERROR ? 0 : buffer_length);
    } else if (gbr != GET_BUFFER_ERROR) {
        // The view must survive the producer reusing its buffer.
        void *result_buf = m_malloc(buffer_length);
        if (buffer_length) {
            memcpy(result_buf, buffer, buffer_length);
        }
        bool wide = sample->bits_per_sample == 16;
        char format = wide ? (sample->samples_signed ? 'h' : 'H') : (sample->samples_signed ? 'b' : 'B');
        result[1] = mp_obj_new_memoryview(format, wide ? buffer_length / 2 : buffer_length, result_buf);
        #ifdef AUDIODSP_NATIVE_MODULE
        // The native shim wraps a bytearray and drops the sample typecode.
        mp_obj_array_t *view = MP_OBJ_TO_PTR(result[1]);
        view->typecode = format;
        #endif
    }

    return mp_obj_new_tuple(2, result);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audiocore_get_buffer_obj, 1, 2, audiocore_get_buffer);

static mp_obj_t audiocore_get_structure(mp_obj_t sample_in) {
    bool single_buffer, samples_signed;
    uint32_t max_buffer_length;
    uint8_t spacing;

    audiosample_get_buffer_structure_checked(sample_in, false, &single_buffer, &samples_signed, &max_buffer_length, &spacing);
    mp_obj_t result[4] = {
        mp_obj_new_int_from_uint(single_buffer),
        mp_obj_new_int_from_uint(samples_signed),
        mp_obj_new_int_from_uint(max_buffer_length),
        mp_obj_new_int_from_uint(spacing),
    };
    return mp_obj_new_tuple(4, result);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiocore_get_structure_obj, audiocore_get_structure);

static mp_obj_t audiocore_reset_buffer(mp_obj_t sample_in) {
    audiocore_check(sample_in);
    audiosample_reset_buffer(sample_in, false, 0);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiocore_reset_buffer_obj, audiocore_reset_buffer);

static void core_block_slot_get(synthio_block_slot_t *slot, mp_float_t *value) {
    *value = synthio_block_slot_get(slot);
}

static const audiodsp_core_api_t audiocore_api = {
    .head = MODULE_API_HEAD(audiodsp_core_api_t, AUDIODSP_CORE_API_VERSION),
    .pump_lock_acquire = audiodsp_pump_lock_acquire,
    .pump_lock_release = audiodsp_pump_lock_release,
    .pump_on_pump_thread = audiodsp_pump_on_pump_thread,
    .pump_fault_set = audiodsp_pump_fault_set,
    .port = audiodsp_port,
    .reset_buffer = audiosample_reset_buffer,
    .get_buffer = audiosample_get_buffer,
    .lfo_tick = shared_bindings_synthio_lfo_tick,
    .block_slot_get = core_block_slot_get,
    .block_clock = synthio_block_clock,
};
MODULE_API_DEFINE_OBJ(audiocore_api_obj, audiocore_api);

static const mp_rom_map_elem_t audiocore_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audiocore) },
    AUDIODSP_BUILD_GLOBALS,
    { MP_ROM_QSTR(MP_QSTR__api), MP_ROM_PTR(&audiocore_api_obj) },
    { MP_ROM_QSTR(MP_QSTR_RawSample), MP_ROM_PTR(&audioio_rawsample_type) },
    { MP_ROM_QSTR(MP_QSTR_WaveFile), MP_ROM_PTR(&audioio_wavefile_type) },
    { MP_ROM_QSTR(MP_QSTR_get_buffer), MP_ROM_PTR(&audiocore_get_buffer_obj) },
    { MP_ROM_QSTR(MP_QSTR_reset_buffer), MP_ROM_PTR(&audiocore_reset_buffer_obj) },
    { MP_ROM_QSTR(MP_QSTR_get_structure), MP_ROM_PTR(&audiocore_get_structure_obj) },
};
static MP_DEFINE_CONST_DICT(audiocore_module_globals, audiocore_module_globals_table);

const mp_obj_module_t audiocore_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&audiocore_module_globals,
};
MP_REGISTER_MODULE(MP_QSTR_audiocore, audiocore_module);
