// Ported from CircuitPython's shared-bindings/synthio/Biquad.h and
// shared-module/synthio/Biquad.h (upstream repo:
// https://github.com/adafruit/circuitpython, MIT), merged into one file.
//
// SPDX-FileCopyrightText: Copyright (c) 2023 Jeff Epler for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#pragma once

#include "py/obj.h"

#include "audiocore/biquad.h"

extern const mp_obj_type_t synthio_biquad_type_obj;
extern const mp_obj_type_t synthio_filter_mode_type;

mp_obj_t common_hal_synthio_biquad_get_A(synthio_biquad_t *self);
void common_hal_synthio_biquad_set_A(synthio_biquad_t *self, mp_obj_t A);

mp_obj_t common_hal_synthio_biquad_get_Q(synthio_biquad_t *self);
void common_hal_synthio_biquad_set_Q(synthio_biquad_t *self, mp_obj_t Q);

mp_obj_t common_hal_synthio_biquad_get_frequency(synthio_biquad_t *self);
void common_hal_synthio_biquad_set_frequency(synthio_biquad_t *self, mp_obj_t frequency);

synthio_filter_mode common_hal_synthio_biquad_get_mode(synthio_biquad_t *self);

mp_obj_t common_hal_synthio_biquad_new(synthio_filter_mode mode);

void common_hal_synthio_biquad_tick(mp_obj_t self_in);
void synthio_biquad_filter_samples(mp_obj_t self_in, biquad_filter_state *st, int32_t *buffer, size_t n_samples);
