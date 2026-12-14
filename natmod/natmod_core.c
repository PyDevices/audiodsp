// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// The functions an effects module takes from audiocore, under their own names,
// each passed on through audiocore's table. The modules' sources call them as
// they do in firmware.

#include "shared/audiodsp_core_api.h"
#include "shared/audiodsp_pump_lock.h"

// In the module's own memory, which a soft reset frees along with the module,
// so it can't outlive the table it points to.
static const audiodsp_core_api_t *core;

void natmod_core_find(void) {
    core = module_api_require(MP_QSTR_audiocore, AUDIODSP_CORE_API_VERSION, sizeof(audiodsp_core_api_t));
}

void audiodsp_pump_lock_acquire(void) {
    core->pump_lock_acquire();
}

void audiodsp_pump_lock_release(void) {
    core->pump_lock_release();
}

bool audiodsp_pump_on_pump_thread(void) {
    return core->pump_on_pump_thread();
}

void audiodsp_pump_fault_set(uint32_t code) {
    core->pump_fault_set(code);
}

const audiodsp_port_ops_t *audiodsp_port(void) {
    return core->port();
}

void audiosample_reset_buffer(mp_obj_t sample, bool single_channel_output, uint8_t audio_channel) {
    core->reset_buffer(sample, single_channel_output, audio_channel);
}

audioio_get_buffer_result_t audiosample_get_buffer(mp_obj_t sample, bool single_channel_output,
    uint8_t channel, uint8_t **buffer, uint32_t *buffer_length) {
    return core->get_buffer(sample, single_channel_output, channel, buffer, buffer_length);
}

void shared_bindings_synthio_lfo_tick(uint32_t sample_rate, uint16_t num_samples) {
    core->lfo_tick(sample_rate, num_samples);
}

mp_float_t synthio_block_slot_get(synthio_block_slot_t *slot) {
    mp_float_t value;
    core->block_slot_get(slot, &value);
    return value;
}

synthio_block_clock_t *synthio_block_clock(void) {
    return core->block_clock();
}
