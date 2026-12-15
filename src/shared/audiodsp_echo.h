// Runtime-neutral 16-bit echo delay line.
// SPDX-License-Identifier: MIT

#pragma once

#include "shared/audiodsp_synth_dsp.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint32_t left_position;
    uint32_t right_position;
} audiodsp_echo_positions_t;

// A shifted head reads the current cell even when it crosses no boundary.
// Keep the number of writes before wrapping so a whole lap still writes.
typedef struct {
    int16_t *line;
    uint32_t length;
    uint32_t index;
    uint32_t remaining;
} audiodsp_echo_cursor_t;

static inline int16_t audiodsp_echo_begin(audiodsp_echo_cursor_t *cursor,
    int16_t *line, uint32_t length, uint32_t *position, uint32_t rate, bool shifted) {
    cursor->line = line;
    cursor->length = length;
    if (shifted) {
        uint32_t next = *position + rate;
        cursor->index = *position >> 8;
        cursor->remaining = next < *position ? 0 : (next >> 8) - cursor->index;
        *position = next % (length << 8);
    } else {
        cursor->index = *position;
        cursor->remaining = 1;
        *position = *position + 1 < length ? *position + 1 : 0;
    }
    return line[cursor->index];
}

static inline int16_t *audiodsp_echo_next_cell(audiodsp_echo_cursor_t *cursor) {
    if (cursor->remaining == 0) return NULL;
    cursor->remaining--;
    int16_t *cell = &cursor->line[cursor->index];
    if (++cursor->index == cursor->length) cursor->index = 0;
    return cell;
}

static inline int16_t audiodsp_echo_mix_down(int32_t word) {
    return audiodsp_mix_down_sample(word, 0x0fffffff / (32768 * 2 - 28000),
        -28000, 28000);
}

typedef int16_t (*audiodsp_echo_filter_t)(void *context, uint8_t channel, int16_t word);

void audiodsp_echo_process_s16(int16_t *output, const int16_t *input,
    size_t sample_count, int16_t *delay_buffer,
    uint32_t delay_samples_per_channel, uint32_t maximum_samples_per_channel,
    uint32_t rate, double decay, double mix, bool frequency_shift,
    uint8_t channel_count, audiodsp_echo_positions_t *positions,
    audiodsp_echo_filter_t filter, void *context);

