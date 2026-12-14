// audiospace.FeedbackDelay -- MicroPython bindings over the runtime-neutral
// delay in shared/audiodsp_feedback_delay.c.
//
// A separate class rather than arguments on `audiodelays.Echo`, deliberately.
// `Echo` is CircuitPython's, and an argument added to audiodsp's copy of it
// would not exist on a stock board -- so a `TapeDelay` written against it
// would silently be a different effect there. A module of ours either installs
// whole, as a user C module, or is absent and says so on import.
//
// SPDX-License-Identifier: MIT

#pragma once

#include <stdint.h>

#include "audiocore/__init__.h"
#include "py/obj.h"
#include "shared/audiodsp_feedback_delay.h"

typedef struct {
    audiosample_base_t base;
    mp_obj_t source;
    // The `wow_shape` table, kept here so the collector can see it: the
    // config borrows the samples and nothing else references the object.
    mp_obj_t wow_shape;
    // The table the read head still follows while a new one waits for the
    // wow depth to ramp to zero (`state.wow_shape_playing`), kept alive the
    // same way until the swap.
    mp_obj_t wow_shape_playing;
    audiodsp_feedback_delay_config_t config;
    audiodsp_feedback_delay_state_t state;
    int16_t buffer[AUDIODSP_FEEDBACK_DELAY_FRAMES * 2];
    // Source frames fetched but not yet consumed, carried across output
    // blocks.
    const int16_t *pending;
    uint32_t pending_frames;
    // The source handed its last buffer with GET_BUFFER_DONE; it is let
    // go of once that buffer is used up.
    bool source_done;
} audioecho_feedback_delay_obj_t;

extern const mp_obj_type_t audioecho_feedback_delay_type;
