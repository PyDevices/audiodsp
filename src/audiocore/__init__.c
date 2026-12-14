// Ported from CircuitPython's shared-module/audiocore/__init__.c (upstream
// repo: https://github.com/adafruit/circuitpython, MIT). Unused includes
// dropped (RawSample.h/WaveFile.h/audiomixer/Mixer.h/audioio/__init__.h --
// none of their symbols are referenced in this file upstream either;
// checked with a grep across the whole file before dropping them, to avoid
// a premature dependency on audiomixer here).
//
// The deinit-guard helpers and the three common property accessors
// (sample_rate/bits_per_sample/channel_count) below are ported from
// CircuitPython's shared-bindings/audiocore/__init__.c, minus its
// CIRCUITPY_AUDIOCORE_DEBUG-gated get_buffer/reset_buffer/get_structure
// functions (docs-hidden debug helpers, not part of the real audiosample
// surface, and gated off in CP's own default config) and minus the module
// table + MP_REGISTER_MODULE (moved to module.c once RawSample/WaveFile
// exist, so this file doesn't have to forward-declare their types).
//
// SPDX-FileCopyrightText: Copyright (c) 2018 Dan Halbert for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2018 Scott Shawcroft for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2017 Scott Shawcroft for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#include "audiocore/__init__.h"
#include "cp_compat/argcheck.h"
#include "cp_compat/objproperty.h"
#include "cp_compat/util.h"

#include "py/obj.h"
#include "py/runtime.h"

void audiosample_convert_u8m_s16s(int16_t *buffer_out, const uint8_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        int16_t sample = (*buffer_in++ - 0x80) << 8;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_u8s_s16s(int16_t *buffer_out, const uint8_t *buffer_in, size_t nframes) {
    size_t nsamples = 2 * nframes;
    for (; nsamples--;) {
        int16_t sample = (*buffer_in++ - 0x80) << 8;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s8m_s16s(int16_t *buffer_out, const int8_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        int16_t sample = (*buffer_in++) << 8;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s8s_s16s(int16_t *buffer_out, const int8_t *buffer_in, size_t nframes) {
    size_t nsamples = 2 * nframes;
    for (; nsamples--;) {
        int16_t sample = (*buffer_in++) << 8;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_u16m_s16s(int16_t *buffer_out, const uint16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        int16_t sample = *buffer_in++ - 0x8000;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_u16s_s16s(int16_t *buffer_out, const uint16_t *buffer_in, size_t nframes) {
    size_t nsamples = 2 * nframes;
    for (; nsamples--;) {
        int16_t sample = *buffer_in++ - 0x8000;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s16m_s16s(int16_t *buffer_out, const int16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        int16_t sample = *buffer_in++;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}


void audiosample_convert_u8s_u8m(uint8_t *buffer_out, const uint8_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = *buffer_in++ + 0x80;
        *buffer_out++ = sample;
        buffer_in++;
    }
}

void audiosample_convert_s8m_u8m(uint8_t *buffer_out, const int8_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = *buffer_in++ + 0x80;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s8s_u8m(uint8_t *buffer_out, const int8_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = *buffer_in++ + 0x80;
        *buffer_out++ = sample;
        buffer_in++;
    }
}

void audiosample_convert_u16m_u8m(uint8_t *buffer_out, const uint16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = (*buffer_in++) >> 8;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_u16s_u8m(uint8_t *buffer_out, const uint16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = (*buffer_in++) >> 8;
        *buffer_out++ = sample;
        buffer_in++;
    }
}

void audiosample_convert_s16m_u8m(uint8_t *buffer_out, const int16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = (*buffer_in++ + 0x8000) >> 8;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s16s_u8m(uint8_t *buffer_out, const int16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = (*buffer_in++ + 0x8000) >> 8;
        *buffer_out++ = sample;
        buffer_in++;
    }
}


void audiosample_convert_u8m_u8s(uint8_t *buffer_out, const uint8_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = *buffer_in++;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s8m_u8s(uint8_t *buffer_out, const int8_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = *buffer_in++ + 0x80;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s8s_u8s(uint8_t *buffer_out, const int8_t *buffer_in, size_t nframes) {
    size_t nsamples = 2 * nframes;
    for (; nsamples--;) {
        uint8_t sample = *buffer_in++ + 0x80;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_u16m_u8s(uint8_t *buffer_out, const uint16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = (*buffer_in++) >> 8;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_u16s_u8s(uint8_t *buffer_out, const uint16_t *buffer_in, size_t nframes) {
    size_t nsamples = 2 * nframes;
    for (; nsamples--;) {
        uint8_t sample = (*buffer_in++) >> 8;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s16m_u8s(uint8_t *buffer_out, const int16_t *buffer_in, size_t nframes) {
    for (; nframes--;) {
        uint8_t sample = (*buffer_in++ + 0x8000) >> 8;
        *buffer_out++ = sample;
        *buffer_out++ = sample;
    }
}

void audiosample_convert_s16s_u8s(uint8_t *buffer_out, const int16_t *buffer_in, size_t nframes) {
    size_t nsamples = 2 * nframes;
    for (; nsamples--;) {
        uint8_t sample = (*buffer_in++ + 0x8000) >> 8;
        *buffer_out++ = sample;
    }
}

void audiosample_must_match(audiosample_base_t *self, mp_obj_t other_in, bool allow_mono_to_stereo) {
    const audiosample_base_t *other = audiosample_check(other_in);
    audiosample_check_for_deinit(other);
    // A Resampler is exempt from the rate check, because a rate it does not
    // match is the entire reason to use one: it is handed the destination's
    // rate at the bottom of this function and resamples to it. Upstream does
    // the same by testing for the type. Here the node says so in its
    // protocol, so audiocore doesn't need audiospeed to be built.
    const audiosample_p_t *proto =
        mp_proto_get_exact(MP_QSTR_protocol_audiosample, other_in);
    const bool takes_rate = proto != NULL && proto->set_destination_rate != NULL;
    if (other->sample_rate != self->sample_rate && !takes_rate) {
        mp_raise_ValueError_varg(MP_ERROR_TEXT("The sample's %q does not match"), MP_QSTR_sample_rate);
    }
    if ((!allow_mono_to_stereo || (allow_mono_to_stereo && self->channel_count != 2)) && other->channel_count != self->channel_count) {
        mp_raise_ValueError_varg(MP_ERROR_TEXT("The sample's %q does not match"), MP_QSTR_channel_count);
    }
    if (other->bits_per_sample != self->bits_per_sample) {
        mp_raise_ValueError_varg(MP_ERROR_TEXT("The sample's %q does not match"), MP_QSTR_bits_per_sample);
    }
    if (other->samples_signed != self->samples_signed) {
        mp_raise_ValueError_varg(MP_ERROR_TEXT("The sample's %q does not match"), MP_QSTR_signedness);
    }

    // Bind the destination rate onto a Resampler. This is the one place it
    // happens, and it covers the whole palette because every node's `play()`
    // comes through here -- which is why upstream put it here too, rather
    // than in each node.
    if (takes_rate) {
        proto->set_destination_rate(other_in, self->sample_rate);
    }
}

bool audiosample_deinited(const audiosample_base_t *self) {
    return self->channel_count == 0;
}

void audiosample_check_for_deinit(const audiosample_base_t *self) {
    if (audiosample_deinited(self)) {
        raise_deinited_error();
    }
}

// One aligned word, so it cannot tear and it takes no lock. The damage in a
// deinit() is never this line -- it is the pointer nulling that follows it,
// after the funnel's guard has already let a pull in. Each deinit() body
// holds the lock over the lot.
void audiosample_mark_deinit(audiosample_base_t *self) {
    self->channel_count = 0;
}

// common implementation of channel_count property for audio samples
static mp_obj_t audiosample_obj_get_channel_count(mp_obj_t self_in) {
    audiosample_base_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(self);
    return MP_OBJ_NEW_SMALL_INT(audiosample_get_channel_count(self));
}
MP_DEFINE_CONST_FUN_OBJ_1(audiosample_get_channel_count_obj, audiosample_obj_get_channel_count);

MP_PROPERTY_GETTER(audiosample_channel_count_obj,
    (mp_obj_t)&audiosample_get_channel_count_obj);


// common implementation of bits_per_sample property for audio samples
static mp_obj_t audiosample_obj_get_bits_per_sample(mp_obj_t self_in) {
    audiosample_base_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(self);
    return MP_OBJ_NEW_SMALL_INT(audiosample_get_bits_per_sample(self));
}
MP_DEFINE_CONST_FUN_OBJ_1(audiosample_get_bits_per_sample_obj, audiosample_obj_get_bits_per_sample);

MP_PROPERTY_GETTER(audiosample_bits_per_sample_obj,
    (mp_obj_t)&audiosample_get_bits_per_sample_obj);

// common implementation of sample_rate property for audio samples
static mp_obj_t audiosample_obj_get_sample_rate(mp_obj_t self_in) {
    audiosample_base_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(self);
    return MP_OBJ_NEW_SMALL_INT(audiosample_get_sample_rate(audiosample_check(self_in)));
}
MP_DEFINE_CONST_FUN_OBJ_1(audiosample_get_sample_rate_obj, audiosample_obj_get_sample_rate);

static mp_obj_t audiosample_obj_set_sample_rate(mp_obj_t self_in, mp_obj_t sample_rate) {
    audiosample_base_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_check_for_deinit(self);
    audiosample_set_sample_rate(audiosample_check(self_in),
        (uint32_t)mp_arg_validate_int_min(mp_obj_get_int(sample_rate), 1, MP_QSTR_sample_rate));
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_2(audiosample_set_sample_rate_obj, audiosample_obj_set_sample_rate);

MP_PROPERTY_GETSET(audiosample_sample_rate_obj,
    (mp_obj_t)&audiosample_get_sample_rate_obj,
    (mp_obj_t)&audiosample_set_sample_rate_obj);

// The graph walk audiopump.spawn() refuses an unpumpable source with.
//
// Bounded by AUDIOSAMPLE_WALK_DEPTH rather than by a visited set: a cycle is
// already refused at attach time (audioutility's loop guard), the depth is a
// backstop for a graph built some other way, and a set would need an
// allocation on a path that must not allocate. Depth-first and iterative for
// the same reason -- the interpreter's C stack is not this file's to spend.
#define AUDIOSAMPLE_WALK_DEPTH (32)

mp_obj_t audiosample_find_type(mp_obj_t sample, const qstr *names,
    size_t name_count) {
    mp_obj_t stack[AUDIOSAMPLE_WALK_DEPTH];
    size_t depth = 0;
    if (sample == MP_OBJ_NULL || sample == mp_const_none) {
        return MP_OBJ_NULL;
    }
    stack[depth++] = sample;
    while (depth > 0) {
        mp_obj_t node = stack[--depth];
        const mp_obj_type_t *type = mp_obj_get_type(node);
        for (size_t i = 0; i < name_count; i++) {
            if (type->name == names[i]) {
                return node;
            }
        }
        const audiosample_p_t *proto = (const audiosample_p_t *)mp_proto_get(
            MP_QSTR_protocol_audiosample, node);
        // No protocol, or a protocol that will not say: stop here. Reporting
        // "clean" for a subtree we cannot see is the honest answer, and it is
        // the safe direction -- the node's own in-pull refusal is still under
        // it.
        if (proto == NULL || proto->sources == NULL) {
            continue;
        }
        // mp_const_none is an EMPTY SLOT and the walk keeps asking;
        // MP_OBJ_NULL is PAST THE LAST and it stops. Without that split, a
        // node whose first slot happens to be empty -- a Mixer with a silent
        // voice 0, a Multiply with no modulator yet -- would hide everything
        // in its later ones.
        for (uint8_t index = 0; ; index++) {
            mp_obj_t source = proto->sources(node, index);
            if (source == MP_OBJ_NULL) {
                break;
            }
            if (source == mp_const_none) {
                continue;
            }
            if (depth == AUDIOSAMPLE_WALK_DEPTH) {
                return MP_OBJ_NULL;
            }
            stack[depth++] = source;
        }
    }
    return MP_OBJ_NULL;
}
