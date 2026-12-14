// audiospace.Tank. See Tank.h for provenance.
// SPDX-License-Identifier: MIT

#include "audioverb/Tank.h"

#include <string.h>

#include "cp_compat/context_manager_helpers.h"
#include "py/runtime.h"
#include "shared/audiodsp_pump_lock.h"

// The options `Tank(...)` and `set(...)` accept, paired with the shared DSP's
// enum. `sample_rate`, `channel_count`, `max_predelay_ms`, `delays` and `taps`
// are deliberately absent: they size the allocation and cut the topology, so
// they are applied ahead of this table rather than from it, and keyword order
// stays irrelevant.
typedef struct {
    qstr name;
    audiodsp_tank_option_t option;
} tank_option_name_t;

static const tank_option_name_t tank_option_names[] = {
    { MP_QSTR_decay, AUDIODSP_TANK_OPT_DECAY },
    { MP_QSTR_diffusion, AUDIODSP_TANK_OPT_DIFFUSION },
    { MP_QSTR_damping_hz, AUDIODSP_TANK_OPT_DAMPING_HZ },
    { MP_QSTR_bandwidth_hz, AUDIODSP_TANK_OPT_BANDWIDTH_HZ },
    { MP_QSTR_low_cut_hz, AUDIODSP_TANK_OPT_LOW_CUT_HZ },
    { MP_QSTR_predelay_ms, AUDIODSP_TANK_OPT_PREDELAY_MS },
    { MP_QSTR_mod_depth_ms, AUDIODSP_TANK_OPT_MOD_DEPTH_MS },
    { MP_QSTR_mod_rate_hz, AUDIODSP_TANK_OPT_MOD_RATE_HZ },
    { MP_QSTR_drive, AUDIODSP_TANK_OPT_DRIVE },
    { MP_QSTR_width, AUDIODSP_TANK_OPT_WIDTH },
    { MP_QSTR_tone_db, AUDIODSP_TANK_OPT_TONE_DB },
    { MP_QSTR_mix, AUDIODSP_TANK_OPT_MIX },
};

// The five keywords that are not options, so both the constructor and the
// option loop can recognise them without repeating the list.
static bool tank_is_shape_keyword(qstr name) {
    return name == MP_QSTR_sample_rate || name == MP_QSTR_channel_count ||
        name == MP_QSTR_max_predelay_ms || name == MP_QSTR_delays ||
        name == MP_QSTR_taps;
}

static void tank_raise_status(audiodsp_tank_status_t status) {
    switch (status) {
        case AUDIODSP_TANK_OK:
            return;
        case AUDIODSP_TANK_ERR_COUNT:
            mp_raise_ValueError(MP_ERROR_TEXT(
                "delays needs 12 line lengths; taps needs 4 values per tap"));
        case AUDIODSP_TANK_ERR_LENGTH:
            mp_raise_ValueError(MP_ERROR_TEXT("every line needs 4 frames"));
        case AUDIODSP_TANK_ERR_TOTAL:
            mp_raise_ValueError(MP_ERROR_TEXT("the lines do not fit"));
        case AUDIODSP_TANK_ERR_CHANNEL:
            mp_raise_ValueError(MP_ERROR_TEXT("a tap channel is not 0 or 1"));
        case AUDIODSP_TANK_ERR_LINE:
            mp_raise_ValueError(MP_ERROR_TEXT("a tap line is not 0..11"));
        case AUDIODSP_TANK_ERR_OFFSET:
            mp_raise_ValueError(MP_ERROR_TEXT("a tap is past its line"));
    }
}

static uint32_t tank_read_floats(mp_obj_t sequence, float *out, uint32_t max) {
    mp_obj_iter_buf_t iter_buf;
    mp_obj_t iterable = mp_getiter(sequence, &iter_buf);
    mp_obj_t item;
    uint32_t count = 0;
    while ((item = mp_iternext(iterable)) != MP_OBJ_STOP_ITERATION) {
        if (count >= max) {
            mp_raise_ValueError(MP_ERROR_TEXT("too many values"));
        }
        out[count++] = (float)mp_obj_get_float(item);
    }
    return count;
}

// Applies the float options to `config`, which is never the running one once
// the node exists: set() stages them into a copy and swaps it in whole.
static void tank_apply_kwargs(audiodsp_tank_config_t *config,
    const mp_map_t *kw) {
    for (size_t i = 0; i < kw->alloc; ++i) {
        if (!mp_map_slot_is_filled(kw, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw->table[i].key);
        if (tank_is_shape_keyword(name)) {
            continue;
        }
        float value = (float)mp_obj_get_float(kw->table[i].value);
        bool known = false;
        for (size_t option = 0; option < MP_ARRAY_SIZE(tank_option_names);
             ++option) {
            if (tank_option_names[option].name == name) {
                audiodsp_tank_configure(config,
                    tank_option_names[option].option, value);
                known = true;
                break;
            }
        }
        if (!known) {
            mp_raise_msg_varg(&mp_type_TypeError,
                MP_ERROR_TEXT("unknown Tank option '%q'"), name);
        }
    }
}

static mp_obj_t audioverb_tank_make_new(const mp_obj_type_t *type,
    size_t n_args, size_t n_kw, const mp_obj_t *all_args) {
    mp_arg_check_num(n_args, n_kw, 0, 0, true);
    mp_map_t kw_map;
    mp_map_init_fixed_table(&kw_map, n_kw, all_args + n_args);

    uint32_t sample_rate = 48000;
    uint32_t channel_count = 2;
    mp_float_t max_predelay_ms = 200;
    mp_obj_t delays = MP_OBJ_NULL;
    mp_obj_t taps = MP_OBJ_NULL;
    for (size_t i = 0; i < kw_map.alloc; ++i) {
        if (!mp_map_slot_is_filled(&kw_map, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw_map.table[i].key);
        if (name == MP_QSTR_sample_rate) {
            sample_rate = (uint32_t)mp_obj_get_int(kw_map.table[i].value);
        } else if (name == MP_QSTR_channel_count) {
            channel_count = (uint32_t)mp_obj_get_int(kw_map.table[i].value);
        } else if (name == MP_QSTR_max_predelay_ms) {
            max_predelay_ms = mp_obj_get_float(kw_map.table[i].value);
        } else if (name == MP_QSTR_delays) {
            delays = kw_map.table[i].value;
        } else if (name == MP_QSTR_taps) {
            taps = kw_map.table[i].value;
        }
    }
    if (sample_rate < 1) {
        mp_raise_ValueError(MP_ERROR_TEXT("sample_rate must be at least 1"));
    }
    if (max_predelay_ms < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("max_predelay_ms must not be negative"));
    }
    if (channel_count < 1u || channel_count > 2u) {
        mp_raise_ValueError(MP_ERROR_TEXT("channel_count must be 1 or 2"));
    }

    audioverb_tank_obj_t *self = mp_obj_malloc(audioverb_tank_obj_t, type);
    self->base.sample_rate = sample_rate;
    self->base.max_buffer_length = sizeof(self->buffer);
    self->base.bits_per_sample = 16;
    self->base.channel_count = (uint8_t)channel_count;
    self->base.samples_signed = 1;
    self->base.single_buffer = false;
    self->source = MP_OBJ_NULL;
    self->pending = NULL;
    self->pending_frames = 0;
    self->source_done = false;

    audiodsp_tank_config_init(&self->config, sample_rate,
        (float)max_predelay_ms);
    audiodsp_tank_set_channel_count(&self->config, channel_count);
    // The topology first: both tables size the allocation, so neither can be
    // changed once the lines exist.
    if (delays != MP_OBJ_NULL) {
        float values[AUDIODSP_TANK_LINES];
        uint32_t count = tank_read_floats(delays, values, AUDIODSP_TANK_LINES);
        uint32_t frames[AUDIODSP_TANK_LINES];
        for (uint32_t line = 0; line < count; ++line) {
            frames[line] = values[line] < 0.0f ? 0u : (uint32_t)values[line];
        }
        tank_raise_status(
            audiodsp_tank_set_delays(&self->config, frames, count));
    }
    if (taps != MP_OBJ_NULL) {
        float values[AUDIODSP_TANK_MAX_TAPS * 4u];
        uint32_t count =
            tank_read_floats(taps, values, AUDIODSP_TANK_MAX_TAPS * 4u);
        tank_raise_status(audiodsp_tank_set_taps(&self->config, values, count));
    }

    uint32_t samples = audiodsp_tank_buffer_samples(&self->config);
    int16_t *lines = m_malloc((size_t)samples * sizeof(int16_t));
    memset(lines, 0, (size_t)samples * sizeof(int16_t));
    audiodsp_tank_state_init(&self->state, &self->config, lines);

    tank_apply_kwargs(&self->config, &kw_map);
    audiodsp_tank_config_finish(&self->config);
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t audioverb_tank_play(mp_obj_t self_in, mp_obj_t sample) {
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    (void)audiosample_check(sample);
    audiodsp_pump_lock_acquire();
    self->source = sample;
    self->pending = NULL;
    self->pending_frames = 0;
    self->source_done = false;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(audioverb_tank_play_obj, audioverb_tank_play);

// Let go of the source. The node keeps handing out silence, and its own
// state (a tail, a held level) carries on from there.
static mp_obj_t audioverb_tank_stop(mp_obj_t self_in) {
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    audiodsp_pump_lock_acquire();
    self->source = MP_OBJ_NULL;
    self->pending = NULL;
    self->pending_frames = 0;
    self->source_done = false;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioverb_tank_stop_obj,
    audioverb_tank_stop);

static mp_obj_t audioverb_tank_obj_get_playing(mp_obj_t self_in) {
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    return mp_obj_new_bool(self->source != MP_OBJ_NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioverb_tank_get_playing_obj,
    audioverb_tank_obj_get_playing);
MP_PROPERTY_GETTER(audioverb_tank_playing_obj,
    (mp_obj_t)&audioverb_tank_get_playing_obj);

// `delays` and `taps` in `set()` re-cut the network in place (audiodsp#169).
// A class that changes a reverb's size or character used to have to build a
// new node for it, and the old node took with it any source frames it had
// pulled and not yet played -- up to a source buffer less a block, lost from
// the dry as well as the wet. The node now keeps its source and those frames;
// the network starts empty, exactly as a newly built node's does. Everything
// that can be refused is checked before anything running changes.
static bool tank_is_topology_keyword(qstr name) {
    return name == MP_QSTR_delays || name == MP_QSTR_taps;
}

static void tank_check_options(const mp_map_t *kw) {
    for (size_t i = 0; i < kw->alloc; ++i) {
        if (!mp_map_slot_is_filled(kw, i)) {
            continue;
        }
        qstr name = mp_obj_str_get_qstr(kw->table[i].key);
        if (tank_is_topology_keyword(name)) {
            continue;
        }
        if (tank_is_shape_keyword(name)) {
            mp_raise_msg_varg(&mp_type_TypeError,
                MP_ERROR_TEXT("'%q' is fixed at construction"), name);
        }
        bool known = false;
        for (size_t option = 0; option < MP_ARRAY_SIZE(tank_option_names);
             ++option) {
            if (tank_option_names[option].name == name) {
                known = true;
                break;
            }
        }
        if (!known) {
            mp_raise_msg_varg(&mp_type_TypeError,
                MP_ERROR_TEXT("unknown Tank option '%q'"), name);
        }
    }
}

// Reads `delays` and `taps` and re-cuts `next` from them. Raises on anything
// it refuses, before anything running has changed.
static void tank_stage_recut(audiodsp_tank_config_t *next, mp_obj_t delays,
    mp_obj_t taps) {
    uint32_t frames[AUDIODSP_TANK_LINES];
    uint32_t frame_count = 0;
    float tap_values[AUDIODSP_TANK_MAX_TAPS * 4u];
    uint32_t tap_count = 0;
    if (delays != MP_OBJ_NULL) {
        float values[AUDIODSP_TANK_LINES];
        frame_count = tank_read_floats(delays, values, AUDIODSP_TANK_LINES);
        for (uint32_t line = 0; line < frame_count; ++line) {
            frames[line] = values[line] < 0.0f ? 0u : (uint32_t)values[line];
        }
    }
    if (taps != MP_OBJ_NULL) {
        tap_count = tank_read_floats(taps, tap_values,
            AUDIODSP_TANK_MAX_TAPS * 4u);
    }
    audiodsp_tank_config_t recut;
    tank_raise_status(audiodsp_tank_recut(&recut, next,
        delays != MP_OBJ_NULL ? frames : NULL, frame_count,
        taps != MP_OBJ_NULL ? tap_values : NULL, tap_count));
    *next = recut;
}

// One call, one swap. The re-cut, every float option and the finish are all
// staged into a copy of the config -- with the new lines allocated and cleared
// -- before the pump is held off, so a pull sees the whole call or none of it
// (audiodsp#109) and a refused keyword or allocation leaves the node as it
// was. Until this, the options were written straight into the running config
// with no lock at all and only the finish was held.
static mp_obj_t audioverb_tank_set(size_t n_args, const mp_obj_t *args,
    mp_map_t *kw_args) {
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    audiosample_check_for_deinit(&self->base);
    (void)n_args;
    tank_check_options(kw_args);
    mp_map_elem_t *delays =
        mp_map_lookup(kw_args, MP_OBJ_NEW_QSTR(MP_QSTR_delays), MP_MAP_LOOKUP);
    mp_map_elem_t *taps =
        mp_map_lookup(kw_args, MP_OBJ_NEW_QSTR(MP_QSTR_taps), MP_MAP_LOOKUP);
    const bool recut = delays != NULL || taps != NULL;
    audiodsp_tank_config_t next = self->config;
    if (recut) {
        tank_stage_recut(&next, delays != NULL ? delays->value : MP_OBJ_NULL,
            taps != NULL ? taps->value : MP_OBJ_NULL);
    }
    tank_apply_kwargs(&next, kw_args);
    audiodsp_tank_config_finish(&next);
    const uint32_t old_samples = audiodsp_tank_buffer_samples(&self->config);
    const uint32_t samples = audiodsp_tank_buffer_samples(&next);
    int16_t *old_lines = self->state.lines[0];
    int16_t *lines = old_lines;
    if (recut && samples != old_samples) {
        // Allocated and cleared before the pump is held off, so a refused
        // allocation leaves the node as it was, and the pump waits only for
        // the swap.
        lines = m_malloc((size_t)samples * sizeof(int16_t));
        memset(lines, 0, (size_t)samples * sizeof(int16_t));
    }
    audiodsp_pump_lock_acquire();
    self->config = next;
    if (recut) {
        // A re-cut network starts empty, exactly as a newly built node's
        // does (audiodsp#169). The same size is cleared where it is, under
        // the lock, as clear() is.
        if (lines == old_lines) {
            memset(lines, 0, (size_t)samples * sizeof(int16_t));
        }
        audiodsp_tank_state_recut(&self->state, &self->config, lines);
    }
    audiodsp_pump_lock_release();
    if (lines != old_lines) {
        m_del(int16_t, old_lines, old_samples);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(audioverb_tank_set_obj, 1,
    audioverb_tank_set);

static mp_obj_t audioverb_tank_clear(mp_obj_t self_in) {
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(&self->base);
    audiodsp_pump_lock_acquire();
    audiodsp_tank_reset(&self->state, &self->config);
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioverb_tank_clear_obj,
    audioverb_tank_clear);

static audioio_get_buffer_result_t audioverb_tank_get_buffer(mp_obj_t self_in,
    bool single_channel_output, uint8_t channel, uint8_t **buffer,
    uint32_t *buffer_length) {
    (void)single_channel_output;
    (void)channel;
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    uint32_t produced = 0;
    while (produced < AUDIODSP_TANK_FRAMES) {
        if (self->pending_frames == 0) {
            // The buffer that came with GET_BUFFER_DONE was the source's
            // last. Let go of it, as audiodelays' effects do, and ring the
            // tail out on silence below (audiodsp#180).
            if (self->source_done) {
                self->source = MP_OBJ_NULL;
                self->source_done = false;
            }
            if (self->source == MP_OBJ_NULL) {
                break;
            }
            uint8_t *raw = NULL;
            uint32_t raw_bytes = 0;
            audioio_get_buffer_result_t result = audiosample_get_buffer(
                self->source, false, 0, &raw, &raw_bytes);
            const uint32_t width = 2u * self->base.channel_count;
            if (result == GET_BUFFER_ERROR || raw == NULL || raw_bytes < width) {
                // A source that ends with nothing in hand is done with too.
                // One that has nothing this time is asked again next block.
                if (result == GET_BUFFER_DONE) {
                    self->source = MP_OBJ_NULL;
                }
                break;
            }
            self->pending = (const int16_t *)raw;
            self->pending_frames = raw_bytes / width;
            self->source_done = (result == GET_BUFFER_DONE);
        }
        uint32_t run = AUDIODSP_TANK_FRAMES - produced;
        if (run > self->pending_frames) {
            run = self->pending_frames;
        }
        audiodsp_tank_process_s16(&self->config, &self->state,
            &self->buffer[produced * self->base.channel_count], self->pending,
            run);
        self->pending += run * self->base.channel_count;
        self->pending_frames -= run;
        produced += run;
    }
    // Whatever the source did not fill is rendered from silence, so the block
    // is always full and the tail rings out after the source ends instead of
    // freezing until it comes back (audiodsp#180). Once it has ended, the node
    // rests and silence costs nothing. A node in the middle of a live graph
    // never reports itself finished.
    if (produced < AUDIODSP_TANK_FRAMES) {
        audiodsp_tank_process_silence(&self->config, &self->state,
            &self->buffer[produced * self->base.channel_count],
            AUDIODSP_TANK_FRAMES - produced);
        produced = AUDIODSP_TANK_FRAMES;
    }
    *buffer = (uint8_t *)self->buffer;
    *buffer_length = produced * 2u * self->base.channel_count;
    return GET_BUFFER_MORE_DATA;
}

static void audioverb_tank_reset_buffer(mp_obj_t self_in,
    bool single_channel_output, uint8_t channel) {
    (void)single_channel_output;
    (void)channel;
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    // A host reset clears what this node holds of its own and keeps the
    // source frames it has already taken, the rule CircuitPython's effects
    // follow and the one clear() always had: the source was not reset, so
    // dropping them would skip that much of it.
    // Unlike audiotone.Dynamics, all of its own state goes. A reverberation tail is
    // entirely state: a chain restarted with the old tail still in the lines
    // plays the previous take underneath the new one.
    audiodsp_tank_reset(&self->state, &self->config);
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
//
// The lines and the predelay go too, at the next collection rather than when
// the object does: a plate's are about 90 KB, and a class that keeps a
// reference to a released tank should not go on holding them (audiodsp#181).
// Clearing every pointer into the block is what releases it, so nothing here
// calls the allocator while the lock is held. Every method raises once the
// node is released, so nothing reads the lines again.
static mp_obj_t audioverb_tank_deinit(mp_obj_t self_in) {
    audioverb_tank_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiodsp_pump_lock_acquire();
    audiosample_mark_deinit(&self->base);
    self->source = mp_const_none;
    self->pending = NULL;
    self->pending_frames = 0;
    self->source_done = false;
    memset(self->state.lines, 0, sizeof(self->state.lines));
    self->state.predelay = NULL;
    audiodsp_pump_lock_release();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audioverb_tank_deinit_obj, audioverb_tank_deinit);

static const mp_rom_map_elem_t audioverb_tank_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&audioverb_tank_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&default___enter___obj) },
    { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&default___exit___obj) },
    { MP_ROM_QSTR(MP_QSTR_play), MP_ROM_PTR(&audioverb_tank_play_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&audioverb_tank_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_playing), MP_ROM_PTR(&audioverb_tank_playing_obj) },
    { MP_ROM_QSTR(MP_QSTR_set), MP_ROM_PTR(&audioverb_tank_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&audioverb_tank_clear_obj) },
    AUDIOSAMPLE_FIELDS,
};
static MP_DEFINE_CONST_DICT(audioverb_tank_locals, audioverb_tank_locals_table);

// What is behind this node, for audiosample_find_type()'s walk.
// audiodsp#112: the pump refuses a file-backed source at handover,
// and the protocol had no way to look past the tail.
static mp_obj_t audioverb_tank_sources(mp_obj_t self_in, uint8_t index) {
    return index == 0 ? ((audioverb_tank_obj_t *)MP_OBJ_TO_PTR(self_in))->source
                      : MP_OBJ_NULL;
}

static const audiosample_p_t audioverb_tank_proto = {
    MP_PROTO_IMPLEMENT(MP_QSTR_protocol_audiosample)
    .reset_buffer = audioverb_tank_reset_buffer,
    .get_buffer = audioverb_tank_get_buffer,
    .sources = audioverb_tank_sources,
};

MP_DEFINE_CONST_OBJ_TYPE(
    audioverb_tank_type,
    MP_QSTR_Tank,
    MP_TYPE_FLAG_HAS_SPECIAL_ACCESSORS,
    make_new, audioverb_tank_make_new,
    attr, cp_compat_attr,
    locals_dict, &audioverb_tank_locals,
    protocol, &audioverb_tank_proto
    );
