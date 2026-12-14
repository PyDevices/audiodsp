// Ported from CircuitPython's shared-module/synthio/__init__.c (upstream repo:
// https://github.com/adafruit/circuitpython, MIT): the block clock, and
// reading a block input against it. The clock is the one piece of state here,
// and there must be only one in a program: a block compares its last tick to
// it to know whether its value is still good.
//
// SPDX-FileCopyrightText: Copyright (c) 2021 Artyom Skrobov
// SPDX-FileCopyrightText: Copyright (c) 2023 Jeff Epler for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#include "audiocore/block.h"

#define MP_PI MICROPY_FLOAT_CONST(3.14159265358979323846)

static synthio_block_clock_t block_clock;

synthio_block_clock_t *synthio_block_clock(void) {
    return &block_clock;
}

void shared_bindings_synthio_lfo_tick(uint32_t sample_rate, uint16_t num_samples) {
    mp_float_t recip_sample_rate = MICROPY_FLOAT_CONST(1.) / sample_rate;
    block_clock.rate_scale = num_samples * recip_sample_rate;
    block_clock.W_scale = (2 * MP_PI) * recip_sample_rate;
    block_clock.tick++;
}

mp_float_t synthio_block_slot_get(synthio_block_slot_t *slot) {
    if (mp_obj_is_float(slot->obj)) {
        return mp_obj_get_float(slot->obj);
    }

    synthio_block_base_t *block = MP_OBJ_TO_PTR(slot->obj);
    if (block->last_tick == block_clock.tick) {
        return block->value;
    }

    block->last_tick = block_clock.tick;
    const synthio_block_proto_t *p = MP_OBJ_TYPE_GET_SLOT(mp_obj_get_type(slot->obj), protocol);
    mp_float_t value;
    p->tick(slot->obj, &value);
    block->value = value;
    return value;
}
