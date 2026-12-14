// Ported from CircuitPython's shared-module/synthio/block.h (upstream
// repo: https://github.com/adafruit/circuitpython, MIT). It lives in audiocore
// here, with the block clock and the two sample helpers the effects share,
// because an effect takes block inputs whether or not synthio is built.
// block.c holds the helpers with no state, and block_clock.c holds the one
// clock every node and every synthio block in the program shares.
//
// The "block input" value protocol: any synthio attribute typed as
// BlockInput (Math.__init__'s inputs, Note.amplitude/bend/panning, LFO
// rate/scale/offset/phase_offset, Biquad.frequency/Q/A, ...) accepts a
// plain float or an object implementing this protocol (Math, LFO), each
// tick-computed once per synthesis block and cached (see
// synthio_global_tick in block_clock.c).
//
// SPDX-FileCopyrightText: Copyright (c) 2023 Jeff Epler for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#pragma once

#include "cp_compat/proto.h"
#include "py/obj.h"

#if defined(__ARM_FEATURE_SAT) && __ARM_FEATURE_SAT
#include <arm_acle.h>
#endif

// The longest stretch, in frames, rendered between two ticks of the clock.
#define SYNTHIO_MAX_DUR (256)

#define SYNTHIO_MIX_DOWN_RANGE_LOW (-28000)
#define SYNTHIO_MIX_DOWN_RANGE_HIGH (28000)
#define SYNTHIO_MIX_DOWN_SCALE(x) (0xfffffff / (32768 * x - SYNTHIO_MIX_DOWN_RANGE_HIGH))

typedef struct synthio_block_base {
    mp_obj_base_t base;
    uint8_t last_tick;
    mp_float_t value;
} synthio_block_base_t;

typedef struct synthio_block_slot {
    mp_obj_t obj;
} synthio_block_slot_t;

// `tick` writes its value through a pointer because the block may be in a
// native module, which can pass floats in other registers than the firmware.
typedef struct {
    MP_PROTOCOL_HEAD;
    void (*tick)(mp_obj_t obj, mp_float_t *value);
} synthio_block_proto_t;

// Update the value inside the lfo slot if the value is an LFO, returning the new value
mp_float_t synthio_block_slot_get(synthio_block_slot_t *block_slot);
// the same, but the output is constrained to be between lo and hi
mp_float_t synthio_block_slot_get_limited(synthio_block_slot_t *block_slot, mp_float_t lo, mp_float_t hi);
// the same, but the output is constrained to be between lo and hi and converted to an integer with 15 fractional bits
int32_t synthio_block_slot_get_scaled(synthio_block_slot_t *block_slot, mp_float_t lo, mp_float_t hi);

// Assign an object (which may be a float or a synthio_block_obj_t) to an block slot
void synthio_block_assign_slot(mp_obj_t obj, synthio_block_slot_t *block_slot, qstr arg_name);
bool synthio_block_assign_slot_maybe(mp_obj_t obj, synthio_block_slot_t *block_slot);
bool synthio_obj_is_block(mp_obj_t obj);

// The block clock. A tick starts a new block: every block input is worked out
// at most once until the next.
typedef struct {
    mp_float_t rate_scale, W_scale;
    uint8_t tick;
} synthio_block_clock_t;
synthio_block_clock_t *synthio_block_clock(void);
// CircuitPython's names for its three parts.
#define synthio_global_rate_scale (synthio_block_clock()->rate_scale)
#define synthio_global_W_scale (synthio_block_clock()->W_scale)
#define synthio_global_tick (synthio_block_clock()->tick)
void shared_bindings_synthio_lfo_tick(uint32_t sample_rate, uint16_t num_samples);

int16_t synthio_mix_down_sample(int32_t sample, int32_t scale);

// cleaner sat16 by http://www.moseleyinstruments.com/
static inline int16_t synthio_sat16(int32_t n, int rshift) {
    // Round towards 0 to avoid recirculating round-off noise.
    n += (n >> 31) & ((1 << rshift) - 1);
    n >>= rshift;
    #if defined(__ARM_FEATURE_SAT) && __ARM_FEATURE_SAT
    return __ssat(n, 16);
    #else
    if (n > 32767) {
        return 32767;
    }
    if (n < -32768) {
        return -32768;
    }
    return n;
    #endif
}
