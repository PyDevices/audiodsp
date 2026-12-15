// Ported from CircuitPython's shared-bindings/audiomixer/Mixer.h and
// shared-module/audiomixer/Mixer.h (upstream repo:
// https://github.com/adafruit/circuitpython, MIT), merged into one file
// (this port doesn't keep CP's shared-bindings/shared-module split).
//
// SPDX-FileCopyrightText: Copyright (c) 2018 Scott Shawcroft
// SPDX-FileCopyrightText: Copyright (c) 2018 Scott Shawcroft for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#pragma once

#include "py/obj.h"
#include "py/objtuple.h"

#include "cp_compat/ramp_bindings.h"

typedef struct {
    audiosample_base_t base;
    uint32_t *first_buffer;
    uint32_t *second_buffer;
    uint32_t len; // in words
    bool use_first_buffer;

    uint32_t read_count;
    uint32_t left_read_count;
    uint32_t right_read_count;

    uint8_t voice_count;
    // True while this mixer is inside its own get_buffer. A graph that leads
    // back into the mixer (Mixer -> Port -> Mixer) is refused at the second
    // entry rather than mixing a voice the outer pull is still using
    // (audiodsp#178).
    bool in_pull;
    // Not upstream: how many frames a voice's level or pan move takes, in a
    // straight line, instead of waiting for a zero crossing. 0, the default,
    // is CircuitPython's behaviour. See docs/dev/upstream-record.md,
    // "A level ramp on Mixer voices".
    uint32_t level_ramp;
    mp_obj_tuple_t *voice_tuple;
    mp_obj_t voice[];
} audiomixer_mixer_obj_t;

extern const mp_obj_type_t audiomixer_mixer_type;
extern const mp_obj_type_t audioutility_mixer_type;
