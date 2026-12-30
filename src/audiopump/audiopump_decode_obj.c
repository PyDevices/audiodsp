// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// audiopump.Decode -- an Ogg Vorbis file decoded on the driver's worker
// thread, as an audiosample.
//
// feed() reads compressed bytes into a scratch buffer and copies them to the
// worker's input ring. The worker decodes into an audiopump.Ring that this
// object hands to the graph.
//
// Built with audiovorbis, and in the module's table only where the driver
// defines AUDIOPUMP_DECODE_WORKER (audiopump.c), so hasattr(audiopump,
// "Decode") means what it says.

#include <errno.h>
#include <string.h>

#include "py/obj.h"
#include "py/objarray.h"
#include "py/runtime.h"
#include "py/stackctrl.h"

#include "shared/audiodsp_hot.h"
#include "audiocore/__init__.h"
#include "shared/audiodsp_pump_lock.h"

#include "audiopump/audiopump.h"
#include "audiopump/audiopump_decode.h"
#include "audiopump/audiopump_ring.h"

// Enough stack to open a Vorbis stream on this thread (VorbisDecoder's number).
#define DECODE_STACK_NEEDED (6 * 1024)

// The PCM the worker writes: 64 blocks of 1024 bytes, about 370 ms of stereo
// at 44.1 kHz. feed() has to run inside that to keep a loop gapless.
#define DECODE_PCM_BLOCK (1024)
#define DECODE_PCM_BLOCKS (64)

#define DECODE_AHEAD_DEFAULT (16384)
#define DECODE_AHEAD_MAX (1 << 20)
// The worker starts a packet only once this many bytes are queued.
#define DECODE_MIN_INPUT (4096)
// An ordinary feed() reads at most this many times. Reopening fills the ring.
#define DECODE_FEED_READS (8)
// The file reads into a buffer of its own this size, and the bytes are copied
// into the worker's input ring afterwards: no view of the ring reaches Python.
#define DECODE_SCRATCH (2048)

typedef struct {
    audiosample_base_t base;
    audiopump_decode_stream_t *stream;
    mp_obj_t ring;                      // the audiopump.Ring the worker fills
    const audiosample_p_t *ring_proto;
    mp_obj_t file;
    bool loop;
    bool at_eof;                        // the file returned 0 bytes
    bool input_ended;
    bool busy;                          // the file's Python is running for us
    uint8_t *scratch;                   // what the file reads into
    int held;                           // its place in audiopump_decode_rings
} audiopump_decode_obj_t;

// The worker writes into the Ring through a raw pointer, and the Ring is
// heap memory that only this object refers to. If the worker never answers a
// stop, the object's finaliser leaves the stream running, so the Ring has to
// outlive the object: it is rooted here from construction until a stop has
// been acknowledged. One place for each stream the worker can serve.
MP_REGISTER_ROOT_POINTER(mp_obj_t audiopump_decode_rings[AUDIOPUMP_DECODE_MAX_STREAMS]);

extern const mp_obj_type_t audiopump_decode_type;

// --- the sink: an audiopump.Ring, written from the worker ------------------

// The producer's room, as audiopump_ring_sink_write counts it: the capacity less
// what is queued, with the consumer's read position loaded with acquire.
static uint32_t decode_sink_space(void *ring) {
    return audiopump_ring_sink_room(ring);
}

// --- the audiosample protocol: the Ring's, unchanged -----------------------

static void decode_reset_buffer(mp_obj_t self_in, bool single_channel_output,
    uint8_t channel) {
    audiopump_decode_obj_t *self = MP_OBJ_TO_PTR(self_in);
    self->ring_proto->reset_buffer(self->ring, single_channel_output, channel);
}

static audioio_get_buffer_result_t AUDIODSP_HOT decode_get_buffer(
    mp_obj_t self_in, bool single_channel_output, uint8_t channel,
    uint8_t **buffer, uint32_t *buffer_length) {
    audiopump_decode_obj_t *self = MP_OBJ_TO_PTR(self_in);
    // A file that has played to its end, or that the decoder gave up on, has
    // had its last block padded and written, so once the ring holds less than
    // a block there is nothing more to come. Say so, or a mixer voice plays
    // silence for ever. A looping stream never reaches DONE.
    // Read the state before the ring count. The worker publishes the last
    // block before it sets DONE, so that count is final once we see DONE.
    audiopump_decode_stream_t *stream = self->stream;
    // Shutdown abandons any queued audio. Both queries are acquire loads.
    if (stream == NULL || audiopump_decode_stopping(stream)
        || (audiopump_decode_state(stream) == AUDIOPUMP_DECODE_DONE
            && audiopump_ring_readable(MP_OBJ_TO_PTR(self->ring)) < self->base.max_buffer_length)) {
        *buffer = NULL;
        *buffer_length = 0;
        return GET_BUFFER_DONE;
    }
    return self->ring_proto->get_buffer(self->ring, single_channel_output,
        channel, buffer, buffer_length);
}

static const audiosample_p_t audiopump_decode_proto = {
    MP_PROTO_IMPLEMENT(MP_QSTR_protocol_audiosample)
    .reset_buffer = decode_reset_buffer,
    .get_buffer = decode_get_buffer,
};

// --- feeding the input ring -------------------------------------------------

// Opening a Vorbis stream takes about 6 KiB of C stack. Every path that opens
// one, the constructor and a loop's restart, checks for it first.
static void decode_check_stack(void) {
    #if MICROPY_STACK_CHECK
    if (mp_stack_usage() + DECODE_STACK_NEEDED > MP_STATE_THREAD(stack_limit)) {
        mp_raise_msg(&mp_type_RuntimeError,
            MP_ERROR_TEXT("not enough stack to open a Vorbis file here"));
    }
    #endif
}

static void decode_raise_stopped(void) {
    mp_raise_msg(&mp_type_RuntimeError,
        MP_ERROR_TEXT("Decode was stopped by audiopump.shutdown()"));
}

static void decode_check_alive(const audiopump_decode_obj_t *self) {
    if (self->stream == NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("Decode was deinitialised"));
    }
    if (audiopump_decode_stopping(self->stream)) {
        decode_raise_stopped();
    }
}

// Read the file into the input ring's free room, a few reads at most. Returns
// the bytes moved. A read that returns 0 is the end of the file; one that
// returns None has nothing yet, and is not.
static uint32_t decode_fill(audiopump_decode_obj_t *self) {
    uint32_t total = 0;
    mp_obj_t method[3];
    mp_load_method(self->file, MP_QSTR_readinto, method);
    decode_check_alive(self);
    for (int i = 0; i < DECODE_FEED_READS && !self->at_eof; i++) {
        uint32_t room = 0;
        uint8_t *dst = audiopump_decode_input_room(self->stream, &room);
        if (room == 0) {
            break;
        }
        const uint32_t want = room < DECODE_SCRATCH ? room : DECODE_SCRATCH;
        method[2] = mp_obj_new_memoryview('B' | MP_OBJ_ARRAY_TYPECODE_FLAG_RW, want, self->scratch);
        mp_obj_t got = mp_call_method_n_kw(1, 0, method);
        // The file's Python can shut the pump down during a read.
        decode_check_alive(self);
        if (got == mp_const_none) {
            break;
        }
        mp_int_t n = mp_obj_get_int(got);
        decode_check_alive(self);
        if (n <= 0) {
            self->at_eof = true;
            break;
        }
        if ((uint32_t)n > want) {
            n = (mp_int_t)want;
        }
        memcpy(dst, self->scratch, (size_t)n);
        audiopump_decode_input_commit(self->stream, (uint32_t)n);
        total += (uint32_t)n;
        if ((uint32_t)n < want) {
            break;
        }
    }
    return total;
}

// Fill until the input holds `ahead` bytes or the file ends, however short its
// reads are. A read that gives nothing yet (None) stops it. The constructor and
// the rewind both start a stream from here, and a header can be several KiB.
static void decode_fill_all(audiopump_decode_obj_t *self) {
    while (!self->at_eof && decode_fill(self) > 0) {
    }
}

// feed(): move compressed bytes from the file to the worker. Returns how many.
static mp_obj_t decode_feed_body(audiopump_decode_obj_t *self) {
    uint32_t moved = 0;
    if (self->loop && audiopump_decode_rewind_pending(self->stream)) {
        // The worker has played the file to its end and parked. Start it over
        // from the first byte; opening allocates, so it happens here. Check the
        // stack before anything is torn down, so a later feed() can retry.
        decode_check_stack();
        audiopump_decode_rewind(self->stream);
        mp_obj_t seek[4];
        mp_load_method(self->file, MP_QSTR_seek, seek);
        decode_check_alive(self);
        seek[2] = MP_OBJ_NEW_SMALL_INT(0);
        mp_call_method_n_kw(1, 0, seek);
        decode_check_alive(self);
        self->at_eof = false;
        self->input_ended = false;
        decode_fill_all(self);
        moved = audiopump_decode_input_level(self->stream);
        if (self->at_eof) {
            audiopump_decode_input_end(self->stream);
            self->input_ended = true;
        }
        uint32_t rate;
        uint32_t channels;
        int err = audiopump_decode_open(self->stream, &rate, &channels);
        if (err == AUDIOPUMP_DECODE_ENOMEM) {
            mp_raise_msg(&mp_type_MemoryError,
                MP_ERROR_TEXT("Decode could not allocate decoder memory"));
        }
        if (err != 0) {
            mp_raise_msg(&mp_type_OSError,
                MP_ERROR_TEXT("Decode could not reopen the file"));
        }
        return MP_OBJ_NEW_SMALL_INT(moved);
    }
    moved = decode_fill(self);
    if (self->at_eof && !self->input_ended) {
        audiopump_decode_input_end(self->stream);
        self->input_ended = true;
    }
    return MP_OBJ_NEW_SMALL_INT(moved);
}

// File methods can run Python that calls feed(), deinit() or __del__ on
// this Decode while a read or seek is in progress. The busy flag prevents
// those calls from changing or freeing the stream. Restore it on every exit.
static mp_obj_t decode_run_busy(audiopump_decode_obj_t *self,
    mp_obj_t (*body)(audiopump_decode_obj_t *)) {
    const bool was = self->busy;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        self->busy = true;
        mp_obj_t ret = body(self);
        self->busy = was;
        nlr_pop();
        return ret;
    }
    self->busy = was;
    nlr_jump(nlr.ret_val);
}

static mp_obj_t decode_fill_all_body(audiopump_decode_obj_t *self) {
    decode_fill_all(self);
    return mp_const_none;
}

static mp_obj_t decode_feed(mp_obj_t self_in) {
    audiopump_decode_obj_t *self = MP_OBJ_TO_PTR(self_in);
    decode_check_alive(self);
    if (self->busy) {
        mp_raise_msg(&mp_type_RuntimeError,
            MP_ERROR_TEXT("Decode is already reading its file"));
    }
    return decode_run_busy(self, decode_feed_body);
}
static MP_DEFINE_CONST_FUN_OBJ_1(decode_feed_obj, decode_feed);

// stats(): (decoded bytes, slowest packet in us, input starved, PCM full waits,
// state, PCM queued, compressed bytes queued, error)
static mp_obj_t decode_stats(mp_obj_t self_in) {
    audiopump_decode_obj_t *self = MP_OBJ_TO_PTR(self_in);
    decode_check_alive(self);
    audiopump_decode_stats_t st;
    audiopump_decode_stats(self->stream, &st);
    mp_obj_t items[8] = {
        mp_obj_new_int_from_ull(st.decoded_bytes),
        mp_obj_new_int_from_uint(st.max_decode_us),
        mp_obj_new_int_from_uint(st.input_starved),
        mp_obj_new_int_from_uint(st.pcm_full_waits),
        mp_obj_new_int_from_uint(st.state),
        mp_obj_new_int_from_uint(audiopump_ring_readable(MP_OBJ_TO_PTR(self->ring))),
        mp_obj_new_int_from_uint(st.input_level),
        mp_obj_new_int(st.error),
    };
    return mp_obj_new_tuple(8, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(decode_stats_obj, decode_stats);

// --- letting go -------------------------------------------------------------

static bool decode_release(audiopump_decode_obj_t *self) {
    if (self->stream != NULL) {
        if (!audiopump_decode_stop(self->stream)) {
            return false;
        }
        audiopump_decode_free(self->stream);
        self->stream = NULL;
    }
    if (self->held >= 0) {
        MP_STATE_VM(audiopump_decode_rings)[self->held] = MP_OBJ_NULL;
        self->held = -1;
    }
    return true;
}

// Not named *_deinit: the lock-shape check wants a deinit to hold the pump lock
// over its whole body, and this one waits for the worker before it takes it.
static mp_obj_t decode_close(mp_obj_t self_in) {
    audiopump_decode_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->busy) {
        mp_raise_msg(&mp_type_RuntimeError,
            MP_ERROR_TEXT("Decode is reading its file: deinit it afterwards"));
    }
    // Marked first, under the lock: the graph stops pulling from a deinited
    // sample, so the pump thread is not in get_buffer while the stream goes.
    audiodsp_pump_lock_acquire();
    audiosample_mark_deinit(&self->base);
    audiodsp_pump_lock_release();
    if (!decode_release(self)) {
        mp_raise_msg(&mp_type_OSError,
            MP_ERROR_TEXT("the decode worker did not stop"));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(decode_close_obj, decode_close);

// The finaliser. It must not raise: a worker that never answered leaks its
// stream rather than free what it may still be writing, and its Ring stays
// rooted (audiopump_decode_rings) so what it writes into stays there.
static mp_obj_t decode_del(mp_obj_t self_in) {
    audiopump_decode_obj_t *self = MP_OBJ_TO_PTR(self_in);
    // Callable from Python too, so it refuses what deinit() refuses.
    if (self->busy) {
        mp_raise_msg(&mp_type_RuntimeError,
            MP_ERROR_TEXT("Decode is reading its file: deinit it afterwards"));
    }
    // Marked deinitialised first, under the lock, as deinit() does: a soft
    // reset runs every finaliser while the pump may still be pulling.
    audiodsp_pump_lock_acquire();
    audiosample_mark_deinit(&self->base);
    audiodsp_pump_lock_release();
    (void)decode_release(self);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(decode_del_obj, decode_del);

// --- construction -----------------------------------------------------------


// Everything after the place is claimed. It raises on any failure and leaves
// the cleanup to the constructor.
static void decode_build(audiopump_decode_obj_t *self, uint32_t ahead) {
    // Shutdown cannot mark this stream as stopped until it has a worker slot.
    const uint32_t generation = audiopump_decode_shutdown_generation();
    self->scratch = m_new(uint8_t, DECODE_SCRATCH);
    int err = 0;
    self->stream = audiopump_decode_create(ahead,
        DECODE_MIN_INPUT, self->loop, &err);
    if (self->stream == NULL) {
        mp_raise_msg_varg(&mp_type_OSError,
            MP_ERROR_TEXT("Decode could not allocate (%d)"), err);
    }

    // The head of the file, so the decoder can read its headers and its first
    // packet here, on this thread, where allocating is safe.
    decode_run_busy(self, decode_fill_all_body);
    if (generation != audiopump_decode_shutdown_generation()) {
        decode_raise_stopped();
    }
    if (self->at_eof) {
        audiopump_decode_input_end(self->stream);
        self->input_ended = true;
    }
    uint32_t rate = 0;
    uint32_t channels = 0;
    err = audiopump_decode_open(self->stream, &rate, &channels);
    if (err == AUDIOPUMP_DECODE_ENOMEM) {
        mp_raise_msg(&mp_type_MemoryError,
            MP_ERROR_TEXT("Decode could not allocate decoder memory"));
    }
    if (err != 0) {
        mp_raise_msg(&mp_type_ValueError,
            err == AUDIOPUMP_DECODE_ECHANNELS
            ? MP_ERROR_TEXT("Decode takes mono or stereo")
            : MP_ERROR_TEXT("not an Ogg Vorbis file, or its headers are larger than ahead: raise ahead"));
    }

    const uint32_t frames = DECODE_PCM_BLOCK / (channels * 2);
    mp_obj_t ring_args[8] = {
        MP_OBJ_NEW_QSTR(MP_QSTR_sample_rate), mp_obj_new_int_from_uint(rate),
        MP_OBJ_NEW_QSTR(MP_QSTR_channel_count), mp_obj_new_int_from_uint(channels),
        MP_OBJ_NEW_QSTR(MP_QSTR_frames), mp_obj_new_int_from_uint(frames),
        MP_OBJ_NEW_QSTR(MP_QSTR_capacity), MP_OBJ_NEW_SMALL_INT(DECODE_PCM_BLOCKS),
    };
    self->ring = mp_call_function_n_kw(MP_OBJ_FROM_PTR(&audiopump_ring_type),
        0, 4, ring_args);
    audiopump_ring_skip_consumer_digest(self->ring);
    self->ring_proto = mp_proto_get(MP_QSTR_protocol_audiosample,
        self->ring);
    MP_STATE_VM(audiopump_decode_rings)[self->held] = self->ring;

    audiosample_base_t *ring_base = MP_OBJ_TO_PTR(self->ring);
    self->base.sample_rate = ring_base->sample_rate;
    self->base.max_buffer_length = ring_base->max_buffer_length;
    self->base.bits_per_sample = ring_base->bits_per_sample;
    self->base.channel_count = ring_base->channel_count;
    self->base.samples_signed = ring_base->samples_signed;
    self->base.single_buffer = ring_base->single_buffer;

    const audiopump_decode_sink_t sink = {
        .ctx = MP_OBJ_TO_PTR(self->ring),
        .space = decode_sink_space,
        .write = audiopump_ring_sink_write,
        .block = ring_base->max_buffer_length,
    };
    if (generation != audiopump_decode_shutdown_generation()) {
        decode_raise_stopped();
    }
    err = audiopump_decode_start(self->stream, &sink);
    if (err != 0) {
        mp_raise_msg_varg(&mp_type_OSError,
            MP_ERROR_TEXT("Decode could not start (%d)"), err);
    }
}

static uint32_t decode_check_ahead(mp_obj_t arg) {
    // On a 32-bit port the conversion can overflow before the range check.
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_int_t ahead = mp_obj_get_int(arg);
        nlr_pop();
        if (ahead >= 2 * DECODE_MIN_INPUT && ahead <= DECODE_AHEAD_MAX) {
            return (uint32_t)ahead;
        }
    } else if (!mp_obj_exception_match(MP_OBJ_FROM_PTR(nlr.ret_val),
        MP_OBJ_FROM_PTR(&mp_type_OverflowError))) {
        nlr_jump(nlr.ret_val);
    }
    mp_raise_ValueError(MP_ERROR_TEXT("ahead must be 8192 to 1048576"));
}

static mp_obj_t decode_make_new(const mp_obj_type_t *type, size_t n_args,
    size_t n_kw, const mp_obj_t *all_args) {
    enum { ARG_file, ARG_codec, ARG_loop, ARG_ahead };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_file,  MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_codec, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_loop,  MP_ARG_KW_ONLY | MP_ARG_BOOL, { .u_bool = false } },
        { MP_QSTR_ahead, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_obj = MP_OBJ_NEW_SMALL_INT(DECODE_AHEAD_DEFAULT) } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed),
        allowed, args);

    if (args[ARG_codec].u_obj != MP_OBJ_NULL
        && !mp_obj_is_str(args[ARG_codec].u_obj)) {
        mp_raise_ValueError(MP_ERROR_TEXT("codec must be a string"));
    }
    if (args[ARG_codec].u_obj != MP_OBJ_NULL
        && mp_obj_str_get_qstr(args[ARG_codec].u_obj) != MP_QSTR_vorbis) {
        mp_raise_ValueError(MP_ERROR_TEXT("codec must be 'vorbis'"));
    }
    uint32_t ahead = decode_check_ahead(args[ARG_ahead].u_obj);
    if (!audiopump_decode_available()) {
        // Reachable only when the driver set AUDIOPUMP_DECODE_WORKER but left
        // a worker hook empty: a driver mistake, said plainly.
        mp_raise_msg(&mp_type_OSError,
            MP_ERROR_TEXT("the driver has no decode worker"));
    }
    decode_check_stack();

    int held = 0;
    while (held < AUDIOPUMP_DECODE_MAX_STREAMS
           && MP_STATE_VM(audiopump_decode_rings)[held] != MP_OBJ_NULL) {
        held++;
    }
    if (held == AUDIOPUMP_DECODE_MAX_STREAMS) {
        mp_raise_msg(&mp_type_OSError,
            MP_ERROR_TEXT("too many Decode streams"));
    }

    // The pump's finaliser guard is what stops the worker at a soft reset,
    // before the heap under it goes. Armed before this object exists, so no
    // finaliser sweep can find a Decode the guard does not know of.
    audiopump_arm_guard();
    audiopump_decode_obj_t *self = mp_obj_malloc_with_finaliser(
        audiopump_decode_obj_t, &audiopump_decode_type);
    // Claim the place now. The file's own readinto runs Python, which can build
    // another Decode before this one has a ring, and that one must not find
    // this place free. The placeholder is replaced by the ring below.
    MP_STATE_VM(audiopump_decode_rings)[held] = mp_const_none;
    self->held = held;
    self->file = args[ARG_file].u_obj;
    self->loop = args[ARG_loop].u_bool;

    // Anything that raises from here lets the place and the stream go, or eight
    // failed constructions would leave no place for a valid one.
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        decode_build(self, ahead);
        nlr_pop();
        return MP_OBJ_FROM_PTR(self);
    }
    if (self->stream != NULL) {
        // Never started: the worker has nothing of it.
        audiopump_decode_free(self->stream);
        self->stream = NULL;
    }
    MP_STATE_VM(audiopump_decode_rings)[held] = MP_OBJ_NULL;
    self->held = -1;
    nlr_jump(nlr.ret_val);
}

static const mp_rom_map_elem_t audiopump_decode_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_feed), MP_ROM_PTR(&decode_feed_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&decode_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&decode_close_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&decode_del_obj) },
    AUDIOSAMPLE_FIELDS,
};
static MP_DEFINE_CONST_DICT(audiopump_decode_locals,
    audiopump_decode_locals_table);

MP_DEFINE_CONST_OBJ_TYPE(
    audiopump_decode_type,
    MP_QSTR_Decode,
    MP_TYPE_FLAG_HAS_SPECIAL_ACCESSORS,
    make_new, decode_make_new,
    attr, cp_compat_attr,
    locals_dict, &audiopump_decode_locals,
    protocol, &audiopump_decode_proto
    );
