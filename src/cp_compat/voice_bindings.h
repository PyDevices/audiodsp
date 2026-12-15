// SPDX-License-Identifier: MIT

#pragma once

#include "py/runtime.h"
#include "py/objtuple.h"
#include "shared/runtime/context_manager_helpers.h"
#include "shared-bindings/util.h"
#include "shared-bindings/audiocore/__init__.h"
#include "shared-bindings/synthio/LFO.h"
#include "shared-bindings/synthio/Note.h"
#include "shared-module/synthio/Note.h"
#include "shared/audiodsp_envelope.h"

// Use CircuitPython's Note, Biquad, Envelope and block clock. Only the
// renderer has a different layout, so give it private names after including
// the board's headers. Its channel count never changes the board's synthio.
#undef CIRCUITPY_SYNTHIO_MAX_CHANNELS
#define CIRCUITPY_SYNTHIO_MAX_CHANNELS (64)
#define synthio_midi_span_t audiovoices_span_t
#define synthio_synth audiovoices_synth
#define synthio_synth_t audiovoices_synth_t
#define synthio_envelope_state_t audiodsp_envelope_state_t
#define synthio_synth_synthesize audiovoices_synthesize
#define synthio_synth_init audiovoices_init
#define synthio_synth_deinit audiovoices_deinit
#define synthio_synth_reset_buffer audiovoices_reset_buffer
#define synthio_synth_parse_waveform audiovoices_parse_waveform
#define synthio_synth_envelope_set audiovoices_envelope_set
#define synthio_synth_envelope_get audiovoices_envelope_get
#define synthio_span_change_note audiovoices_change_note

typedef struct audiovoices_synth audiovoices_synth_t;
void audiovoices_envelope_set(audiovoices_synth_t *synth, mp_obj_t envelope);
mp_obj_t audiovoices_envelope_get(audiovoices_synth_t *synth);

#define SYNTHIO_ENVELOPE_STATE_ATTACK AUDIODSP_ENVELOPE_ATTACK
#define SYNTHIO_ENVELOPE_STATE_RELEASE AUDIODSP_ENVELOPE_RELEASE
