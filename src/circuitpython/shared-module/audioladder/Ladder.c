// audiotone.Ladder for CircuitPython: the buffer plumbing around
// shared/audiodsp_ladder.c. See Ladder.h.
//
// SPDX-License-Identifier: MIT

#include "shared-module/audioladder/Ladder.h"

#include <string.h>

void audioladder_ladder_reset_buffer(audioladder_ladder_obj_t *self,
    bool single_channel_output, uint8_t channel) {
    (void)single_channel_output;
    (void)channel;
    // A host reset clears what this node holds of its own and keeps the
    // source frames it has already taken, the rule CircuitPython's effects
    // follow and the one clear() always had: the source was not reset, so
    // dropping them would skip that much of it.
    // Like audiospace.FeedbackDelay and unlike audiotone.Dynamics, all of its own state goes: a
    // self-oscillating filter restarted with its integrators still charged
    // carries the previous take's tone into the new one.
    audiodsp_ladder_reset(&self->state);
}

audioio_get_buffer_result_t audioladder_ladder_get_buffer(
    audioladder_ladder_obj_t *self, bool single_channel_output,
    uint8_t channel, uint8_t **buffer, uint32_t *buffer_length) {
    (void)single_channel_output;
    (void)channel;
    uint32_t produced = 0;
    while (produced < self->frames) {
        if (self->pending_frames == 0) {
            if (self->source == MP_OBJ_NULL) {
                break;
            }
            uint8_t *raw = NULL;
            uint32_t raw_bytes = 0;
            audioio_get_buffer_result_t result = audiosample_get_buffer(
                self->source, false, 0, &raw, &raw_bytes);
            const uint32_t width = 2u * self->base.channel_count;
            if (result == GET_BUFFER_ERROR || raw == NULL || raw_bytes < width) {
                break;
            }
            self->pending = (const int16_t *)(const void *)raw;
            self->pending_frames = raw_bytes / width;
        }
        uint32_t run = self->frames - produced;
        if (run > self->pending_frames) {
            run = self->pending_frames;
        }
        const int16_t *cutoff = NULL;
        if (self->cutoff != MP_OBJ_NULL) {
            if (self->cutoff_pending_frames == 0) {
                uint8_t *raw = NULL;
                uint32_t raw_bytes = 0;
                audioio_get_buffer_result_t result = audiosample_get_buffer(
                    self->cutoff, false, 0, &raw, &raw_bytes);
                const uint32_t width = 2u * self->cutoff_channels;
                // An input that has run dry counts as zero for this run.
                if (result != GET_BUFFER_ERROR && raw != NULL &&
                    raw_bytes >= width) {
                    self->cutoff_pending = (const int16_t *)(const void *)raw;
                    self->cutoff_pending_frames = raw_bytes / width;
                }
            }
            if (self->cutoff_pending_frames != 0) {
                if (run > self->cutoff_pending_frames) {
                    run = self->cutoff_pending_frames;
                }
                cutoff = self->cutoff_pending;
            }
        }
        if (cutoff == NULL) {
            audiodsp_ladder_process_s16(&self->config, &self->state,
                &self->buffer[produced * self->base.channel_count],
                self->pending, run);
        } else {
            audiodsp_ladder_process_cutoff_s16(&self->config, &self->state,
                &self->buffer[produced * self->base.channel_count],
                self->pending, run, cutoff, self->cutoff_channels);
            self->cutoff_pending += run * self->cutoff_channels;
            self->cutoff_pending_frames -= run;
        }
        self->pending += run * self->base.channel_count;
        self->pending_frames -= run;
        produced += run;
    }
    // A starved chain gets silence rather than a short block: this node sits
    // in the middle of a live graph and never reports itself finished. A
    // self-oscillation stops with the source: the loop is only advanced by
    // frames that arrive.
    if (produced == 0) {
        memset(self->buffer, 0, sizeof(self->buffer));
        produced = self->frames;
    }
    *buffer = (uint8_t *)self->buffer;
    *buffer_length = produced * 2u * self->base.channel_count;
    return GET_BUFFER_MORE_DATA;
}
