// audiovoices.Bank. See Bank.h for provenance.
// SPDX-License-Identifier: MIT

#include "audiomodal/Bank.h"

#include <string.h>

#include "cp_compat/context_manager_helpers.h"
#include "py/runtime.h"
#include "shared/audiodsp_pump_lock.h"

// The options `Bank(...)` and `set(...)` accept, paired with the shared DSP's
// enum. `modes`, `sample_rate` and `channel_count` are deliberately absent:
// they size the allocation, so they are applied ahead of this table rather
// than from it, and keyword order stays irrelevant.
typedef struct {
    qstr name;
    audiodsp_modal_option_t option;
} modal_option_name_t;

static const modal_option_name_t modal_option_names[] = {
    { MP_QSTR_mix, AUDIODSP_MODAL_OPT_MIX },
    { MP_QSTR_gain, AUDIODSP_MODAL_OPT_GAIN },
};

// Every option is read and checked into a copy of the config before
// anything the pump reads changes; then the copy goes in with one store
// under the lock. Applied to the running config one option at a time, a
// pull landing between two of them played a block of a resonator bank nobody
// asked for -- a click (audiodsp#109) -- and a bad keyword after a good one
// left the good one applied and raised anyway.
static void modal_apply_kwargs(audiomodal_bank_obj_t *self,
    const mp_map_t *kw, bool live) {
    audiodsp_modal_config_t next = self->config;
    for (size_t i = 0; i < kw->alloc; ++i) {
        if (!mp_map_slot_is_filled(kw, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw->table[i].key);
        if (name == MP_QSTR_sample_rate || name == MP_QSTR_channel_count ||
            name == MP_QSTR_modes) {
            continue;
        }
        float value = (float)mp_obj_get_float(kw->table[i].value);
        bool known = false;
        for (size_t option = 0;
             option < MP_ARRAY_SIZE(modal_option_names); ++option) {
            if (modal_option_names[option].name == name) {
                audiodsp_modal_configure(&next,
                    modal_option_names[option].option, value);
                known = true;
                break;
            }
        }
        if (!known) {
            mp_raise_msg_varg(&mp_type_TypeError,
                MP_ERROR_TEXT("unknown Bank option '%q'"), name);
        }
    }
    // `live` is false from the constructor: nothing can be pulling a node
    // that does not exist yet.
    if (live) {
        audiodsp_pump_lock_acquire();
    }
    // `derived` is the one field the PULL writes -- it finishes the mode
    // coefficients lazily -- so the running value is kept, not the snapshot.
    next.derived = self->config.derived;
    self->config = next;
    if (live) {
        audiodsp_pump_lock_release();
    }
}

static mp_obj_t audiomodal_bank_make_new(const mp_obj_type_t *type,
    size_t n_args, size_t n_kw, const mp_obj_t *all_args) {
    mp_arg_check_num(n_args, n_kw, 0, 0, true);
    mp_map_t kw_map;
    mp_map_init_fixed_table(&kw_map, n_kw, all_args + n_args);

    uint32_t sample_rate = 48000;
    uint32_t channel_count = 2;
    mp_int_t modes = 8;
    for (size_t i = 0; i < kw_map.alloc; ++i) {
        if (!mp_map_slot_is_filled(&kw_map, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw_map.table[i].key);
        if (name == MP_QSTR_sample_rate) {
            sample_rate = (uint32_t)mp_obj_get_int(kw_map.table[i].value);
        } else if (name == MP_QSTR_channel_count) {
            channel_count = (uint32_t)mp_obj_get_int(kw_map.table[i].value);
        } else if (name == MP_QSTR_modes) {
            modes = mp_obj_get_int(kw_map.table[i].value);
        }
    }
    if (modes < 1 || modes > (mp_int_t)AUDIODSP_MODAL_MAX_MODES) {
        mp_raise_msg_varg(&mp_type_ValueError,
            MP_ERROR_TEXT("modes must be 1 to %d"),
            (int)AUDIODSP_MODAL_MAX_MODES);
    }
    if (channel_count < 1u || channel_count > 2u) {
        mp_raise_ValueError(MP_ERROR_TEXT("channel_count must be 1 or 2"));
    }

    audiomodal_bank_obj_t *self = mp_obj_malloc(audiomodal_bank_obj_t, type);
    self->base.sample_rate = sample_rate;
    self->base.max_buffer_length = sizeof(self->buffer);
    self->base.bits_per_sample = 16;
    self->base.channel_count = (uint8_t)channel_count;
    self->base.samples_signed = 1;
    self->base.single_buffer = false;
    self->source = MP_OBJ_NULL;
    self->pending = NULL;
    self->pending_frames = 0;

    self->modes = m_malloc((size_t)modes * sizeof(audiodsp_modal_mode_t));
    self->coeffs = m_malloc((size_t)modes * sizeof(audiodsp_modal_coeff_t));
    audiodsp_modal_config_init(&self->config, sample_rate, channel_count,
        (uint32_t)modes, self->modes, self->coeffs);
    uint32_t words = audiodsp_modal_state_floats(&self->config);
    self->s1 = m_malloc((size_t)words * sizeof(float));
    self->s2 = m_malloc((size_t)words * sizeof(float));
    audiodsp_modal_state_init(&self->state, &self->config, self->s1, self->s2,
        words);

    modal_apply_kwargs(self, &kw_map, false);
    audiodsp_modal_config_finish(&self->config);
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t audiomodal_bank_play(mp_obj_t self_in, mp_obj_t sample) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    (void)audiosample_check(sample);
    audiodsp_pump_lock_acquire();
    self->source = sample;
    self->pending = NULL;
    self->pending_frames = 0;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(audiomodal_bank_play_obj,
    audiomodal_bank_play);

// Let go of the source. The node keeps handing out silence, and its own
// state (a tail, a held level) carries on from there.
static mp_obj_t audiomodal_bank_stop(mp_obj_t self_in) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    audiodsp_pump_lock_acquire();
    self->source = MP_OBJ_NULL;
    self->pending = NULL;
    self->pending_frames = 0;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiomodal_bank_stop_obj,
    audiomodal_bank_stop);

static mp_obj_t audiomodal_bank_obj_get_playing(mp_obj_t self_in) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    return mp_obj_new_bool(self->source != MP_OBJ_NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiomodal_bank_get_playing_obj,
    audiomodal_bank_obj_get_playing);
MP_PROPERTY_GETTER(audiomodal_bank_playing_obj,
    (mp_obj_t)&audiomodal_bank_get_playing_obj);

static mp_obj_t audiomodal_bank_set(size_t n_args, const mp_obj_t *args,
    mp_map_t *kw_args) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    audiosample_check_for_deinit(&self->base);
    (void)n_args;
    modal_apply_kwargs(self, kw_args, true);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(audiomodal_bank_set_obj, 1,
    audiomodal_bank_set);

// set_mode(index, frequency, decay, gain) -- one mode, positionally, because
// that is the order a modal table is published in and the order a caller
// reading one out of a paper will type.
static mp_obj_t audiomodal_bank_set_mode(size_t n_args,
    const mp_obj_t *args) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    audiosample_check_for_deinit(&self->base);
    mp_int_t index = mp_obj_get_int(args[1]);
    if (index < 0 || (uint32_t)index >= self->config.mode_count) {
        mp_raise_msg_varg(&mp_type_IndexError,
            MP_ERROR_TEXT("mode index must be 0 to %d"),
            (int)self->config.mode_count - 1);
    }
    // Read first, store under the lock: the pull finishes the coefficients
    // from this table, and one landing between the three writes rang the mode
    // for a block at a frequency and decay nobody set (audiodsp#109).
    const float frequency = (float)mp_obj_get_float(args[2]);
    const float decay = (float)mp_obj_get_float(args[3]);
    const float gain = (float)mp_obj_get_float(args[4]);
    audiodsp_pump_lock_acquire();
    audiodsp_modal_set_mode(&self->config, (uint32_t)index, frequency, decay,
        gain);
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audiomodal_bank_set_mode_obj, 5, 5,
    audiomodal_bank_set_mode);

// set_modes(table) -- the whole table in one call. An instrument changing kit
// mid-bar cannot afford one Python call per mode, and a drum with a dozen
// partials is a dozen calls.
static mp_obj_t audiomodal_bank_set_modes(mp_obj_t self_in, mp_obj_t table) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    size_t count = 0;
    mp_obj_t *rows = NULL;
    mp_obj_get_array(table, &count, &rows);
    if (count > self->config.mode_count) {
        mp_raise_msg_varg(&mp_type_ValueError,
            MP_ERROR_TEXT("table has %d rows, bank holds %d"), (int)count,
            (int)self->config.mode_count);
    }
    for (size_t i = 0; i < count; ++i) {
        size_t fields = 0;
        mp_obj_t *row = NULL;
        mp_obj_get_array(rows[i], &fields, &row);
        if (fields != 3) {
            mp_raise_ValueError(MP_ERROR_TEXT(
                "each mode is (frequency, decay, gain)"));
        }
        audiodsp_modal_set_mode(&self->config, (uint32_t)i,
            (float)mp_obj_get_float(row[0]), (float)mp_obj_get_float(row[1]),
            (float)mp_obj_get_float(row[2]));
    }
    // Rows the table did not reach are silenced rather than left holding the
    // last kit's partials, so a shorter table is a smaller drum and not a
    // chord of two.
    for (uint32_t i = (uint32_t)count; i < self->config.mode_count; ++i) {
        audiodsp_modal_set_mode(&self->config, i, 0.0f,
            AUDIODSP_MODAL_MIN_DECAY, 0.0f);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(audiomodal_bank_set_modes_obj,
    audiomodal_bank_set_modes);

static mp_obj_t audiomodal_bank_clear(mp_obj_t self_in) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    audiodsp_pump_lock_acquire();
    audiodsp_modal_reset(&self->state);
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiomodal_bank_clear_obj,
    audiomodal_bank_clear);

// True while any mode still holds energy. Exact rather than a threshold,
// because the flush in the kernel makes a finished mode exactly zero -- so a
// voice allocator can ask "has this drum stopped?" and be told the truth.
static mp_obj_t audiomodal_bank_obj_get_ringing(mp_obj_t self_in) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    return mp_obj_new_bool(!audiodsp_modal_silent(&self->state));
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiomodal_bank_get_ringing_obj,
    audiomodal_bank_obj_get_ringing);
MP_PROPERTY_GETTER(audiomodal_bank_ringing_obj,
    (mp_obj_t)&audiomodal_bank_get_ringing_obj);

static mp_obj_t audiomodal_bank_obj_get_modes(mp_obj_t self_in) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    return MP_OBJ_NEW_SMALL_INT(self->config.mode_count);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiomodal_bank_get_modes_obj,
    audiomodal_bank_obj_get_modes);
MP_PROPERTY_GETTER(audiomodal_bank_modes_obj,
    (mp_obj_t)&audiomodal_bank_get_modes_obj);

static audioio_get_buffer_result_t audiomodal_bank_get_buffer(
    mp_obj_t self_in, bool single_channel_output, uint8_t channel,
    uint8_t **buffer, uint32_t *buffer_length) {
    (void)single_channel_output;
    (void)channel;
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiodsp_modal_config_finish(&self->config);
    uint32_t produced = 0;
    while (produced < AUDIODSP_MODAL_FRAMES) {
        if (self->pending_frames == 0) {
            if (self->source == MP_OBJ_NULL) {
                break;
            }
            uint8_t *raw = NULL;
            uint32_t raw_bytes = 0;
            audioio_get_buffer_result_t result = audiosample_get_buffer(
                self->source, false, 0, &raw, &raw_bytes);
            const uint32_t width = 2u * self->base.channel_count;
            if (result == GET_BUFFER_ERROR || raw == NULL ||
                raw_bytes < width) {
                break;
            }
            self->pending = (const int16_t *)raw;
            self->pending_frames = raw_bytes / width;
        }
        uint32_t run = AUDIODSP_MODAL_FRAMES - produced;
        if (run > self->pending_frames) {
            run = self->pending_frames;
        }
        audiodsp_modal_process_s16(&self->config, &self->state,
            &self->buffer[produced * self->base.channel_count],
            self->pending, run);
        self->pending += run * self->base.channel_count;
        self->pending_frames -= run;
        produced += run;
    }
    // A starved chain gets silence *through the bank* rather than a short
    // block. Unlike the delay beside it, the tail does keep ringing when the
    // source stops: that is the whole behaviour of a struck object, and a
    // drum whose decay stopped the instant the stick left would be the one
    // thing this node exists not to be. Feeding zeros is what rings it out,
    // so the silent block is synthesised and pushed through the recursion
    // rather than memset over the top of it.
    if (produced < AUDIODSP_MODAL_FRAMES) {
        static const int16_t quiet[AUDIODSP_MODAL_FRAMES * 2] = { 0 };
        uint32_t run = AUDIODSP_MODAL_FRAMES - produced;
        audiodsp_modal_process_s16(&self->config, &self->state,
            &self->buffer[produced * self->base.channel_count], quiet, run);
        produced = AUDIODSP_MODAL_FRAMES;
    }
    *buffer = (uint8_t *)self->buffer;
    *buffer_length = produced * 2u * self->base.channel_count;
    return GET_BUFFER_MORE_DATA;
}

static void audiomodal_bank_reset_buffer(mp_obj_t self_in,
    bool single_channel_output, uint8_t channel) {
    (void)single_channel_output;
    (void)channel;
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    // A host reset clears what this node holds of its own and keeps the
    // source frames it has already taken, the rule CircuitPython's effects
    // follow and the one clear() always had: the source was not reset, so
    // dropping them would skip that much of it.
    // All of its own state goes, for the delay's reason: a bank restarted with
    // the last take's partials still ringing plays the previous hit over the
    // new one.
    audiodsp_modal_reset(&self->state);
}

// `deinit()` releases what this binding holds and marks the node
// deinitialised, which is what makes every guarded entry point raise
// afterwards (audiodsp#58, #60, #63). The inline output buffer goes with the
// object; what is cleared here is what the object holds a *reference* to --
// the upstream source, so releasing the tail of a chain lets the GC reclaim
// the rest of it, and every borrowed pointer into a source's buffer, so
// nothing dangles.
static mp_obj_t audiomodal_bank_deinit(mp_obj_t self_in) {
    audiomodal_bank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiodsp_pump_lock_acquire();
    audiosample_mark_deinit(&self->base);
    self->source = mp_const_none;
    self->pending = NULL;
    self->pending_frames = 0;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiomodal_bank_deinit_obj,
    audiomodal_bank_deinit);

static const mp_rom_map_elem_t audiomodal_bank_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&audiomodal_bank_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&default___enter___obj) },
    { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&default___exit___obj) },
    { MP_ROM_QSTR(MP_QSTR_play), MP_ROM_PTR(&audiomodal_bank_play_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&audiomodal_bank_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_playing), MP_ROM_PTR(&audiomodal_bank_playing_obj) },
    { MP_ROM_QSTR(MP_QSTR_set), MP_ROM_PTR(&audiomodal_bank_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_mode),
      MP_ROM_PTR(&audiomodal_bank_set_mode_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_modes),
      MP_ROM_PTR(&audiomodal_bank_set_modes_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&audiomodal_bank_clear_obj) },
    { MP_ROM_QSTR(MP_QSTR_ringing),
      MP_ROM_PTR(&audiomodal_bank_ringing_obj) },
    { MP_ROM_QSTR(MP_QSTR_modes), MP_ROM_PTR(&audiomodal_bank_modes_obj) },
    AUDIOSAMPLE_FIELDS,
};
static MP_DEFINE_CONST_DICT(audiomodal_bank_locals,
    audiomodal_bank_locals_table);

// What is behind this node, for audiosample_find_type()'s walk.
// audiodsp#112: the pump refuses a file-backed source at handover,
// and the protocol had no way to look past the tail.
static mp_obj_t audiomodal_bank_sources(mp_obj_t self_in, uint8_t index) {
    return index == 0 ? ((audiomodal_bank_obj_t *)MP_OBJ_TO_PTR(self_in))->source
                      : MP_OBJ_NULL;
}

static const audiosample_p_t audiomodal_bank_proto = {
    MP_PROTO_IMPLEMENT(MP_QSTR_protocol_audiosample)
    .reset_buffer = audiomodal_bank_reset_buffer,
    .get_buffer = audiomodal_bank_get_buffer,
    .sources = audiomodal_bank_sources,
};

MP_DEFINE_CONST_OBJ_TYPE(
    audiomodal_bank_type,
    MP_QSTR_Bank,
    MP_TYPE_FLAG_HAS_SPECIAL_ACCESSORS,
    make_new, audiomodal_bank_make_new,
    attr, cp_compat_attr,
    locals_dict, &audiomodal_bank_locals,
    protocol, &audiomodal_bank_proto
    );
