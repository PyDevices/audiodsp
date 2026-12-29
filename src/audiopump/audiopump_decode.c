// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// The worker that decodes Ogg Vorbis beside the pump. See audiopump_decode.h
// for who owns what; this file is the loop and the state machine.
//
// --- what makes it safe ---------------------------------------------------
//
// No mutex. A stream's input ring and its sink are single-producer,
// single-consumer, with the same acquire/release counters audiopump_ring.c
// uses: 32-bit and wrapping, the capacity a power of two so the position is
// the counter masked. The slot table is the hand-over: the interpreter
// publishes a finished stream with a release store, the worker loads it with
// an acquire, so everything the interpreter wrote first is there to read.
//
// Every shared word has one writer. The worker writes `state` (RUN, EOF, DONE)
// and the interpreter writes `stop_req`; neither is ever compare-and-swapped,
// because a stream can sit in external RAM, where the atomic instructions do
// not work, and a lock-based swap beside a plain store loses the store.
//
// A stream leaves the same way. The interpreter stores `stop_req`; the worker, which
// sees it between one packet and the next, clears the slot and only then
// stores the acknowledgement, and that store is its last access. The
// interpreter frees after it reads the acknowledgement, never before. A
// cleared slot is not an acknowledgement: the worker's store is, or a
// shutdown's once the worker is gone.
//
// The worker takes no lock and never waits inside a packet. It does not
// allocate on purpose: the first packet is decoded on the interpreter thread
// so the decoder's state is built there. Tremor's framing pool can still
// refill from the driver's memory hooks as a stream goes on, and a chained
// link allocates its own state, so those hooks have to be safe on the worker
// (docs/how-it-works/pump-ports.md). A stream decodes only while the input holds `in_min` bytes (or has
// ended), so the read callback is never left waiting for a byte; if the input
// runs dry anyway, the stream ends with an error rather than hang.

#include <stdlib.h>
#include <string.h>

#include "shared/audiodsp_c_heap.h"
#include "shared/audiodsp_port.h"
#include "shared/audiodsp_vorbis.h"

#include "audiopump/audiopump_decode.h"

#define LOAD_ACQ(p)     __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define STORE_REL(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)
#define LOAD_RLX(p)     __atomic_load_n((p), __ATOMIC_RELAXED)
#define STORE_RLX(p, v) __atomic_store_n((p), (v), __ATOMIC_RELAXED)

// Planted faults, for tests/pump/decode_worker_test.c to prove it can fail.
// 1: the worker allocates. 2: the worker never acknowledges a stop. 3: the
// worker flushes before it looks at `rewind`, and open() lingers between
// its stores and the release, so the interpreter and worker meet there. 4: start leaves an old
// acknowledgement standing. 5: like 2, and shutdown leaves the slots it could
// not stop. 6: like 5, but the slots are cleared without the acknowledgement a
// released stream owes. 7: stop() takes a cleared slot for a finished stop, and
// the worker is slow between clearing the slot and acknowledging, so a stream
// is freed while the worker still has to write to it (run it under ASan).
// 9: start()
// counts what open() decoded and resets the block position on every start,
// restarts included. 10: like 2, and start() takes a second slot for a stream
// whose stop failed. 11: start() takes a restart on another sink or block.
// 12: the read callback lingers where the producer's last commit can land,
// and 13: the same without looking again.
#ifndef AUDIOPUMP_DECODE_FAULT
#define AUDIOPUMP_DECODE_FAULT (0)
#endif

// PCM decoded per packet at most, in frames.
#define PCM_FRAMES (1024)
// How long the worker sleeps when no stream can move, in microseconds: short
// when a stream is waiting on the sink or the input, long when none is.
#define WAIT_BUSY_US (1000)
#define WAIT_IDLE_US (5000)
// How long the control side waits for the worker, in milliseconds.
#define STOP_WAIT_MS (2000)

struct audiopump_decode_stream {
    audiodsp_vorbis_t *dec;
    audiopump_decode_sink_t sink;
    uint32_t frame;             // bytes per frame
    int16_t *pcm;               // PCM_FRAMES stereo frames of scratch
    uint32_t pend;              // decoded bytes the sink had no room for
    uint32_t pend_at;
    uint32_t primed;            // decoded by open(), before the worker had it
    bool started;               // start() has counted `primed` once

    uint8_t *in;
    uint32_t in_mask;           // capacity - 1
    uint32_t in_min;
    uint32_t in_w;              // interpreter writes, worker reads
    uint32_t in_r;              // worker writes, interpreter reads
    uint32_t in_end;            // interpreter writes
    uint32_t underflow;         // worker: the input ran dry inside a packet
    bool loop;
    uint32_t rewind;            // worker sets: parked at the end, to start over

    uint32_t state;             // the worker writes it, and start() before the hand-over
    uint32_t stop_req;          // the interpreter writes it, the worker reads it
    uint32_t ack;
    int slot;                   // interpreter's: where it sits, or -1

    // Worker's, read by stats() from the interpreter.
    uint32_t dec_lo, dec_hi;
    uint32_t dec_seq;           // odd while the two words above are being written
    uint32_t tail;              // decoded bytes past the last whole block
    uint32_t max_us;
    uint32_t starved;
    uint32_t full_waits;
    int32_t error;
    uint32_t pad;               // silence still to write
    bool flushing;
    bool starving;
    bool waiting_full;
};

static audiopump_decode_stream_t *slots[AUDIOPUMP_DECODE_MAX_STREAMS];
static uint32_t worker_stop;
static uint32_t worker_done;
static bool worker_up;
static uint32_t shutdown_generation;

bool audiopump_decode_available(void) {
    const audiodsp_port_ops_t *p = audiodsp_port();
    return p->worker_start != NULL && p->worker_wake != NULL
           && p->worker_release != NULL && p->sleep_us != NULL;
}

// --- memory: the driver's when it has some, like the decoder's ------------

static void *decode_alloc(size_t n) {
    const audiodsp_port_ops_t *p = audiodsp_port();
    void *m = (p->mem_alloc != NULL && p->mem_realloc != NULL && p->mem_free != NULL)
        ? p->mem_alloc(n) : malloc(n);
    if (m != NULL) {
        memset(m, 0, n);
    }
    return m;
}

static void decode_free(void *m) {
    const audiodsp_port_ops_t *p = audiodsp_port();
    if (p->mem_alloc != NULL && p->mem_realloc != NULL && p->mem_free != NULL) {
        p->mem_free(m);
    } else {
        free(m);
    }
}

// --- the input ring, as the decoder's stream ------------------------------

static long decode_in_read(void *ctx, void *buf, size_t len) {
    audiopump_decode_stream_t *s = ctx;
    // The end flag first: bytes are committed before it is set, so a stream
    // that reads "ended" then sees every byte there is.
    bool ended = LOAD_ACQ(&s->in_end) != 0;
    const uint32_t r = s->in_r;
    uint32_t n = LOAD_ACQ(&s->in_w) - r;
    if (n == 0) {
        #if AUDIOPUMP_DECODE_FAULT == 12 || AUDIOPUMP_DECODE_FAULT == 13
        // Planted: the producer's last commit and end land in this gap.
        audiodsp_port()->sleep_us(200000);
        #endif
        #if AUDIOPUMP_DECODE_FAULT != 13
        if (!ended) {
            // The producer may have committed its last bytes and ended the
            // input since the loads above: look again, end flag first.
            ended = LOAD_ACQ(&s->in_end) != 0;
            if (ended) {
                n = LOAD_ACQ(&s->in_w) - r;
            }
        }
        #endif
        if (n == 0) {
            if (!ended) {
                STORE_RLX(&s->underflow, 1);
            }
            return 0;
        }
    }
    if (n > len) {
        n = (uint32_t)len;
    }
    const uint32_t at = r & s->in_mask;
    uint32_t first = s->in_mask + 1 - at;
    if (first > n) {
        first = n;
    }
    memcpy(buf, s->in + at, first);
    memcpy((uint8_t *)buf + first, s->in, n - first);
    STORE_REL(&s->in_r, r + n);
    return (long)n;
}

static void decode_count(audiopump_decode_stream_t *s, uint32_t bytes);

static const audiodsp_vorbis_io_t decode_io = { decode_in_read, NULL, NULL };

// --- the interpreter's side -----------------------------------------------

audiopump_decode_stream_t *audiopump_decode_create(uint32_t ahead,
    uint32_t min_input, bool loop, int *error) {
    uint32_t cap = 1;
    while (cap < ahead || cap < 2 * min_input) {
        cap <<= 1;
    }
    audiopump_decode_stream_t *s = decode_alloc(sizeof(*s));
    if (s != NULL) {
        s->in = decode_alloc(cap);
        s->pcm = decode_alloc(PCM_FRAMES * 2 * sizeof(int16_t));
    }
    if (s == NULL || s->in == NULL || s->pcm == NULL) {
        if (s != NULL) {
            decode_free(s->in);
            decode_free(s->pcm);
            decode_free(s);
        }
        *error = AUDIOPUMP_DECODE_ENOMEM;
        return NULL;
    }
    s->in_mask = cap - 1;
    s->in_min = min_input;
    s->loop = loop;
    s->slot = -1;
    return s;
}

uint32_t audiopump_decode_input_level(const audiopump_decode_stream_t *s) {
    return LOAD_ACQ(&s->in_w) - LOAD_ACQ(&s->in_r);
}

uint32_t audiopump_decode_input_space(const audiopump_decode_stream_t *s) {
    return s->in_mask + 1 - audiopump_decode_input_level(s);
}

uint8_t *audiopump_decode_input_room(audiopump_decode_stream_t *s, uint32_t *len) {
    const uint32_t at = s->in_w & s->in_mask;
    uint32_t room = audiopump_decode_input_space(s);
    if (room > s->in_mask + 1 - at) {
        room = s->in_mask + 1 - at;
    }
    *len = room;
    return s->in + at;
}

void audiopump_decode_input_commit(audiopump_decode_stream_t *s, uint32_t len) {
    // The bytes are written before the counter that publishes them.
    STORE_REL(&s->in_w, s->in_w + len);
}

void audiopump_decode_input_end(audiopump_decode_stream_t *s) {
    STORE_REL(&s->in_end, 1);
}

int audiopump_decode_open(audiopump_decode_stream_t *s, uint32_t *rate,
    uint32_t *channels) {
    int err = 0;
    s->dec = audiodsp_vorbis_open(&decode_io, s, &err);
    if (s->dec == NULL) {
        if (err == AUDIODSP_VORBIS_ENOMEM) {
            STORE_RLX(&s->error, AUDIODSP_VORBIS_ENOMEM);
            return AUDIOPUMP_DECODE_ENOMEM;
        }
        return AUDIOPUMP_DECODE_EOPEN;
    }
    if (audiodsp_vorbis_channels(s->dec) > 2) {
        audiodsp_vorbis_close(s->dec);
        s->dec = NULL;
        return AUDIOPUMP_DECODE_ECHANNELS;
    }
    s->frame = (uint32_t)audiodsp_vorbis_channels(s->dec) * 2;
    // Decode the first packet here. Tremor builds its synthesis state, and
    // the pool its framing draws from, on the first read; they should be
    // allocated on this thread, so the worker starts with them in place. What
    // it decoded waits to be written, and the worker writes it first.
    s->pend = 0;
    s->primed = 0;
    if (audiopump_decode_input_level(s) >= s->in_min || LOAD_ACQ(&s->in_end)) {
        const long got = audiodsp_vorbis_read(s->dec, s->pcm, PCM_FRAMES);
        if (got == AUDIODSP_VORBIS_ENOMEM) {
            audiodsp_vorbis_close(s->dec);
            s->dec = NULL;
            STORE_RLX(&s->error, AUDIODSP_VORBIS_ENOMEM);
            return AUDIOPUMP_DECODE_ENOMEM;
        }
        if (got > 0) {
            s->pend = s->primed = (uint32_t)got * s->frame;
            s->pend_at = 0;
            if (s->sink.block != 0) {
                // Started already: this is a rewind, and the worker is parked.
                decode_count(s, s->primed);
                s->tail = (s->tail + s->primed) % s->sink.block;
            }
        }
    }
    *channels = (uint32_t)audiodsp_vorbis_channels(s->dec);
    *rate = (uint32_t)audiodsp_vorbis_sample_rate(s->dec);
    if (LOAD_RLX(&s->error) == AUDIODSP_VORBIS_ENOMEM) {
        STORE_RLX(&s->error, 0);
    }
    #if AUDIOPUMP_DECODE_FAULT == 3
    audiodsp_port()->sleep_us(30000);
    #endif
    // Everything above is the worker's to read once this is stored.
    STORE_REL(&s->rewind, 0);
    return 0;
}

bool audiopump_decode_rewind_pending(const audiopump_decode_stream_t *s) {
    return LOAD_ACQ(&s->rewind) != 0;
}

void audiopump_decode_rewind(audiopump_decode_stream_t *s) {
    audiodsp_vorbis_close(s->dec);
    s->dec = NULL;
    // The worker is parked until open() publishes the new decoder. Discard
    // input left by an earlier rewind attempt before seeking back again.
    STORE_RLX(&s->in_r, 0);
    STORE_RLX(&s->in_w, 0);
    STORE_RLX(&s->underflow, 0);
    STORE_REL(&s->in_end, 0);
}

static void decode_wait_ms(uint32_t ms) {
    audiodsp_port()->sleep_us((uint64_t)ms * 1000);
}

static void decode_worker(void *arg);

static int decode_worker_ensure(void) {
    const audiodsp_port_ops_t *p = audiodsp_port();
    if (!audiopump_decode_available()) {
        return AUDIOPUMP_DECODE_ENOWORK;
    }
    if (worker_up) {
        return 0;
    }
    // A negative core and priority: the driver picks, beside and below the pump.
    const audiodsp_port_thread_cfg_t cfg = { -1, -1, 16 * 1024, true };
    int where = -1;
    STORE_REL(&worker_stop, 0);
    STORE_REL(&worker_done, 0);
    if (!p->worker_start(decode_worker, NULL, &cfg, &where)) {
        return AUDIOPUMP_DECODE_ENOWORK;
    }
    worker_up = true;
    return 0;
}

int audiopump_decode_start(audiopump_decode_stream_t *s,
    const audiopump_decode_sink_t *sink) {
    // A stream whose stop did not come back is still the worker's, in its old
    // slot. Starting it would give it a second slot and rewrite what the
    // worker may be reading.
    #if AUDIOPUMP_DECODE_FAULT != 10
    if (s->slot >= 0) {
        return AUDIOPUMP_DECODE_EBUSY;
    }
    #endif
    #if AUDIOPUMP_DECODE_FAULT != 11
    // The block position kept across a restart is a count into a block of
    // this size, in this sink; another sink or block would make the final pad
    // wrong, or wrap.
    if (s->started && (sink->block != s->sink.block || sink->ctx != s->sink.ctx)) {
        return AUDIOPUMP_DECODE_ESINK;
    }
    #endif
    int slot = 0;
    while (slot < AUDIOPUMP_DECODE_MAX_STREAMS && LOAD_ACQ(&slots[slot]) != NULL) {
        slot++;
    }
    if (slot == AUDIOPUMP_DECODE_MAX_STREAMS) {
        return AUDIOPUMP_DECODE_ESLOTS;
    }
    const int err = decode_worker_ensure();
    if (err != 0) {
        return err;
    }
    s->sink = *sink;
    s->slot = slot;
    // A stream stopped before leaves its acknowledgement set; a stop of this
    // run has to wait for its own.
    #if AUDIOPUMP_DECODE_FAULT != 4
    STORE_REL(&s->ack, 0);
    #endif
    // The flush state stays as it was: a stream stopped in the middle of its
    // padding finishes it, and one that reached its end goes straight back to
    // DONE, with nothing more to write.
    // The first start after open() counts what open() decoded and sets the
    // block position from it. A restart carries on from where the stream
    // stopped: that PCM was counted when it was decoded or at the first start,
    // and `tail` is how far into a block the sink already is.
    #if AUDIOPUMP_DECODE_FAULT != 9
    if (!s->started) {
    #endif
        decode_count(s, s->primed);
        s->tail = s->primed % sink->block;
    #if AUDIOPUMP_DECODE_FAULT != 9
        s->started = true;
    }
    #endif
    STORE_REL(&s->stop_req, 0);
    STORE_REL(&s->state, AUDIOPUMP_DECODE_RUN);
    STORE_REL(&slots[slot], s);
    audiodsp_port()->worker_wake();
    return 0;
}

bool audiopump_decode_stop(audiopump_decode_stream_t *s) {
    STORE_REL(&s->stop_req, 1);
    #if AUDIOPUMP_DECODE_FAULT == 7
    // Planted: give the worker time to reap before this thread looks, and take
    // the old shortcut that believed a cleared slot meant a finished stop.
    audiodsp_port()->sleep_us(10000);
    if (s->slot >= 0 && LOAD_ACQ(&slots[s->slot]) != s) {
        s->slot = -1;
    }
    #endif
    if (s->slot < 0) {
        return true;
    }
    if (worker_up) {
        audiodsp_port()->worker_wake();
        for (uint32_t waited = 0; LOAD_ACQ(&s->ack) == 0; waited++) {
            if (waited >= STOP_WAIT_MS) {
                return false;
            }
            decode_wait_ms(1);
        }
    } else {
        // No worker is running, so none can be holding it. The slot may have
        // been given to another stream since a shutdown let this one go.
        if (LOAD_ACQ(&slots[s->slot]) == s) {
            STORE_REL(&slots[s->slot], (audiopump_decode_stream_t *)NULL);
        }
    }
    s->slot = -1;
    return true;
}

void audiopump_decode_free(audiopump_decode_stream_t *s) {
    if (s == NULL) {
        return;
    }
    audiodsp_vorbis_close(s->dec);
    decode_free(s->in);
    decode_free(s->pcm);
    decode_free(s);
}

uint32_t audiopump_decode_state(const audiopump_decode_stream_t *s) {
    return LOAD_ACQ(&s->state);
}

bool audiopump_decode_stopping(const audiopump_decode_stream_t *s) {
    return LOAD_ACQ(&s->stop_req) != 0;
}

void audiopump_decode_stats(const audiopump_decode_stream_t *s,
    audiopump_decode_stats_t *out) {
    uint32_t hi, lo, seq;
    do {
        seq = LOAD_ACQ(&s->dec_seq);
        hi = LOAD_ACQ(&s->dec_hi);
        lo = LOAD_ACQ(&s->dec_lo);
    } while ((seq & 1) || seq != LOAD_ACQ(&s->dec_seq));
    out->decoded_bytes = ((uint64_t)hi << 32) | lo;
    out->max_decode_us = LOAD_RLX(&s->max_us);
    out->input_starved = LOAD_RLX(&s->starved);
    out->pcm_full_waits = LOAD_RLX(&s->full_waits);
    out->state = LOAD_ACQ(&s->state);
    out->input_level = audiopump_decode_input_level(s);
    out->error = LOAD_RLX(&s->error);
}

// The worker is gone, or never was: let go of whatever stream still holds a
// slot, as if it had been reaped. Its acknowledgement is set here, by the one
// thread left, so a later stop() of it waits for nothing and never mistakes a
// slot the worker is still reaping for one that was released.
static void decode_release_slots(void) {
    for (int i = 0; i < AUDIOPUMP_DECODE_MAX_STREAMS; i++) {
        audiopump_decode_stream_t *s = LOAD_ACQ(&slots[i]);
        if (s != NULL) {
            STORE_REL(&slots[i], (audiopump_decode_stream_t *)NULL);
            #if AUDIOPUMP_DECODE_FAULT != 6
            STORE_REL(&s->ack, 1);
            #endif
        }
    }
}

uint32_t audiopump_decode_shutdown_generation(void) {
    return LOAD_ACQ(&shutdown_generation);
}

void audiopump_decode_shutdown(void) {
    __atomic_add_fetch(&shutdown_generation, 1, __ATOMIC_RELEASE);
    for (int i = 0; i < AUDIOPUMP_DECODE_MAX_STREAMS; i++) {
        audiopump_decode_stream_t *s = LOAD_ACQ(&slots[i]);
        if (s != NULL) {
            audiopump_decode_stop(s);
        }
    }
    if (!worker_up) {
        decode_release_slots();
        return;
    }
    const audiodsp_port_ops_t *p = audiodsp_port();
    STORE_REL(&worker_stop, 1);
    for (uint32_t waited = 0; LOAD_ACQ(&worker_done) == 0 && waited < STOP_WAIT_MS; waited++) {
        p->worker_wake();
        decode_wait_ms(1);
    }
    p->worker_release();
    worker_up = false;
    // The worker has finished or been released, so no stream is served any
    // more. A stop that timed out left its slot; the next worker, after a soft
    // reset, must not find it and read memory that has gone.
    #if AUDIOPUMP_DECODE_FAULT != 5
    decode_release_slots();
    #endif
}

// --- the worker's side ----------------------------------------------------

static void decode_count(audiopump_decode_stream_t *s, uint32_t bytes) {
    uint64_t total = (((uint64_t)s->dec_hi << 32) | s->dec_lo) + bytes;
    // A sequence word around the two halves, so stats() never reads a low word
    // that has wrapped beside a high word that has not: the count would drop.
    STORE_REL(&s->dec_seq, s->dec_seq + 1);
    STORE_REL(&s->dec_lo, (uint32_t)total);
    STORE_REL(&s->dec_hi, (uint32_t)(total >> 32));
    STORE_REL(&s->dec_seq, s->dec_seq + 1);
}

// Write what is waiting, to the sink. True when everything went.
static bool decode_flush(audiopump_decode_stream_t *s) {
    while (s->pend > 0) {
        uint32_t took = s->sink.write(s->sink.ctx,
            (const uint8_t *)s->pcm + s->pend_at, s->pend);
        if (took == 0) {
            if (!s->waiting_full) {
                s->waiting_full = true;
                STORE_RLX(&s->full_waits, s->full_waits + 1);
            }
            return false;
        }
        s->waiting_full = false;
        s->pend_at += took;
        s->pend -= took;
    }
    return true;
}

// The worker is the only writer of `state` once the stream is published, so a
// plain release store moves it: no compare-and-swap, which would not work on a
// word in external RAM and could lose a store made without it.
static void decode_set(audiopump_decode_stream_t *s, uint32_t to) {
    STORE_REL(&s->state, to);
}

// One packet's worth of work for one stream. True when it moved.
static bool decode_step(audiopump_decode_stream_t *s) {
    // A parked stream is the interpreter's: it is rewriting pend, pend_at, pcm,
    // tail and the counters until its release store clears `rewind`. Look at
    // `rewind` (acquire) before touching any of them, flush included.
    #if AUDIOPUMP_DECODE_FAULT == 3
    if (!decode_flush(s) || LOAD_ACQ(&s->rewind)) {
        return false;
    }
    #else
    if (LOAD_ACQ(&s->rewind) || !decode_flush(s)) {
        return false;
    }
    #endif
    if (s->flushing) {
        // The last partial block, finished with silence so the sink hands it out.
        while (s->pad > 0) {
            uint32_t n = s->pad < PCM_FRAMES * 2 * 2 ? s->pad : PCM_FRAMES * 2 * 2;
            memset(s->pcm, 0, n);
            s->pend = n;
            s->pend_at = 0;
            s->pad -= n;
            if (!decode_flush(s)) {
                return true;
            }
        }
        // The sink is on a block boundary now.
        s->tail = 0;
        decode_set(s, AUDIOPUMP_DECODE_DONE);
        return true;
    }

    const bool ended = LOAD_ACQ(&s->in_end) != 0;
    if (!ended && audiopump_decode_input_level(s) < s->in_min) {
        if (!s->starving) {
            s->starving = true;
            STORE_RLX(&s->starved, s->starved + 1);
        }
        return false;
    }
    s->starving = false;

    const uint32_t space = s->sink.space(s->sink.ctx);
    if (space < s->sink.block) {
        if (!s->waiting_full) {
            s->waiting_full = true;
            STORE_RLX(&s->full_waits, s->full_waits + 1);
        }
        return false;
    }
    s->waiting_full = false;

    #if AUDIOPUMP_DECODE_FAULT == 1
    decode_free(decode_alloc(16));
    #endif

    uint32_t frames = space / s->frame;
    if (frames > PCM_FRAMES) {
        frames = PCM_FRAMES;
    }
    const audiodsp_port_ops_t *p = audiodsp_port();
    const uint64_t t0 = p->now_us != NULL ? p->now_us() : 0;
    const long got = audiodsp_vorbis_read(s->dec, s->pcm, frames);
    if (p->now_us != NULL) {
        const uint32_t us = (uint32_t)(p->now_us() - t0);
        if (us > s->max_us) {
            STORE_RLX(&s->max_us, us);
        }
    }

    if (got > 0) {
        s->pend = (uint32_t)got * s->frame;
        s->pend_at = 0;
        decode_count(s, s->pend);
        s->tail = (s->tail + s->pend) % s->sink.block;
        decode_flush(s);
        return true;
    }
    // The end of the stream, or a decoder error, or an input that ran dry
    // inside a packet: all three end it, and the last says so.
    if (got < 0) {
        STORE_RLX(&s->error, (int32_t)got);
    } else if (LOAD_RLX(&s->underflow)) {
        STORE_RLX(&s->error, AUDIODSP_VORBIS_EREAD);
        STORE_RLX(&s->starved, s->starved + 1);
    }
    if (s->loop && got == 0 && !LOAD_RLX(&s->underflow)) {
        // The decoder is the interpreter's again until it starts over; the
        // block in progress stays unfinished, to be filled by the next pass.
        STORE_REL(&s->rewind, 1);
        return true;
    }
    s->pad = s->tail != 0 ? s->sink.block - s->tail : 0;
    s->flushing = true;
    decode_set(s, AUDIOPUMP_DECODE_EOF);
    return true;
}

// Let go of every stream the interpreter has asked to stop.
static void decode_reap(void) {
    for (uint32_t i = 0; i < AUDIOPUMP_DECODE_MAX_STREAMS; i++) {
        audiopump_decode_stream_t *s = LOAD_ACQ(&slots[i]);
        if (s != NULL && LOAD_ACQ(&s->stop_req) != 0) {
            #if AUDIOPUMP_DECODE_FAULT != 2 && AUDIOPUMP_DECODE_FAULT != 5 && AUDIOPUMP_DECODE_FAULT != 6 \
            && AUDIOPUMP_DECODE_FAULT != 10
            // The slot first, then the acknowledgement: the last touch.
            STORE_REL(&slots[i], (audiopump_decode_stream_t *)NULL);
            #if AUDIOPUMP_DECODE_FAULT == 7
            audiodsp_port()->sleep_us(20000);
            #endif
            STORE_REL(&s->ack, 1);
            #endif
        }
    }
}

static void decode_worker(void *arg) {
    (void)arg;
    const audiodsp_port_ops_t *p = audiodsp_port();
    uint32_t first = 0;
    while (!LOAD_ACQ(&worker_stop)) {
        bool moved = false;
        bool waiting = false;
        for (uint32_t k = 0; k < AUDIOPUMP_DECODE_MAX_STREAMS; k++) {
            // The stop flag, and every stream's stop request, between every two
            // packets: a stop waits for at most the packet in progress.
            if (LOAD_ACQ(&worker_stop)) {
                break;
            }
            decode_reap();
            const uint32_t i = (first + k) % AUDIOPUMP_DECODE_MAX_STREAMS;
            audiopump_decode_stream_t *s = LOAD_ACQ(&slots[i]);
            if (s == NULL) {
                continue;
            }
            const uint32_t st = LOAD_ACQ(&s->state);
            if ((st == AUDIOPUMP_DECODE_RUN || st == AUDIOPUMP_DECODE_EOF)
                && LOAD_ACQ(&s->stop_req) == 0) {
                if (decode_step(s)) {
                    moved = true;
                } else {
                    waiting = true;
                }
            }
        }
        first = (first + 1) % AUDIOPUMP_DECODE_MAX_STREAMS;
        if (!moved) {
            p->sleep_us(waiting ? WAIT_BUSY_US : WAIT_IDLE_US);
        }
    }
    STORE_REL(&worker_done, 1);
}
