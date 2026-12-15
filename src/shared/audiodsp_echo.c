// SPDX-License-Identifier: MIT

#include "shared/audiodsp_fp_contract.h"

#include "shared/audiodsp_echo.h"

void audiodsp_echo_process_s16(int16_t *output, const int16_t *input,
    size_t sample_count, int16_t *delay_buffer,
    uint32_t delay_samples_per_channel, uint32_t maximum_samples_per_channel,
    uint32_t rate, double decay, double mix, bool frequency_shift,
    uint8_t channel_count, audiodsp_echo_positions_t *positions,
    audiodsp_echo_filter_t filter, void *context) {
    const double dry = 2.0 - mix < 1.0 ? 2.0 - mix : 1.0;
    const double wet = mix < 1.0 ? mix : 1.0;
    for (size_t i = 0; i < sample_count; i++) {
        bool right = channel_count == 2 && i % 2 == 1;
        int16_t *line = delay_buffer + (right ? maximum_samples_per_channel : 0);
        uint32_t *position = right ? &positions->right_position : &positions->left_position;
        int32_t sample = input[i];
        audiodsp_echo_cursor_t cursor;
        int16_t echo = audiodsp_echo_begin(&cursor, line, delay_samples_per_channel,
            position, rate, frequency_shift);
        int16_t *cell;
        while ((cell = audiodsp_echo_next_cell(&cursor)) != NULL) {
            int16_t word = audiodsp_echo_mix_down((int32_t)(*cell * decay + sample));
            *cell = filter ? filter(context, right, word) : word;
        }
        output[i] = audiodsp_echo_mix_down((int32_t)(sample * dry + echo * wet));
    }
}
