// audiotone.Ladder -- MicroPython bindings over the runtime-neutral filter
// in shared/audiodsp_ladder.c.
//
// A separate class rather than arguments on `audiofilters.Filter`,
// deliberately. `Filter` is CircuitPython's, and an argument added to
// audiodsp's copy of it would not exist on a stock board -- so a `LadderFilter`
// written against it would silently be a different effect there. A module of ours
// either installs whole, as a user C module, or is absent and says so on
// import.
//
// SPDX-License-Identifier: MIT

#pragma once

#include <stdint.h>

#include "audiocore/__init__.h"
#include "py/obj.h"
#include "shared/audiodsp_ladder.h"

typedef struct {
    audiosample_base_t base;
    mp_obj_t source;
    audiodsp_ladder_config_t config;
    audiodsp_ladder_state_t state;
    int16_t buffer[AUDIODSP_LADDER_FRAMES * 2];
    // Source frames fetched but not yet consumed, carried across output
    // blocks.
    const int16_t *pending;
    uint32_t pending_frames;
    // Frames per output block: buffer_size's, at most AUDIODSP_LADDER_FRAMES.
    uint32_t frames;
    // The cutoff input, MP_OBJ_NULL when not connected, and its frames
    // fetched but not yet consumed.
    mp_obj_t cutoff;
    const int16_t *cutoff_pending;
    uint32_t cutoff_pending_frames;
    uint8_t cutoff_channels;
} audioladder_ladder_obj_t;

extern const mp_obj_type_t audioladder_ladder_type;
