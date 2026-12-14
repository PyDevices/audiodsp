// audiotone.Ladder. See Ladder.h for provenance.
// SPDX-License-Identifier: MIT

#include "audioladder/Ladder.h"

#include <string.h>

#include "cp_compat/context_manager_helpers.h"
#include "py/runtime.h"
#include "shared/audiodsp_pump_lock.h"

// The options `Ladder(...)` and `set(...)` accept, paired with the shared
// DSP's enum. `sample_rate` and `channel_count` are deliberately absent: they
// describe the stream rather than the filter, so they are applied ahead of
// this table rather than from it, and keyword order stays irrelevant.
typedef struct {
    qstr name;
    audiodsp_ladder_option_t option;
} ladder_option_name_t;

static const ladder_option_name_t ladder_option_names[] = {
    { MP_QSTR_cutoff_hz, AUDIODSP_LADDER_OPT_CUTOFF_HZ },
    { MP_QSTR_resonance, AUDIODSP_LADDER_OPT_RESONANCE },
    { MP_QSTR_drive, AUDIODSP_LADDER_OPT_DRIVE },
    { MP_QSTR_poles, AUDIODSP_LADDER_OPT_POLES },
    { MP_QSTR_passband_comp, AUDIODSP_LADDER_OPT_PASSBAND_COMP },
    { MP_QSTR_oversample, AUDIODSP_LADDER_OPT_OVERSAMPLE },
    { MP_QSTR_mix, AUDIODSP_LADDER_OPT_MIX },
    { MP_QSTR_cutoff_octaves, AUDIODSP_LADDER_OPT_CUTOFF_OCTAVES },
    { MP_QSTR_ramp_ms, AUDIODSP_LADDER_OPT_RAMP_MS },
};

// Every option is read and checked into a copy of the config before
// anything the pump reads changes; then the copy goes in with one store
// under the lock. Applied to the running config one option at a time, a
// pull landing between two of them played a block of a filter nobody
// asked for -- a click (audiodsp#109) -- and a bad keyword after a good one
// left the good one applied and raised anyway.
static void ladder_apply_kwargs(audioladder_ladder_obj_t *self,
    const mp_map_t *kw, bool live) {
    audiodsp_ladder_config_t next = self->config;
    for (size_t i = 0; i < kw->alloc; ++i) {
        if (!mp_map_slot_is_filled(kw, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw->table[i].key);
        if (name == MP_QSTR_sample_rate || name == MP_QSTR_channel_count ||
            name == MP_QSTR_buffer_size ||
            (!live && name == MP_QSTR_cutoff)) {
            continue;
        }
        float value = (float)mp_obj_get_float(kw->table[i].value);
        bool known = false;
        for (size_t option = 0;
             option < MP_ARRAY_SIZE(ladder_option_names); ++option) {
            if (ladder_option_names[option].name == name) {
                audiodsp_ladder_configure(&next,
                    ladder_option_names[option].option, value);
                known = true;
                break;
            }
        }
        if (!known) {
            mp_raise_msg_varg(&mp_type_TypeError,
                MP_ERROR_TEXT("unknown Ladder option '%q'"), name);
        }
    }
    audiodsp_ladder_config_finish(&next);
    // `live` is false from the constructor: nothing can be pulling a node
    // that does not exist yet.
    if (live) {
        audiodsp_pump_lock_acquire();
    }
    self->config = next;
    if (live) {
        audiodsp_pump_lock_release();
    }
}

// Connects the cutoff input if `kw` names it. Checked first, stored after
// under the lock, so a bad one leaves the input as it was. `strict` is
// modulate()'s: from the constructor every other keyword is an option.
static void ladder_apply_inputs(audioladder_ladder_obj_t *self,
    const mp_map_t *kw, bool strict) {
    bool named = false;
    mp_obj_t chosen = MP_OBJ_NULL;
    uint8_t channels = 1;
    for (size_t i = 0; i < kw->alloc; ++i) {
        if (!mp_map_slot_is_filled(kw, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw->table[i].key);
        if (name != MP_QSTR_cutoff) {
            if (strict) {
                mp_raise_msg_varg(&mp_type_TypeError,
                    MP_ERROR_TEXT("unknown Ladder input '%q'"), name);
            }
            continue;
        }
        mp_obj_t sample = kw->table[i].value;
        named = true;
        chosen = MP_OBJ_NULL;
        channels = 1;
        if (sample != mp_const_none) {
            audiosample_base_t *base = audiosample_check(sample);
            if (base->channel_count < 1 || base->channel_count > 2) {
                mp_raise_ValueError(
                    MP_ERROR_TEXT("an input must be mono or stereo"));
            }
            chosen = sample;
            channels = base->channel_count;
        }
    }
    if (!named) {
        return;
    }
    audiodsp_pump_lock_acquire();
    self->cutoff = chosen;
    self->cutoff_channels = channels;
    self->cutoff_pending = NULL;
    self->cutoff_pending_frames = 0;
    audiodsp_pump_lock_release();
}

static mp_obj_t audioladder_ladder_make_new(const mp_obj_type_t *type,
    size_t n_args, size_t n_kw, const mp_obj_t *all_args) {
    mp_arg_check_num(n_args, n_kw, 0, 0, true);
    mp_map_t kw_map;
    mp_map_init_fixed_table(&kw_map, n_kw, all_args + n_args);

    uint32_t sample_rate = 48000;
    uint32_t channel_count = 2;
    mp_obj_t buffer_size = mp_const_none;
    for (size_t i = 0; i < kw_map.alloc; ++i) {
        if (!mp_map_slot_is_filled(&kw_map, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw_map.table[i].key);
        if (name == MP_QSTR_sample_rate) {
            sample_rate = (uint32_t)mp_obj_get_int(kw_map.table[i].value);
        } else if (name == MP_QSTR_channel_count) {
            channel_count = (uint32_t)mp_obj_get_int(kw_map.table[i].value);
        } else if (name == MP_QSTR_buffer_size) {
            buffer_size = kw_map.table[i].value;
        }
    }
    if (sample_rate < 1u) {
        mp_raise_ValueError(MP_ERROR_TEXT("sample_rate must be at least 1"));
    }
    if (channel_count < 1u || channel_count > 2u) {
        mp_raise_ValueError(MP_ERROR_TEXT("channel_count must be 1 or 2"));
    }
    // `buffer_size` is bytes per block, as on the CircuitPython effects, so a
    // host running small blocks gets them without the latency of gathering
    // 256 frames. The filter is per sample, so it is the same at any size.
    uint32_t frames = AUDIODSP_LADDER_FRAMES;
    if (buffer_size != mp_const_none) {
        const mp_int_t bytes = mp_obj_get_int(buffer_size);
        const mp_int_t width = 2 * (mp_int_t)channel_count;
        if (bytes < width || bytes % width != 0 ||
            bytes > (mp_int_t)AUDIODSP_LADDER_FRAMES * width) {
            mp_raise_ValueError(MP_ERROR_TEXT(
                "buffer_size must be whole frames, from one to 256"));
        }
        frames = (uint32_t)(bytes / width);
    }

    audioladder_ladder_obj_t *self =
        mp_obj_malloc(audioladder_ladder_obj_t, type);
    self->base.sample_rate = sample_rate;
    self->base.max_buffer_length = frames * 2u * channel_count;
    self->frames = frames;
    self->base.bits_per_sample = 16;
    self->base.channel_count = (uint8_t)channel_count;
    self->base.samples_signed = 1;
    self->base.single_buffer = false;
    self->source = MP_OBJ_NULL;
    self->pending = NULL;
    self->pending_frames = 0;
    self->cutoff = MP_OBJ_NULL;
    self->cutoff_pending = NULL;
    self->cutoff_pending_frames = 0;
    self->cutoff_channels = 1;

    audiodsp_ladder_config_init(&self->config, sample_rate);
    audiodsp_ladder_set_channel_count(&self->config, channel_count);
    audiodsp_ladder_state_init(&self->state);

    ladder_apply_kwargs(self, &kw_map, false);
    audiodsp_ladder_config_finish(&self->config);
    ladder_apply_inputs(self, &kw_map, false);
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t audioladder_ladder_play(mp_obj_t self_in, mp_obj_t sample) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    (void)audiosample_check(sample);
    audiodsp_pump_lock_acquire();
    self->source = sample;
    self->pending = NULL;
    self->pending_frames = 0;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(audioladder_ladder_play_obj,
    audioladder_ladder_play);

// Let go of the source. The node keeps handing out silence, and its own
// state (a tail, a held level) carries on from there.
static mp_obj_t audioladder_ladder_stop(mp_obj_t self_in) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    audiodsp_pump_lock_acquire();
    self->source = MP_OBJ_NULL;
    self->pending = NULL;
    self->pending_frames = 0;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioladder_ladder_stop_obj,
    audioladder_ladder_stop);

static mp_obj_t audioladder_ladder_obj_get_playing(mp_obj_t self_in) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    return mp_obj_new_bool(self->source != MP_OBJ_NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioladder_ladder_get_playing_obj,
    audioladder_ladder_obj_get_playing);
MP_PROPERTY_GETTER(audioladder_ladder_playing_obj,
    (mp_obj_t)&audioladder_ladder_get_playing_obj);

static mp_obj_t audioladder_ladder_set(size_t n_args, const mp_obj_t *args,
    mp_map_t *kw_args) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    audiosample_check_for_deinit(&self->base);
    (void)n_args;
    ladder_apply_kwargs(self, kw_args, true);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(audioladder_ladder_set_obj, 1,
    audioladder_ladder_set);

static mp_obj_t audioladder_ladder_modulate(size_t n_args,
    const mp_obj_t *args, mp_map_t *kw_args) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    audiosample_check_for_deinit(&self->base);
    (void)n_args;
    ladder_apply_inputs(self, kw_args, true);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(audioladder_ladder_modulate_obj, 1,
    audioladder_ladder_modulate);

static mp_obj_t audioladder_ladder_clear(mp_obj_t self_in) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    audiodsp_pump_lock_acquire();
    audiodsp_ladder_reset(&self->state);
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioladder_ladder_clear_obj,
    audioladder_ladder_clear);

static audioio_get_buffer_result_t audioladder_ladder_get_buffer(
    mp_obj_t self_in, bool single_channel_output, uint8_t channel,
    uint8_t **buffer, uint32_t *buffer_length) {
    (void)single_channel_output;
    (void)channel;
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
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
            self->pending = (const int16_t *)raw;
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
                    self->cutoff_pending = (const int16_t *)raw;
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

static void audioladder_ladder_reset_buffer(mp_obj_t self_in,
    bool single_channel_output, uint8_t channel) {
    (void)single_channel_output;
    (void)channel;
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    // A host reset clears what this node holds of its own and keeps the
    // source frames it has already taken, the rule CircuitPython's effects
    // follow and the one clear() always had: the source was not reset, so
    // dropping them would skip that much of it.
    // Like audiospace.FeedbackDelay and unlike audiotone.Dynamics, all of its own state goes: a
    // self-oscillating filter restarted with its integrators still charged
    // carries the previous take's tone into the new one.
    audiodsp_ladder_reset(&self->state);
}

// `deinit()` releases what this binding holds and marks the node
// deinitialised, which is what makes every guarded entry point raise
// afterwards -- `audiosample_get_buffer` and `audiosample_reset_buffer` in
// audiocore for the audio path, and the three shared properties. The node
// types audiodsp ported from CircuitPython have had this since they were
// ported; the ones audiodsp wrote itself did not, so no class built on them
// could release one and the rule "deinit() releases every node the class
// built" was unmeasurable on a board (audiodsp#58, #60, #63).
//
// The inline buffers go with the object. What is cleared here is what the
// object holds a *reference* to: the upstream source, so releasing the tail
// of a chain lets the GC reclaim the rest of it, and every borrowed pointer
// into a source's buffer, so nothing dangles.
static mp_obj_t audioladder_ladder_deinit(mp_obj_t self_in) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiodsp_pump_lock_acquire();
    audiosample_mark_deinit(&self->base);
    self->source = mp_const_none;
    self->pending = NULL;
    self->pending_frames = 0;
    self->cutoff = MP_OBJ_NULL;
    self->cutoff_pending = NULL;
    self->cutoff_pending_frames = 0;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioladder_ladder_deinit_obj, audioladder_ladder_deinit);

static const mp_rom_map_elem_t audioladder_ladder_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&audioladder_ladder_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&default___enter___obj) },
    { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&default___exit___obj) },
    { MP_ROM_QSTR(MP_QSTR_play), MP_ROM_PTR(&audioladder_ladder_play_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&audioladder_ladder_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_playing), MP_ROM_PTR(&audioladder_ladder_playing_obj) },
    { MP_ROM_QSTR(MP_QSTR_set), MP_ROM_PTR(&audioladder_ladder_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_modulate),
      MP_ROM_PTR(&audioladder_ladder_modulate_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&audioladder_ladder_clear_obj) },
    AUDIOSAMPLE_FIELDS,
};
static MP_DEFINE_CONST_DICT(audioladder_ladder_locals,
    audioladder_ladder_locals_table);

// What is behind this node, for audiosample_find_type()'s walk.
// audiodsp#112: the pump refuses a file-backed source at handover,
// and the protocol had no way to look past the tail.
static mp_obj_t audioladder_ladder_sources(mp_obj_t self_in, uint8_t index) {
    audioladder_ladder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    // An empty slot is mp_const_none and the walk asks for the next one;
    // MP_OBJ_NULL ends it, so a source not yet played must not hide the
    // cutoff input behind it.
    if (index == 0) {
        return self->source == MP_OBJ_NULL ? mp_const_none : self->source;
    }
    if (index == 1) {
        return self->cutoff == MP_OBJ_NULL ? mp_const_none : self->cutoff;
    }
    return MP_OBJ_NULL;
}

static const audiosample_p_t audioladder_ladder_proto = {
    MP_PROTO_IMPLEMENT(MP_QSTR_protocol_audiosample)
    .reset_buffer = audioladder_ladder_reset_buffer,
    .get_buffer = audioladder_ladder_get_buffer,
    .sources = audioladder_ladder_sources,
};

MP_DEFINE_CONST_OBJ_TYPE(
    audioladder_ladder_type,
    MP_QSTR_Ladder,
    MP_TYPE_FLAG_HAS_SPECIAL_ACCESSORS,
    make_new, audioladder_ladder_make_new,
    attr, cp_compat_attr,
    locals_dict, &audioladder_ladder_locals,
    protocol, &audioladder_ladder_proto
    );
