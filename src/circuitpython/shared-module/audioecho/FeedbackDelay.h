// audiospace.FeedbackDelay for CircuitPython. See audiodsp's
// src/audioecho/FeedbackDelay.h for the MicroPython twin; the DSP is the same
// shared/audiodsp_feedback_delay.c in both, built into CircuitPython by
// audiodsp's circuitpython.mk.
//
// SPDX-License-Identifier: MIT

#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "py/obj.h"
#include "shared-module/audiocore/__init__.h"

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

void audioecho_feedback_delay_reset_buffer(
    audioecho_feedback_delay_obj_t *self, bool single_channel_output,
    uint8_t channel);
audioio_get_buffer_result_t audioecho_feedback_delay_get_buffer(
    audioecho_feedback_delay_obj_t *self, bool single_channel_output,
    uint8_t channel, uint8_t **buffer, uint32_t *buffer_length);
