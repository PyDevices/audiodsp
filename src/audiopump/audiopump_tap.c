// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// audiopump.Tap -- Python reads what went out, without being in the path.
//
// A meter, a scope, a level LED and a "did that actually make a sound" check
// all want the same thing: the last few milliseconds of the pump's output. A
// tap is a LOSSY ring the pump copies its block into after the tail has
// produced it. Lossy is the point: nothing the reader does can stall the
// audio, and a reader that falls behind loses old audio rather than new.
//
// The cost to the pull is one memcpy of the block -- 1 KB at 256 frames
// stereo, against a 5.3 ms budget -- and a NULL check when no tap exists.
//
// --- reading something that is being written -----------------------------
//
// The reader wants the most recent N bytes. It reads the write counter, works
// out where they are, copies them, and reads the counter again: if the writer
// has advanced far enough to have overwritten any of what was copied, the
// copy is torn and it tries once more. That is a seqlock over a byte range,
// and it is why `readinto` reports how much it got rather than assuming.
//
// The capacity is rounded UP TO A POWER OF TWO in bytes, so `w % cap` stays
// correct across the wrap of the 32-bit counter. A ring whose capacity does
// not divide 2^32 jumps its read position when the counter wraps -- at 48 kHz
// stereo that is once every 6.2 hours, which is exactly the kind of bug that
// is found by a customer and not by a test.

#include <stdint.h>
#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"

#include "shared/audiodsp_hot.h"

#include "audiopump/audiopump_tap.h"

#if AUDIODSP_CIRCUITPYTHON
// CircuitPython has no pump. Its outputs pull a sample themselves, so there
// the tap is a sample too: play() a source through it, hand the tap to the
// output, and it copies each block it passes on. The ring and its readers
// are the same as on MicroPython.
#include "py/objproperty.h"
#include "shared-bindings/audiocore/__init__.h"
#include "shared-module/audiocore/__init__.h"
#endif

// The block of silence a tap with nothing to play hands out, in frames.
#define AUDIOPUMP_TAP_SILENCE_FRAMES 256u

#if defined(__GNUC__) || defined(__clang__)
#define AUDIOPUMP_TAP_LOAD_ACQ(p)     __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define AUDIOPUMP_TAP_STORE_REL(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)
#else
#define AUDIOPUMP_TAP_LOAD_ACQ(p)     (*(volatile uint32_t *)(p))
#define AUDIOPUMP_TAP_STORE_REL(p, v) (*(volatile uint32_t *)(p) = (v))
#endif

typedef struct {
    #if AUDIODSP_CIRCUITPYTHON
    audiosample_base_t base;
    mp_obj_t source;     // what play() was given; MP_OBJ_NULL plays silence
    #else
    mp_obj_base_t base;
    #endif
    uint8_t *buf;
    uint32_t cap;        // a power of two, in bytes
    uint32_t frame;      // bytes per frame, so a read lands on a boundary
    uint32_t w;          // wrapping byte counter; writer stores, reader loads
    uint32_t blocks;     // writer
    uint32_t reads;      // reader
    uint32_t torn;       // reader: the writer lapped it twice running
    //: `w` as it stood at the end of the last successful readinto(). The
    //: reader owns it. audiodsp#120: without it, a tap answers with history
    //: for ever once the output stops, and a caller cannot tell the last
    //: window it captured from the one going out now.
    uint32_t last_read;
} audiopump_tap_obj_t;

void AUDIODSP_HOT audiopump_tap_write(mp_obj_t tap, const uint8_t *buffer,
    uint32_t length) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(tap);
    if (length == 0) {
        return;
    }
    if (length > self->cap) {
        // Only the tail of an over-long block can be the "most recent", so
        // keep that rather than wrap over ourselves.
        buffer += length - self->cap;
        length = self->cap;
    }
    const uint32_t w = self->w;          // the writer owns it; a plain read
    const uint32_t at = w & (self->cap - 1);
    uint32_t first = self->cap - at;
    if (first > length) {
        first = length;
    }
    memcpy(self->buf + at, buffer, first);
    if (length > first) {
        memcpy(self->buf, buffer + first, length - first);
    }
    self->blocks++;
    // Release, and last: the bytes are in place before they are claimed.
    AUDIOPUMP_TAP_STORE_REL(&self->w, w + length);
}

// The most recent whole frames that fit in `buf`, IF any have been captured
// since the last call. Returns bytes written, and 0 means "nothing new".
//
// audiodsp#120. It used to hand back the last window it had, for ever: after
// `I2SOut.stop()` nothing is going out and `readinto()` still returned a full
// window of the tone that used to be. That is history presented as the
// present, and it cost two wrong verdicts in one afternoon -- a check written
// as "stopped means the wire is silent" read the stale tone and failed, and
// the same check written the other way round would have passed on nothing.
//
// A frame stamp was the other candidate and it cannot work: the pump's frame
// clock stops when the pump does, so `now() - stamp` stays small across a
// stop and says "fresh" about a window minutes old. What distinguishes the
// two states is whether anything has ARRIVED, which is what this compares.
//
// The cost is that a reader polling faster than the block rate sees 0 between
// blocks. That is the honest answer -- nothing new has gone out -- and a
// meter keeps its previous value rather than redrawing the same window. The
// mark is per TAP and not per reader, so two readers sharing one tap take
// turns; a reader that wants its own view wants its own tap.
static mp_obj_t audiopump_tap_readinto(mp_obj_t self_in, mp_obj_t buf_in) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_buffer_info_t out;
    mp_get_buffer_raise(buf_in, &out, MP_BUFFER_WRITE);

    uint32_t want = (uint32_t)out.len;
    if (want > self->cap) {
        want = self->cap;
    }
    want -= want % self->frame;
    if (want == 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }

    for (int attempt = 0; attempt < 2; attempt++) {
        const uint32_t w = AUDIOPUMP_TAP_LOAD_ACQ(&self->w);
        if (w == self->last_read) {
            // Nothing has gone out since the last read. Not an error and not
            // a tear -- there is simply no new audio to describe.
            return MP_OBJ_NEW_SMALL_INT(0);
        }
        if (w < want) {
            // Not enough has ever gone out. Give what there is, from 0.
            want = w - (w % self->frame);
            if (want == 0) {
                return MP_OBJ_NEW_SMALL_INT(0);
            }
        }
        const uint32_t start = w - want;
        const uint32_t at = start & (self->cap - 1);
        uint32_t first = self->cap - at;
        if (first > want) {
            first = want;
        }
        memcpy(out.buf, self->buf + at, first);
        if (want > first) {
            memcpy((uint8_t *)out.buf + first, self->buf, want - first);
        }
        // Did the writer get far enough ahead to have overwritten any of it?
        const uint32_t after = AUDIOPUMP_TAP_LOAD_ACQ(&self->w);
        if (after - start <= self->cap) {
            self->reads++;
            self->last_read = w;
            return mp_obj_new_int_from_uint(want);
        }
    }
    self->torn++;
    return MP_OBJ_NEW_SMALL_INT(0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(audiopump_tap_readinto_obj,
    audiopump_tap_readinto);

uint32_t audiopump_tap_position(mp_obj_t tap) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(tap);
    return AUDIOPUMP_TAP_LOAD_ACQ(&self->w);
}

uint32_t audiopump_tap_frame_bytes(mp_obj_t tap) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(tap);
    return self->frame;
}

uint32_t audiopump_tap_read_since(mp_obj_t tap, uint32_t *cursor,
    uint8_t *dst, uint32_t max, bool *lapped) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(tap);
    *lapped = false;
    for (int attempt = 0; attempt < 2; attempt++) {
        const uint32_t w = AUDIOPUMP_TAP_LOAD_ACQ(&self->w);
        uint32_t start = *cursor;
        uint32_t avail = w - start;          // wraps correctly: cap divides 2^32
        if (avail > self->cap) {
            // Lapped: what was not read is overwritten. Keep a margin of one
            // frame-aligned eighth so the writer does not tear the copy.
            uint32_t keep = self->cap - self->cap / 8;
            keep -= keep % self->frame;
            start = w - keep;
            avail = keep;
            *lapped = true;
        }
        uint32_t n = avail < max ? avail : max;
        n -= n % self->frame;
        if (n == 0) {
            *cursor = start;
            return 0;
        }
        const uint32_t at = start & (self->cap - 1);
        uint32_t first = self->cap - at;
        if (first > n) {
            first = n;
        }
        memcpy(dst, self->buf + at, first);
        if (n > first) {
            memcpy(dst + first, self->buf, n - first);
        }
        // Torn if the writer overwrote any of it while it was copied.
        const uint32_t after = AUDIOPUMP_TAP_LOAD_ACQ(&self->w);
        if (after - start <= self->cap) {
            *cursor = start + n;
            return n;
        }
        *cursor = after - self->cap / 2;     // far behind: jump and try again
        *cursor -= *cursor % self->frame;
        *lapped = true;
    }
    return 0;
}

// (bytes_written, blocks, reads, torn, capacity, frame_size)
static mp_obj_t audiopump_tap_stats(mp_obj_t self_in) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_obj_t items[6] = {
        mp_obj_new_int_from_uint(AUDIOPUMP_TAP_LOAD_ACQ(&self->w)),
        mp_obj_new_int_from_uint(self->blocks),
        mp_obj_new_int_from_uint(self->reads),
        mp_obj_new_int_from_uint(self->torn),
        mp_obj_new_int_from_uint(self->cap),
        mp_obj_new_int_from_uint(self->frame),
    };
    return mp_obj_new_tuple(6, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_tap_stats_obj, audiopump_tap_stats);

static mp_obj_t audiopump_tap_make_new(const mp_obj_type_t *type,
    size_t n_args, size_t n_kw, const mp_obj_t *all_args) {
    enum { ARG_frames, ARG_channels };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_frames,        MP_ARG_INT | MP_ARG_KW_ONLY, { .u_int = 2048 } },
        { MP_QSTR_channel_count, MP_ARG_INT | MP_ARG_KW_ONLY, { .u_int = 2 } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed),
        allowed, args);

    const uint32_t channels = (uint32_t)args[ARG_channels].u_int;
    const uint32_t frames = (uint32_t)args[ARG_frames].u_int;
    if (channels < 1 || channels > 2 || frames < 16) {
        mp_raise_ValueError(MP_ERROR_TEXT("bad channel_count or frames"));
    }
    const uint32_t frame = channels * 2;
    uint32_t cap = 1;
    while (cap < frames * frame) {
        cap <<= 1;
    }
    if (cap > (1u << 22)) {
        mp_raise_ValueError(MP_ERROR_TEXT("tap too large"));
    }

    audiopump_tap_obj_t *self = mp_obj_malloc(audiopump_tap_obj_t,
        (const mp_obj_type_t *)&audiopump_tap_type);
    self->buf = m_new(uint8_t, cap);
    memset(self->buf, 0, cap);
    self->cap = cap;
    self->frame = frame;
    self->w = 0;
    self->blocks = 0;
    self->reads = 0;
    self->torn = 0;
    self->last_read = 0;
    #if AUDIODSP_CIRCUITPYTHON
    self->source = MP_OBJ_NULL;
    self->base.sample_rate = 0;
    self->base.bits_per_sample = 16;
    self->base.channel_count = (uint8_t)channels;
    self->base.samples_signed = 1;
    self->base.single_buffer = false;
    self->base.max_buffer_length = AUDIOPUMP_TAP_SILENCE_FRAMES * frame;
    #endif
    return MP_OBJ_FROM_PTR(self);
}

#if AUDIODSP_CIRCUITPYTHON

#define AUDIOPUMP_TAP_SILENCE_BYTES (AUDIOPUMP_TAP_SILENCE_FRAMES * 4u)
static const uint8_t audiopump_tap_silence[AUDIOPUMP_TAP_SILENCE_BYTES];

// play(sample): the source this tap passes on and copies.
static mp_obj_t audiopump_tap_play(mp_obj_t self_in, mp_obj_t sample) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(self_in);
    audiosample_base_t *source = audiosample_check(sample);
    if (source->bits_per_sample != 16 || !source->samples_signed ||
        source->channel_count != self->base.channel_count) {
        mp_raise_ValueError(MP_ERROR_TEXT(
            "the tap takes signed 16-bit audio with its own channel_count"));
    }
    audiosample_reset_buffer(sample, false, 0);
    self->base.sample_rate = source->sample_rate;
    self->base.single_buffer = source->single_buffer;
    self->base.max_buffer_length = source->max_buffer_length;
    self->source = sample;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(audiopump_tap_play_obj, audiopump_tap_play);

// stop(): play silence from here on, keeping the output running.
static mp_obj_t audiopump_tap_stop(mp_obj_t self_in) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(self_in);
    self->source = MP_OBJ_NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_tap_stop_obj, audiopump_tap_stop);

static mp_obj_t audiopump_tap_get_playing(mp_obj_t self_in) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_bool(self->source != MP_OBJ_NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_tap_get_playing_obj,
    audiopump_tap_get_playing);
MP_PROPERTY_GETTER(audiopump_tap_playing_obj,
    (mp_obj_t)&audiopump_tap_get_playing_obj);

static void audiopump_tap_reset_buffer(mp_obj_t self_in,
    bool single_channel_output, uint8_t channel) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->source != MP_OBJ_NULL) {
        audiosample_reset_buffer(self->source, single_channel_output, channel);
    }
}

// The source's own block, passed on untouched after it is copied in. An
// output that asks for each channel of a block separately gets it copied
// once, on channel 0.
static audioio_get_buffer_result_t AUDIODSP_HOT audiopump_tap_get_buffer(
    mp_obj_t self_in, bool single_channel_output, uint8_t channel,
    uint8_t **buffer, uint32_t *buffer_length) {
    audiopump_tap_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->source == MP_OBJ_NULL) {
        uint32_t length = self->base.max_buffer_length;
        if (length > sizeof(audiopump_tap_silence)) {
            length = sizeof(audiopump_tap_silence);
        }
        *buffer = (uint8_t *)audiopump_tap_silence;
        *buffer_length = length - length % self->frame;
        return GET_BUFFER_MORE_DATA;
    }
    audioio_get_buffer_result_t result = audiosample_get_buffer(self->source,
        single_channel_output, channel, buffer, buffer_length);
    if (result != GET_BUFFER_ERROR && (!single_channel_output || channel == 0)) {
        audiopump_tap_write(self_in, *buffer, *buffer_length);
    }
    return result;
}

static const audiosample_p_t audiopump_tap_proto = {
    MP_PROTO_IMPLEMENT(MP_QSTR_protocol_audiosample)
    .reset_buffer = audiopump_tap_reset_buffer,
    .get_buffer = audiopump_tap_get_buffer,
};

#endif

static const mp_rom_map_elem_t audiopump_tap_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&audiopump_tap_readinto_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&audiopump_tap_stats_obj) },
    #if AUDIODSP_CIRCUITPYTHON
    { MP_ROM_QSTR(MP_QSTR_play), MP_ROM_PTR(&audiopump_tap_play_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&audiopump_tap_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_playing), MP_ROM_PTR(&audiopump_tap_playing_obj) },
    AUDIOSAMPLE_FIELDS,
    #endif
};
static MP_DEFINE_CONST_DICT(audiopump_tap_locals, audiopump_tap_locals_table);

#if AUDIODSP_CIRCUITPYTHON
MP_DEFINE_CONST_OBJ_TYPE(
    audiopump_tap_type,
    MP_QSTR_Tap,
    MP_TYPE_FLAG_HAS_SPECIAL_ACCESSORS,
    make_new, audiopump_tap_make_new,
    locals_dict, &audiopump_tap_locals,
    protocol, &audiopump_tap_proto
    );
#else
MP_DEFINE_CONST_OBJ_TYPE(
    audiopump_tap_type,
    MP_QSTR_Tap,
    MP_TYPE_FLAG_NONE,
    make_new, audiopump_tap_make_new,
    locals_dict, &audiopump_tap_locals
    );
#endif
