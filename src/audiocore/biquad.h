// Ported from CircuitPython's shared-module/synthio/Biquad.h (upstream repo:
// https://github.com/adafruit/circuitpython, MIT). What a filter chain needs
// to run a synthio.Biquad: its layout, its protocol, and the two kernel calls.
// It is here rather than in synthio so that audiofilters, audiodelays and
// audiofreeverb can take a Biquad without linking against synthio.
//
// SPDX-FileCopyrightText: Copyright (c) 2023 Jeff Epler for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#pragma once

#include "py/obj.h"

#include "audiocore/block.h"
#include "shared/audiodsp_biquad.h"

typedef struct synthio_biquad synthio_biquad_t;

typedef enum {
    SYNTHIO_LOW_PASS, SYNTHIO_HIGH_PASS, SYNTHIO_BAND_PASS, SYNTHIO_NOTCH,
    // filters beyond this line use the "A" parameter (in addition to f0 and Q)
    SYNTHIO_PEAKING_EQ, SYNTHIO_LOW_SHELF, SYNTHIO_HIGH_SHELF
} synthio_filter_mode;

struct synthio_biquad {
    mp_obj_base_t base;
    synthio_filter_mode mode;
    synthio_block_slot_t f0, Q, A;
    mp_float_t cached_W0, cached_Q, cached_A;
    // CircuitPython's coefficients, and nothing else. audiodsp#77,
    // 2026-09-09: a node CircuitPython also has renders CircuitPython's bytes,
    // so there is one coefficient set here rather than two. The widened
    // fixed-point kernel this file used to carry alongside is now reached only
    // through `audiotone.Biquad`, which is ours.
    audiodsp_biquad_cp_coefficients_t coefficients;
};

typedef audiodsp_biquad_state_t biquad_filter_state;

// What synthio.Biquad answers to, under MP_QSTR_synthio_biquad. Ask for it
// with mp_proto_get_exact: the struct above is read straight out of the
// object, which a Python subclass's instance doesn't hold.
typedef struct {
    MP_PROTOCOL_HEAD;
    // Work out the coefficients for this block, if an input has changed.
    void (*tick)(mp_obj_t obj);
} synthio_biquad_proto_t;

static inline void synthio_biquad_filter_reset(biquad_filter_state *st) {
    // All four state words, not upstream 10.3.0's `x` only. Fixed on
    // CircuitPython main by 8a3deace5c; see audiodsp_biquad.c.
    audiodsp_biquad_reset(st);
}

static inline int32_t synthio_biquad_filter_sample(mp_obj_t self_in, biquad_filter_state *st, int32_t input) {
    synthio_biquad_t *self = MP_OBJ_TO_PTR(self_in);
    return audiodsp_biquad_cp_sample(&self->coefficients, st, input);
}
