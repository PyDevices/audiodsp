// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// What a native effects module calls in audiocore. audiocore publishes one
// audiodsp_core_api_t as its `_api` attribute, whether it was compiled into
// the firmware or imported from a .mpy, and module_api.h has the rules.
//
// A function is here because of state that must exist once in a program: the
// pump lock, the loop counter in the pull funnel, the fault register, the
// port's driver and the block clock. A function with no such state isn't: the
// module that needs it compiles its own copy.
//
// No function here takes or returns a float, only a pointer to one. Firmware
// for a RISC-V chip with an FPU passes floats in its float registers, and a
// native module, built for every RISC-V chip, passes them in the others.
#ifndef AUDIODSP_CORE_API_H
#define AUDIODSP_CORE_API_H

#include <stdbool.h>
#include <stdint.h>

#include "audiocore/__init__.h"
#include "audiocore/block.h"
#include "shared/audiodsp_port.h"
#include "shared/module_api.h"

// Raise it for any change other than a new member at the end. It also covers
// the layouts the two sides share: audiosample_base_t, audiosample_p_t,
// synthio_block_clock_t, synthio_block_proto_t and synthio_biquad_t.
#define AUDIODSP_CORE_API_VERSION (1)

typedef struct {
    module_api_head_t head;
    // audiodsp_pump_lock.h
    void (*pump_lock_acquire)(void);
    void (*pump_lock_release)(void);
    bool (*pump_on_pump_thread)(void);
    void (*pump_fault_set)(uint32_t code);
    // audiodsp_port.h: where a module gets memory the port places
    const audiodsp_port_ops_t *(*port)(void);
    // audiocore's funnel: how a node pulls the one behind it
    void (*reset_buffer)(mp_obj_t sample, bool single_channel_output, uint8_t audio_channel);
    audioio_get_buffer_result_t (*get_buffer)(mp_obj_t sample, bool single_channel_output,
        uint8_t channel, uint8_t **buffer, uint32_t *buffer_length);
    // audiocore's block clock, and reading a block input against it
    void (*lfo_tick)(uint32_t sample_rate, uint16_t num_samples);
    void (*block_slot_get)(synthio_block_slot_t *slot, mp_float_t *value);
    synthio_block_clock_t *(*block_clock)(void);
} audiodsp_core_api_t;

#endif // AUDIODSP_CORE_API_H
