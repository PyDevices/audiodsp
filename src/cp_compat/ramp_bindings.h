// The ramped Mixer and Flanger use the host's sample and block protocols.
// SPDX-License-Identifier: MIT

#pragma once

#if AUDIODSP_CIRCUITPYTHON
#include "shared-bindings/audiocore/__init__.h"
#include "shared-module/audiocore/__init__.h"
#include "shared/runtime/context_manager_helpers.h"

#if AUDIODSP_HAS_AUDIOCORE_LOCK
#define audiodsp_pump_lock_acquire audiocore_lock
#define audiodsp_pump_lock_release audiocore_unlock
#else
#define audiodsp_pump_lock_acquire() ((void)0)
#define audiodsp_pump_lock_release() ((void)0)
#endif

#if CIRCUITPY_SYNTHIO
#include "shared-module/synthio/block.h"
#else
// Boards without synthio still take numeric controls.
#include <math.h>
#include "py/runtime.h"

#define SYNTHIO_MAX_DUR (256)
typedef struct {
    mp_obj_t obj;
} synthio_block_slot_t;

static inline void synthio_block_assign_slot(mp_obj_t obj,
    synthio_block_slot_t *slot, qstr name) {
    slot->obj = mp_obj_new_float(obj == mp_const_none ? 0 : mp_obj_get_float(obj));
}

static inline mp_float_t synthio_block_slot_get_limited(synthio_block_slot_t *slot,
    mp_float_t lo, mp_float_t hi) {
    mp_float_t value = mp_obj_get_float(slot->obj);
    return MIN(MAX(value, lo), hi);
}

static inline int32_t synthio_block_slot_get_scaled(synthio_block_slot_t *slot,
    mp_float_t lo, mp_float_t hi) {
    return (int32_t)MICROPY_FLOAT_C_FUN(round)(
        synthio_block_slot_get_limited(slot, lo, hi) * 32768);
}

#define shared_bindings_synthio_lfo_tick(rate, frames) ((void)0)
#endif
#else
#include "audiocore/__init__.h"
#include "audiocore/block.h"
#include "cp_compat/argcheck.h"
#include "cp_compat/context_manager_helpers.h"
#include "shared/audiodsp_pump_lock.h"
#endif
