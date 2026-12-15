// SPDX-License-Identifier: MIT

#include "shared/audiodsp_fp_contract.h"

#include "shared/audiodsp_freeverb.h"
#include "shared/audiodsp_synth_dsp.h"

const uint16_t audiodsp_freeverb_comb_sizes[8] =
    {1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617};
const uint16_t audiodsp_freeverb_allpass_sizes[4] = {556, 441, 341, 225};

static inline int16_t bank_step(audiodsp_freeverb_bank_t *bank, int16_t sample,
    int16_t feedback, int16_t damp1, int32_t damp2, bool wide) {
    int16_t reverb_input = audiodsp_sat16(sample * 8738, 17);
    int32_t sum = 0;
    for (size_t i = 0; i < 8; i++) {
        int16_t *buffer = bank->comb[i];
        uint16_t index = bank->comb_index[i];
        int16_t delayed = buffer[index];
        sum += delayed;
        bank->comb_filter[i] = audiodsp_sat16(
            delayed * damp2 + bank->comb_filter[i] * damp1, 15);
        buffer[index] = audiodsp_sat16(reverb_input + audiodsp_sat16(
            bank->comb_filter[i] * feedback, 15), 0);
        if (++index >= audiodsp_freeverb_comb_sizes[i]) index = 0;
        bank->comb_index[i] = index;
    }
    // Eight loud combs can overflow a 32-bit product. The filtered wheel
    // used Python integers here. Divide before narrowing, toward zero.
    int16_t effect = wide
        ? audiodsp_sat16((int32_t)(((int64_t)sum * 31457) / 131072), 0)
        : audiodsp_sat16((int32_t)((uint32_t)sum * 31457u), 17);
    for (size_t i = 0; i < 4; i++) {
        int16_t *buffer = bank->allpass[i];
        uint16_t index = bank->allpass_index[i];
        int16_t delayed = buffer[index];
        buffer[index] = (int16_t)(effect + (delayed >> 1));
        effect = audiodsp_sat16(delayed - effect, 1);
        if (++index >= audiodsp_freeverb_allpass_sizes[i]) index = 0;
        bank->allpass_index[i] = index;
    }
    return effect;
}

int16_t audiodsp_freeverb_step(audiodsp_freeverb_bank_t *bank, int16_t sample,
    int16_t feedback, int16_t damp1, int16_t damp2) {
    return bank_step(bank, sample, feedback, damp1, damp2, false);
}

static void process_banks(int16_t *output, const int16_t *input,
    size_t sample_count, uint32_t channel_count, audiodsp_freeverb_bank_t *banks,
    double roomsize, double damp, double mix, bool filtered) {
    if (roomsize < 0) roomsize = 0; else if (roomsize > 1) roomsize = 1;
    if (damp < 0) damp = 0; else if (damp > 1) damp = 1;
    if (mix < 0) mix = 0; else if (mix > 1) mix = 1;
    int16_t feedback = (int16_t)(roomsize * 9175.04) + 22937;
    int16_t damp1 = (int16_t)(damp * 13107.2);
    // At zero damping the filtered wheel keeps +32768. The native
    // and unfiltered paths have always narrowed it to -32768.
    int32_t damp2 = 32768 - damp1;
    if (filtered) {
        for (size_t i = 0; i < sample_count; i++) {
            size_t channel = channel_count == 2u ? i & 1u : 0;
            int16_t sample = input == NULL ? 0 : input[i];
            output[i] = bank_step(&banks[channel], sample, feedback,
                damp1, damp2, true);
        }
        return;
    }
    mix *= 2;
    int16_t dry = (int16_t)((2 - mix < 1 ? 2 - mix : 1) * 32767);
    int16_t wet = (int16_t)((mix < 1 ? mix : 1) * 32767);
    int32_t pair_scale = 0xfffffff / (32768 * 2 - 28000);
    for (size_t i = 0; i < sample_count; i++) {
        int16_t sample = input == NULL ? 0 : input[i];
        size_t channel = channel_count == 2u ? i & 1u : 0;
        int16_t effect = audiodsp_freeverb_step(&banks[channel], sample,
            feedback, damp1, (int16_t)damp2);
        int32_t word = effect * 30;
        word = audiodsp_sat16(sample * dry, 15) +
            audiodsp_sat16(word * wet, 15);
        output[i] = audiodsp_mix_down_sample(
            word, pair_scale, -28000, 28000);
    }
}

void audiodsp_freeverb_process_s16_banks(int16_t *output, const int16_t *input,
    size_t sample_count, uint32_t channel_count, audiodsp_freeverb_bank_t *banks,
    double roomsize, double damp, double mix) {
    process_banks(output, input, sample_count, channel_count, banks,
        roomsize, damp, mix, false);
}

void audiodsp_freeverb_render_s16(int16_t *output, const int16_t *input,
    size_t sample_count, uint32_t channel_count, int16_t *comb_buffers,
    uint32_t *comb_indices, int16_t *comb_filters, int16_t *allpass_buffers,
    uint32_t *allpass_indices, double roomsize, double damp, double mix,
    bool filtered) {
    channel_count = channel_count == 2u ? 2u : 1u;
    audiodsp_freeverb_bank_t banks[2];
    for (size_t ch = 0; ch < channel_count; ch++) {
        for (size_t i = 0; i < 8; i++) {
            banks[ch].comb[i] = comb_buffers;
            comb_buffers += audiodsp_freeverb_comb_sizes[i];
            banks[ch].comb_index[i] = (uint16_t)comb_indices[ch * 8 + i];
            banks[ch].comb_filter[i] = comb_filters[ch * 8 + i];
        }
        for (size_t i = 0; i < 4; i++) {
            banks[ch].allpass[i] = allpass_buffers;
            allpass_buffers += audiodsp_freeverb_allpass_sizes[i];
            banks[ch].allpass_index[i] = (uint16_t)allpass_indices[ch * 4 + i];
        }
    }
    process_banks(output, input, sample_count, channel_count, banks,
        roomsize, damp, mix, filtered);
    for (size_t ch = 0; ch < channel_count; ch++) {
        for (size_t i = 0; i < 8; i++) {
            comb_indices[ch * 8 + i] = banks[ch].comb_index[i];
            comb_filters[ch * 8 + i] = banks[ch].comb_filter[i];
        }
        for (size_t i = 0; i < 4; i++) {
            allpass_indices[ch * 4 + i] = banks[ch].allpass_index[i];
        }
    }
}

void audiodsp_freeverb_process_s16(int16_t *output, const int16_t *input,
    size_t sample_count, uint32_t channel_count, int16_t *comb_buffers,
    uint32_t *comb_indices, int16_t *comb_filters, int16_t *allpass_buffers,
    uint32_t *allpass_indices, double roomsize, double damp, double mix) {
    audiodsp_freeverb_render_s16(output, input, sample_count, channel_count,
        comb_buffers, comb_indices, comb_filters, allpass_buffers,
        allpass_indices, roomsize, damp, mix, false);
}
