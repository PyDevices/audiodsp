// Ported from CircuitPython's shared-bindings+shared-module/audiodelays/
// Flanger.{h,c} (upstream repo: https://github.com/adafruit/circuitpython,
// MIT). Merged into one header/source pair -- see audiomixer/Mixer.h for
// why this port doesn't keep the shared-bindings/shared-module split.
//
// SPDX-FileCopyrightText: Copyright (c) 2026 Tim Cocks for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#pragma once

#include "py/obj.h"

#include "cp_compat/ramp_bindings.h"
#include "shared/audiodsp_flanger.h"

extern const mp_obj_type_t audiodelays_flanger_type;
extern const mp_obj_type_t audiospace_flanger_type;

typedef struct {
    audiosample_base_t base;
    synthio_block_slot_t min_delay_ms;
    synthio_block_slot_t rate;
    synthio_block_slot_t depth;
    synthio_block_slot_t feedback;
    synthio_block_slot_t mix;

    uint32_t max_delay_ms;
    mp_float_t sample_ms;
    bool invert;

    int8_t *buffer[2];
    uint8_t last_buf_idx;
    uint32_t buffer_len;

    uint8_t *sample_remaining_buffer;
    uint32_t sample_buffer_length;

    bool loop;
    bool more_data;

    int16_t *delay_buffer;
    uint32_t delay_buffer_frames;
    audiodsp_flanger_state_t flanger;
    // Not upstream: the frames a mix move walks over (Flanger.mix_ramp).
    uint32_t mix_ramp;

    mp_obj_t sample;
} audiodelays_flanger_obj_t;
