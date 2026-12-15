// Byte reads for the MicroPython and CircuitPython audioutility bindings.
//
// SPDX-License-Identifier: MIT

#pragma once

#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"

#if AUDIODSP_CIRCUITPYTHON
#include "shared-bindings/audiocore/__init__.h"
#include "shared-module/audiocore/__init__.h"
#else
#include "audiocore/__init__.h"
#endif

static mp_obj_t audioutility_get_buffer(size_t n_args, const mp_obj_t *args) {
    audiosample_base_t *sample = audiosample_check(args[0]);
    audiosample_check_for_deinit(sample);
    bool single = n_args > 1 && mp_obj_is_true(args[1]);
    uint8_t channel = n_args > 2 ? (uint8_t)mp_obj_get_int(args[2]) : 0;
    uint8_t *buffer = NULL;
    uint32_t length = 0;
    audioio_get_buffer_result_t status = audiosample_get_buffer(args[0],
        single, channel, &buffer, &length);

    mp_obj_t result[2] = { mp_obj_new_int_from_uint(status), mp_const_none };
    if (status != GET_BUFFER_ERROR) {
        // A writer may keep the suffix across pulls that reuse the source's
        // storage. Copy the bytes before handing the block to Python.
        uint8_t *copy;
        if (single && sample->channel_count > 1) {
            // The protocol offsets the pointer to the selected channel but
            // reports the whole interleaved length. A contiguous copy from
            // the right channel would read past the last frame.
            size_t width = sample->bits_per_sample / 8;
            size_t stride = width * sample->channel_count;
            size_t frames = length / stride;
            length = frames * width;
            copy = m_malloc(length);
            for (size_t i = 0; i < frames; i++) {
                memcpy(copy + i * width, buffer + i * stride, width);
            }
        } else {
            copy = m_malloc(length);
            if (length) {
                memcpy(copy, buffer, length);
            }
        }
        result[1] = mp_obj_new_memoryview('B', length, copy);
    }
    return mp_obj_new_tuple(2, result);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audioutility_get_buffer_obj, 1, 3,
    audioutility_get_buffer);

static mp_obj_t audioutility_reset_buffer(size_t n_args, const mp_obj_t *args) {
    audiosample_check_for_deinit(audiosample_check(args[0]));
    bool single = n_args > 1 && mp_obj_is_true(args[1]);
    uint8_t channel = n_args > 2 ? (uint8_t)mp_obj_get_int(args[2]) : 0;
    audiosample_reset_buffer(args[0], single, channel);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audioutility_reset_buffer_obj, 1, 3,
    audioutility_reset_buffer);

static mp_obj_t audioutility_get_structure(mp_obj_t sample_in) {
    audiosample_base_t *sample = audiosample_check(sample_in);
    audiosample_check_for_deinit(sample);
    bool single_buffer, samples_signed;
    uint32_t max_buffer_length;
    uint8_t spacing;
    audiosample_get_buffer_structure(sample, false, &single_buffer, &samples_signed,
        &max_buffer_length, &spacing);
    mp_obj_t result[4] = {
        mp_obj_new_int_from_uint(single_buffer),
        mp_obj_new_int_from_uint(samples_signed),
        mp_obj_new_int_from_uint(max_buffer_length),
        mp_obj_new_int_from_uint(spacing),
    };
    return mp_obj_new_tuple(4, result);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioutility_get_structure_obj, audioutility_get_structure);
