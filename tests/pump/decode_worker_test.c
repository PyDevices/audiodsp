// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// The decode worker's gates, in plain C with a pthread stand-in for the
// driver's worker hooks. tests/pump/decode_worker.sh builds this and runs it,
// then builds it again with each fault planted in the worker and makes sure
// every one fails.
//
//     decode_worker_test <case> <fixture.ogg> [--fault WHICH]
//
// Cases: crc, chain, loop, race, restart, eofrestart, stopfree, shutdown, starve, slots, stop, alloc. Faults: flip (crc,
// chain), nofeed (starve), skip (slots), and the two the script plants in the
// worker with -DAUDIOPUMP_DECODE_FAULT (deaf for stop, alloc for alloc, rewind-flush for race, stale-ack for
// restart, and two more for shutdown).

#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <stddef.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "shared/audiodsp_port.h"
#include "shared/audiodsp_vorbis.h"
#include "audiopump/audiopump_decode.h"

// --- the stand-in driver ----------------------------------------------------

static pthread_t worker_thread;
static bool worker_started;
static pthread_mutex_t wake_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t wake_cond = PTHREAD_COND_INITIALIZER;
static uint32_t wakes;
static volatile uint32_t worker_allocs;

typedef struct { void (*entry)(void *); void *arg; } worker_args_t;
static worker_args_t worker_args;

static void *worker_main(void *p) {
    (void)p;
    worker_args.entry(worker_args.arg);
    return NULL;
}

static bool t_worker_start(void (*entry)(void *), void *arg,
    const audiodsp_port_thread_cfg_t *cfg, int *where) {
    (void)cfg;
    worker_args.entry = entry;
    worker_args.arg = arg;
    *where = -1;
    worker_started = pthread_create(&worker_thread, NULL, worker_main, NULL) == 0;
    return worker_started;
}

static void t_worker_wake(void) {
    pthread_mutex_lock(&wake_lock);
    wakes++;
    pthread_cond_signal(&wake_cond);
    pthread_mutex_unlock(&wake_lock);
}

static void t_worker_release(void) {
    if (worker_started) {
        pthread_join(worker_thread, NULL);
        worker_started = false;
    }
}

static void t_sleep_us(uint64_t us) {
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    t.tv_nsec += (long)(us % 1000000) * 1000;
    t.tv_sec += (time_t)(us / 1000000) + t.tv_nsec / 1000000000;
    t.tv_nsec %= 1000000000;
    pthread_mutex_lock(&wake_lock);
    pthread_cond_timedwait(&wake_cond, &wake_lock, &t);
    pthread_mutex_unlock(&wake_lock);
}

static uint64_t t_now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000 + (uint64_t)t.tv_nsec / 1000;
}

// The decoder's memory comes through here, so a call made on the worker's
// thread is an allocation the worker made.
static void note_alloc(void) {
    if (worker_started && pthread_equal(pthread_self(), worker_thread)) {
        __atomic_add_fetch(&worker_allocs, 1, __ATOMIC_RELAXED);
    }
}
static void *t_alloc(size_t n) { note_alloc(); return malloc(n); }
static void *t_realloc(void *p, size_t n) { note_alloc(); return realloc(p, n); }
static void t_free(void *p) { note_alloc(); free(p); }

// The table is part of the native-module ABI, so it only grows at the end: the
// shutdown hook follows the worker trio.
_Static_assert(offsetof(audiodsp_port_ops_t, worker_start) > offsetof(audiodsp_port_ops_t, render_kick),
    "worker_start sits after render_kick");
_Static_assert(offsetof(audiodsp_port_ops_t, worker_wake) > offsetof(audiodsp_port_ops_t, worker_start),
    "worker_wake follows worker_start");
_Static_assert(offsetof(audiodsp_port_ops_t, thread_unblock_sink) == offsetof(audiodsp_port_ops_t, worker_release) + sizeof(void (*)(void)),
    "the shutdown hook follows the worker hooks");
_Static_assert(sizeof(audiodsp_port_ops_t) == offsetof(audiodsp_port_ops_t, thread_unblock_sink) + sizeof(void (*)(void)),
    "thread_unblock_sink is the last member");

static audiodsp_port_ops_t ops = {
    .name = "pthread-test",
    .worker_start = t_worker_start,
    .worker_wake = t_worker_wake,
    .worker_release = t_worker_release,
    .sleep_us = t_sleep_us,
    .now_us = t_now_us,
    .mem_alloc = t_alloc,
    .mem_realloc = t_realloc,
    .mem_free = t_free,
};

const audiodsp_port_ops_t *audiodsp_port_driver(void) {
    return &ops;
}

// --- a sink: a ring the main thread drains ---------------------------------

typedef struct {
    uint8_t *buf;
    uint32_t cap, block, w, r;
} sink_t;

static uint32_t sink_space(void *ctx) {
    sink_t *k = ctx;
    return k->cap - (k->w - __atomic_load_n(&k->r, __ATOMIC_ACQUIRE));
}

// The stream whose parked state case_race watches, and the writes the worker
// made to its sink while it was parked: it must make none.
static audiopump_decode_stream_t *watched;
static int parked_writes;

static uint32_t sink_write(void *ctx, const uint8_t *src, uint32_t len) {
    audiopump_decode_stream_t *w = __atomic_load_n(&watched, __ATOMIC_ACQUIRE);
    if (w != NULL && audiopump_decode_rewind_pending(w)) {
        __atomic_fetch_add(&parked_writes, 1, __ATOMIC_RELAXED);
    }
    sink_t *k = ctx;
    const uint32_t room = sink_space(ctx);
    const uint32_t n = len < room ? len : room;
    for (uint32_t i = 0; i < n; i++) {
        k->buf[(k->w + i) % k->cap] = src[i];
    }
    __atomic_store_n(&k->w, k->w + n, __ATOMIC_RELEASE);
    return n;
}

// The consumer: a copy of everything the sink was given, in order.
static uint8_t *got;
static size_t got_len, got_cap;

static void sink_drain(sink_t *k) {
    const uint32_t w = __atomic_load_n(&k->w, __ATOMIC_ACQUIRE);
    uint32_t n = w - k->r;
    if (got_len + n > got_cap) {
        got_cap = (got_len + n) * 2;
        got = realloc(got, got_cap);
    }
    for (uint32_t i = 0; i < n; i++) {
        got[got_len++] = k->buf[(k->r + i) % k->cap];
    }
    __atomic_store_n(&k->r, k->r + n, __ATOMIC_RELEASE);
}

static sink_t *sink_new(uint32_t cap, uint32_t block, audiopump_decode_sink_t *s) {
    sink_t *k = calloc(1, sizeof(*k));
    k->buf = malloc(cap);
    k->cap = cap;
    k->block = block;
    *s = (audiopump_decode_sink_t){ k, sink_space, sink_write, block };
    return k;
}

// --- the file, and what the decoder gives for it read directly ----------------

static uint8_t *data;
static size_t data_len;

typedef struct { const uint8_t *p; size_t n, at; } mem_t;
static long mem_read(void *c, void *b, size_t len) {
    mem_t *m = c;
    size_t n = m->n - m->at < len ? m->n - m->at : len;
    memcpy(b, m->p + m->at, n);
    m->at += n;
    return (long)n;
}
static int mem_seek(void *c, int64_t off, int whence) {
    mem_t *m = c;
    int64_t at = whence == 0 ? off : whence == 1 ? (int64_t)m->at + off : (int64_t)m->n + off;
    if (at < 0 || at > (int64_t)m->n) {
        return -1;
    }
    m->at = (size_t)at;
    return 0;
}
static long mem_tell(void *c) { return (long)((mem_t *)c)->at; }
static const audiodsp_vorbis_io_t mem_io = { mem_read, mem_seek, mem_tell };

// `copies` of the file back to back, decoded the way a VorbisDecoder reads a
// seekable file. Returns the PCM and its length.
static uint8_t *direct(int copies, size_t *len, uint32_t *channels, uint32_t *rate) {
    uint8_t *all = malloc(data_len * (size_t)copies);
    for (int i = 0; i < copies; i++) {
        memcpy(all + data_len * (size_t)i, data, data_len);
    }
    mem_t m = { all, data_len * (size_t)copies, 0 };
    int err;
    audiodsp_vorbis_t *v = audiodsp_vorbis_open(&mem_io, &m, &err);
    if (v == NULL) {
        printf("FAIL direct open: %s\n", audiodsp_vorbis_strerror(err));
        exit(1);
    }
    *channels = (uint32_t)audiodsp_vorbis_channels(v);
    *rate = (uint32_t)audiodsp_vorbis_sample_rate(v);
    size_t cap = 1 << 20, n = 0;
    uint8_t *pcm = malloc(cap);
    long frames;
    int16_t blk[1024 * 2];
    while ((frames = audiodsp_vorbis_read(v, blk, 1024)) > 0) {
        size_t b = (size_t)frames * *channels * 2;
        if (n + b > cap) {
            cap *= 2;
            pcm = realloc(pcm, cap);
        }
        memcpy(pcm + n, blk, b);
        n += b;
    }
    audiodsp_vorbis_close(v);
    free(all);
    *len = n;
    return pcm;
}

// --- helpers ----------------------------------------------------------------

static int failures;
static void check(bool ok, const char *what) {
    printf("%s %s\n", ok ? "ok  " : "FAIL", what);
    if (!ok) {
        failures++;
    }
}

typedef struct {
    mem_t file;
    bool scanning;
    bool explicit_retry;
    unsigned stalled_reads;
} stalled_seek_t;

static long stalled_seek_read(void *ctx, void *buf, size_t len) {
    stalled_seek_t *s = ctx;
    if (!s->scanning) {
        return mem_read(&s->file, buf, len);
    }
    errno = EAGAIN;
    // Bound the test independently of the decoder's backwards search.
    if (++s->stalled_reads > 32) {
        return -1;
    }
    return s->explicit_retry ? AUDIODSP_VORBIS_EAGAIN : 0;
}

static int stalled_seek(void *ctx, int64_t offset, int whence) {
    stalled_seek_t *s = ctx;
    if (whence == SEEK_END) {
        s->scanning = true;
    }
    return mem_seek(&s->file, offset, whence);
}

static long stalled_seek_tell(void *ctx) {
    return mem_tell(&((stalled_seek_t *)ctx)->file);
}

static void case_seekgap(void) {
    const audiodsp_vorbis_io_t io = { stalled_seek_read, stalled_seek, stalled_seek_tell };
    for (int retry = 0; retry < 2; retry++) {
        stalled_seek_t s = { .file = { data, data_len, 0 }, .explicit_retry = retry != 0 };
        int err;
        audiodsp_vorbis_t *v = audiodsp_vorbis_open(&io, &s, &err);
        printf("     %s EAGAIN: %u reads, error %d\n",
            retry ? "explicit" : "incidental", s.stalled_reads, err);
        if (retry) {
            check(v == NULL && err == AUDIODSP_VORBIS_EAGAIN && s.stalled_reads == 1,
                "a seek probe returns an explicit retry on its first read");
        } else {
            check(v == NULL && err == AUDIODSP_VORBIS_EREAD
                && s.stalled_reads > 0 && s.stalled_reads <= 32,
                "a seek probe with no readable pages ends with a read error");
        }
        audiodsp_vorbis_close(v);
    }
}

static bool fault_is(const char *fault, const char *name) {
    return fault != NULL && strcmp(fault, name) == 0;
}

// Push `n` bytes of `src` into the stream's input, waiting for room. The sink
// is drained while it waits, so a stream that fills the sink does not stall it.
static void push(audiopump_decode_stream_t *s, sink_t *k, const uint8_t *src, size_t n) {
    while (n > 0) {
        uint32_t room;
        uint8_t *dst = audiopump_decode_input_room(s, &room);
        if (room == 0) {
            if (k != NULL) {
                sink_drain(k);
            }
            struct timespec t = { 0, 200000 };
            nanosleep(&t, NULL);
            continue;
        }
        uint32_t c = room < n ? room : (uint32_t)n;
        memcpy(dst, src, c);
        audiopump_decode_input_commit(s, c);
        src += c;
        n -= c;
    }
}

// Drain until the state is `want` or two seconds pass.
static bool wait_state(audiopump_decode_stream_t *s, sink_t *k, uint32_t want) {
    for (int i = 0; i < 10000; i++) {
        sink_drain(k);
        audiopump_decode_stats_t st;
        audiopump_decode_stats(s, &st);
        if (st.state == want) {
            sink_drain(k);
            return true;
        }
        struct timespec t = { 0, 200000 };
        nanosleep(&t, NULL);
    }
    return false;
}

static audiopump_decode_stream_t *make(uint32_t ahead, uint32_t min, bool loop,
    sink_t **k, uint32_t block, uint32_t sink_cap) {
    int err = 0;
    audiopump_decode_stream_t *s = audiopump_decode_create(ahead, min, loop, &err);
    if (s == NULL) {
        printf("FAIL create %d\n", err);
        exit(1);
    }
    audiopump_decode_sink_t sk;
    *k = sink_new(sink_cap, block, &sk);
    (void)sk;
    return s;
}

static int start(audiopump_decode_stream_t *s, sink_t *k, uint32_t *channels, uint32_t *rate) {
    int err = audiopump_decode_open(s, rate, channels);
    if (err != 0) {
        return err;
    }
    audiopump_decode_sink_t sk = { k, sink_space, sink_write, k->block };
    return audiopump_decode_start(s, &sk);
}

// What the stream should have written for `copies` of the file: the direct
// decode, padded with silence to a whole block.
static bool matches(int copies, uint32_t block, const char *what) {
    size_t len;
    uint32_t ch, rate;
    uint8_t *want = direct(copies, &len, &ch, &rate);
    size_t padded = (len + block - 1) / block * block;
    bool ok = got_len == padded && memcmp(got, want, len) == 0;
    for (size_t i = len; ok && i < padded; i++) {
        ok = got[i] == 0;
    }
    printf("     %s: %zu bytes through the worker, %zu direct (+%zu silence)\n",
        what, got_len, len, padded - len);
    free(want);
    return ok;
}

static void case_crc(int copies, const char *fault, uint32_t ahead, bool allocs) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(ahead, 2048, false, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    uint8_t *bytes = malloc(data_len * (size_t)copies);
    for (int i = 0; i < copies; i++) {
        memcpy(bytes + data_len * (size_t)i, data, data_len);
    }
    if (fault_is(fault, "flip")) {
        bytes[data_len / 2] ^= 0x55;
    }
    // Enough for the headers, then the worker eats while the rest is pushed.
    uint32_t first = ahead < data_len ? ahead : (uint32_t)data_len;
    push(s, k, bytes, first);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens on the queued bytes");
    push(s, k, bytes + first, data_len * (size_t)copies - first);
    audiopump_decode_input_end(s);
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "the stream reaches DONE");
    audiopump_decode_stats_t st;
    audiopump_decode_stats(s, &st);
    check(matches(copies, 1024, "PCM"), "the PCM equals a direct read of the same file");
    check(st.error == 0 && st.decoded_bytes > 0, "no error, and the decoded bytes counted");
    // Tremor draws small framing records from a pool that fills on first use;
    // a chained file also parses headers again at each link. What must not
    // happen is an allocation per packet.
    if (allocs) {
        printf("     %u allocations on the worker\n", worker_allocs);
        check(worker_allocs <= 8, "the worker does not allocate as it decodes");
    }
    check(audiopump_decode_stop(s), "stop is acknowledged");
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
    free(bytes);
}

static void case_starve(const char *fault) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(8192, 4096, false, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    push(s, k, data, 6000);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    for (int i = 0; i < 200; i++) {
        sink_drain(k);
        struct timespec t = { 0, 1000000 };
        nanosleep(&t, NULL);
    }
    audiopump_decode_stats_t st;
    audiopump_decode_stats(s, &st);
    check(st.input_starved == 1 && st.state == AUDIOPUMP_DECODE_RUN,
        "an input that ran short is counted once and the stream waits");
    size_t before = got_len;
    if (!fault_is(fault, "nofeed")) {
        push(s, k, data + 6000, data_len - 6000);
        audiopump_decode_input_end(s);
    }
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "fed again, it finishes");
    check(got_len > before && matches(1, 1024, "PCM"), "and its PCM is the whole file's");
    audiopump_decode_stop(s);
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

static void case_loop(const char *fault) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(16384, 2048, true, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    push(s, k, data, data_len);
    audiopump_decode_input_end(s);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    // Four passes: the first, and three starts over. Each is allowed to play
    // out and park before the next begins, and the last before anything is
    // compared.
    const int passes = 4;
    for (int pass = 1; pass <= passes; pass++) {
        bool parked = false;
        for (int i = 0; i < 5000 && !parked; i++) {
            sink_drain(k);
            parked = audiopump_decode_rewind_pending(s);
            struct timespec t = { 0, 200000 };
            nanosleep(&t, NULL);
        }
        check(parked, "a looping stream parks at the end of the file");
        if (fault_is(fault, "stuck")) {
            break;
        }
        if (pass == passes) {
            break;
        }
        audiopump_decode_rewind(s);
        push(s, k, data, data_len);
        audiopump_decode_input_end(s);
        check(audiopump_decode_open(s, &rate, &ch) == 0, "and starts over from the top");
    }
    sink_drain(k);
    size_t len;
    uint32_t c2, r2;
    // Each pass is the file decoded from its start, so the whole is one
    // direct decode of it, four times over.
    uint8_t *one = direct(1, &len, &c2, &r2);
    uint8_t *want = malloc(len * (size_t)passes);
    for (int i = 0; i < passes; i++) {
        memcpy(want + len * (size_t)i, one, len);
    }
    free(one);
    len *= (size_t)passes;
    printf("     %zu bytes through the worker, %zu direct\n", got_len, len);
    check(got_len == len && memcmp(got, want, len) == 0,
        "the passes join with no gap, no silence and no repeated or lost sample");
    free(want);
    check(audiopump_decode_stop(s), "stop is acknowledged");
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

// Loop a short stream many times, and make sure the worker never writes to the
// sink while the stream is parked: then the interpreter owns the pending PCM
// and is rewriting it.
static void case_race(void) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(16384, 2048, true, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    push(s, k, data, data_len);
    audiopump_decode_input_end(s);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    __atomic_store_n(&watched, s, __ATOMIC_RELEASE);
    int passes = 0;
    for (int i = 0; i < 20 && __atomic_load_n(&parked_writes, __ATOMIC_RELAXED) == 0; i++) {
        bool parked = false;
        for (int n = 0; n < 5000 && !parked; n++) {
            sink_drain(k);
            parked = audiopump_decode_rewind_pending(s);
            struct timespec t = { 0, 100000 };
            nanosleep(&t, NULL);
        }
        if (!parked) {
            break;
        }
        audiopump_decode_rewind(s);
        push(s, k, data, data_len);
        audiopump_decode_input_end(s);
        audiopump_decode_open(s, &rate, &ch);
        passes++;
    }
    __atomic_store_n(&watched, (audiopump_decode_stream_t *)NULL, __ATOMIC_RELEASE);
    check(passes == 20, "twenty passes through the loop");
    check(__atomic_load_n(&parked_writes, __ATOMIC_RELAXED) == 0, "the worker never writes while the stream is parked");
    audiopump_decode_stop(s);
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

// A stream stopped and started again has to wait for its own second
// acknowledgement, not return on the first one's. Six streams hold slots, and
// two more take turns at the other two: when a stop returns, its slot must be
// free for the next to start at once.
static void case_restart(void) {
    enum { FILL = AUDIOPUMP_DECODE_MAX_STREAMS - 2 };
    sink_t *ks[FILL + 2];
    audiopump_decode_stream_t *n[FILL + 2];
    uint32_t ch, rate;
    for (int i = 0; i < FILL + 2; i++) {
        n[i] = make(16384, 2048, false, &ks[i], 1024, 4096);
        push(n[i], NULL, data, data_len);
        audiopump_decode_input_end(n[i]);
        if (i < FILL) {
            check(start(n[i], ks[i], &ch, &rate) == 0, "a stream holds a slot");
        } else {
            check(audiopump_decode_open(n[i], &rate, &ch) == 0, "a turn-taker opens");
        }
    }
    int refused = 0;
    for (int round = 0; round < 20; round++) {
        for (int t = FILL; t < FILL + 2; t++) {
            audiopump_decode_sink_t sk = { ks[t], sink_space, sink_write, ks[t]->block };
            refused += audiopump_decode_start(n[t], &sk) != 0;
            audiopump_decode_stop(n[t]);
        }
    }
    printf("     %d of 40 starts refused for want of a slot\n", refused);
    check(refused == 0, "a slot is free the moment its stop returns");
    for (int i = 0; i < FILL + 2; i++) {
        audiopump_decode_stop(n[i]);
        audiopump_decode_free(n[i]);
    }
    audiopump_decode_shutdown();
}

// Built with a worker that never acknowledges a stop. A shutdown whose stop
// times out must still leave no slot behind: the next worker, after a soft
// reset, would find the stream's memory gone.
static void case_shutdown(void) {
    sink_t *k;
    audiopump_decode_stream_t *a = make(16384, 2048, false, &k, 1024, 4096);
    uint32_t ch, rate;
    push(a, NULL, data, data_len);
    audiopump_decode_input_end(a);
    check(start(a, k, &ch, &rate) == 0, "the decoder opens");
    audiopump_decode_shutdown();
    bool all = true;
    sink_t *ks[AUDIOPUMP_DECODE_MAX_STREAMS];
    for (int i = 0; i < AUDIOPUMP_DECODE_MAX_STREAMS; i++) {
        audiopump_decode_stream_t *n = make(16384, 2048, false, &ks[i], 1024, 4096);
        push(n, NULL, data, data_len);
        audiopump_decode_input_end(n);
        all = start(n, ks[i], &ch, &rate) == 0 && all;
    }
    check(all, "after it, all eight slots are free for a new worker");
    // The stream the shutdown could not stop is nobody's now: stopping it
    // answers at once, rather than waiting on a worker that never knew it, and
    // leaves the stream that took its slot alone.
    const uint64_t t0 = t_now_us();
    const bool stopped = audiopump_decode_stop(a);
    const uint64_t took = t_now_us() - t0;
    check(stopped && took < 100000, "and stopping the stranded stream answers at once");
}

// A stream that ran to the end of its input, was stopped and is started again
// must finish again, not sit in RUN with the last run's flush half done.
static void case_eofrestart(void) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(16384, 2048, false, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    got_len = 0;
    push(s, k, data, data_len);
    audiopump_decode_input_end(s);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "the stream runs to its end");
    audiopump_decode_stats_t st;
    audiopump_decode_stats(s, &st);
    const uint64_t counted = st.decoded_bytes;
    const size_t first = got_len;
    check(audiopump_decode_stop(s), "and is stopped");
    audiopump_decode_sink_t sk = { k, sink_space, sink_write, k->block };
    check(audiopump_decode_start(s, &sk) == 0, "and started again");
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "it reaches its end again, not spinning in RUN");
    audiopump_decode_stats(s, &st);
    printf("     decoded %" PRIu64 " bytes, then %" PRIu64 " after the restart\n",
        counted, st.decoded_bytes);
    check(st.decoded_bytes == counted, "a restart with no new PCM counts none");
    check(got_len == first && got_len % k->block == 0,
        "and the sink got no more, a whole number of blocks");
    check(audiopump_decode_stop(s), "and is stopped again");
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

// The whole file is committed, the worker drains it, and only then does the
// producer end the input. The worker waits at the end of the data, then
// finishes cleanly.
static void case_endlater(void) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(16384, 2048, false, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    got_len = 0;
    push(s, k, data, data_len);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    struct timespec t = { 0, 100000000 };
    nanosleep(&t, NULL);
    sink_drain(k);
    audiopump_decode_stats_t st;
    audiopump_decode_stats(s, &st);
    check(st.state == AUDIOPUMP_DECODE_RUN && st.error == 0, "the worker waits for the end of the input");
    audiopump_decode_input_end(s);
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "and finishes once it is ended");
    audiopump_decode_stats(s, &st);
    size_t len;
    uint32_t dch, drate;
    free(direct(1, &len, &dch, &drate));
    check(st.error == 0 && st.decoded_bytes == len, "with no error, and every byte decoded");
    check(audiopump_decode_stop(s), "and is stopped");
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

// Built with the read callback lingering where the producer's end of input can
// land: the whole file is committed and the worker has drained it, so its next
// read finds the ring empty. The end arrives while it lingers, and a worker
// that took the empty read for a truncated stream would report an error.
static void case_lateend(bool wait_for_input) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(16384, 1, false, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    got_len = 0;
    // All but the last few bytes: the worker drains them and its next read,
    // for the rest of the last page, finds the ring empty.
    const size_t cut = data_len - 64;
    push(s, NULL, data, cut);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    struct timespec t = { 0, 100000000 };
    nanosleep(&t, NULL);
    if (wait_for_input) {
        audiopump_decode_stats_t st;
        audiopump_decode_stats(s, &st);
        check(st.state == AUDIOPUMP_DECODE_RUN && st.input_starved == 1
            && st.input_level == 0 && st.error == 0,
            "a partial page stalls once with no error");
    }
    push(s, k, data + cut, data_len - cut);
    audiopump_decode_input_end(s);
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "the stream reaches its end");
    audiopump_decode_stats_t st;
    audiopump_decode_stats(s, &st);
    size_t len;
    uint32_t dch, drate;
    free(direct(1, &len, &dch, &drate));
    printf("     error %d, decoded %" PRIu64 " of %zu\n", st.error, st.decoded_bytes, len);
    check(st.error == 0 && st.decoded_bytes == len, "whole, and without an underflow error");
    check(audiopump_decode_stop(s), "and is stopped");
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

// Give the second link its own serial, recomputing each page's Ogg CRC.
static bool relabel_link(uint8_t *link, size_t len) {
    for (size_t at = 0; at < len;) {
        uint8_t *page = link + at;
        if (len - at < 27 || memcmp(page, "OggS", 4) != 0 || len - at - 27 < page[26]) {
            return false;
        }
        size_t size = 27 + page[26];
        for (size_t i = 27; i < 27u + page[26]; i++) {
            size += page[i];
        }
        if (size > len - at) {
            return false;
        }
        page[14] ^= 1;
        memset(page + 22, 0, 4);
        uint32_t crc = 0;
        for (size_t i = 0; i < size; i++) {
            crc ^= (uint32_t)page[i] << 24;
            for (int bit = 0; bit < 8; bit++) {
                crc = (crc << 1) ^ ((crc >> 31) ? 0x04c11db7u : 0u);
            }
        }
        for (int i = 0; i < 4; i++) {
            page[22 + i] = (uint8_t)(crc >> (i * 8));
        }
        at += size;
    }
    return true;
}

static void case_chaingap(void) {
    sink_t *k;
    // Let Tremor drain its cached pages even after the input ring is empty.
    // The worker must see the gap during a read of the second link's headers.
    audiopump_decode_stream_t *s = make(32768, 0, false, &k, 1024, 1 << 18);
    uint32_t ch, rate;
    uint8_t *next = malloc(data_len);
    memcpy(next, data, data_len);
    const size_t cut = 128;
    if (data_len <= cut || !relabel_link(next, data_len)) {
        check(false, "the chained fixture is valid Ogg");
        exit(1);
    }
    size_t len;
    uint8_t *want = direct(1, &len, &ch, &rate);
    got_len = 0;
    push(s, NULL, data, data_len);
    // Enough to start parsing the next link, short of its setup header.
    push(s, NULL, next, cut);
    check(start(s, k, &ch, &rate) == 0, "the chained decoder opens");
    audiopump_decode_stats_t st;
    // Drain the sink so backpressure cannot keep the decoder in the first link.
    for (int i = 0; i < 10000; i++) {
        sink_drain(k);
        audiopump_decode_stats(s, &st);
        if (st.input_starved != 0 || st.state != AUDIOPUMP_DECODE_RUN) {
            break;
        }
        struct timespec t = { 0, 200000 };
        nanosleep(&t, NULL);
    }
    printf("     at gap: %" PRIu64 " decoded, %u input bytes, %u stalls, error %d\n",
        st.decoded_bytes, st.input_level, st.input_starved, st.error);
    check(st.state == AUDIOPUMP_DECODE_RUN && st.input_starved > 0
        && st.input_level == 0 && st.decoded_bytes == len && st.error == 0,
        "the decoder waits inside the next link's headers");
    push(s, k, next + cut, data_len - cut);
    audiopump_decode_input_end(s);
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "both links play out");
    audiopump_decode_stats(s, &st);
    printf("     after refill: %" PRIu64 " decoded of %zu, error %d\n",
        st.decoded_bytes, 2 * len, st.error);
    check(st.error == 0 && st.decoded_bytes == 2 * len && got_len >= 2 * len
        && memcmp(got, want, len) == 0 && memcmp(got + len, want, len) == 0,
        "both links match the uninterrupted PCM");
    free(want);
    free(next);
    check(audiopump_decode_stop(s), "and is stopped");
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

// Stopped partway, on a sink that was full, and started again on the same
// sink: the count and the block position carry on, so the last block is padded
// to the right length.
static void case_midrestart(void) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(1 << 18, 2048, false, &k, 1024, 4096);
    uint32_t ch, rate;
    got_len = 0;
    push(s, NULL, data, data_len);
    audiopump_decode_input_end(s);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    struct timespec t = { 0, 30000000 };
    nanosleep(&t, NULL);
    audiopump_decode_stats_t st;
    audiopump_decode_stats(s, &st);
    check(st.state == AUDIOPUMP_DECODE_RUN, "it is partway, held up by a full sink");
    check(audiopump_decode_stop(s), "and is stopped");
    // Another sink of the same block is refused too: the block position is a
    // position in the first one.
    audiopump_decode_sink_t other;
    sink_t *k2 = sink_new(4096, k->block, &other);
    check(audiopump_decode_start(s, &other) == AUDIOPUMP_DECODE_ESINK,
        "a restart on another sink of the same block is refused");
    free(k2->buf);
    free(k2);
    audiopump_decode_sink_t sk = { k, sink_space, sink_write, k->block };
    check(audiopump_decode_start(s, &sk) == 0, "and started again on the same sink");
    check(wait_state(s, k, AUDIOPUMP_DECODE_DONE), "it runs to its end");
    audiopump_decode_stats(s, &st);
    size_t len;
    uint32_t dch, drate;
    free(direct(1, &len, &dch, &drate));
    printf("     decoded %" PRIu64 " bytes, the file is %zu\n", st.decoded_bytes, len);
    check(st.decoded_bytes == len, "the count is the file's PCM, once");
    check(got_len % k->block == 0, "the sink got a whole number of blocks");
    check(matches(1, k->block, "stopped and started"), "and the PCM is the file's, padded to a block");
    check(audiopump_decode_stop(s), "and is stopped again");
    // A sink with a smaller block than the position kept would wrap the pad.
    audiopump_decode_sink_t small = { k, sink_space, sink_write, k->block / 2 };
    const int err = audiopump_decode_start(s, &small);
    check(err == AUDIOPUMP_DECODE_ESINK, "a restart on a sink with another block is refused");
    if (err == 0) {
        audiopump_decode_stop(s);
    }
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

// Built with a worker that never acknowledges a stop. A stream whose stop
// failed is still the worker's: starting it again must be refused.
static void case_busy(void) {
    sink_t *k;
    audiopump_decode_stream_t *s = make(16384, 2048, false, &k, 1024, 4096);
    uint32_t ch, rate;
    push(s, NULL, data, data_len);
    audiopump_decode_input_end(s);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    check(!audiopump_decode_stop(s), "the worker never answers the stop");
    audiopump_decode_sink_t sk = { k, sink_space, sink_write, k->block };
    check(audiopump_decode_start(s, &sk) == AUDIOPUMP_DECODE_EBUSY,
        "a start is refused, not given a second slot");
    audiopump_decode_shutdown();
    check(audiopump_decode_stop(s), "after a shutdown the stream can be stopped");
    audiopump_decode_free(s);
}

// Stop a stream, free it at once, and give the worker time to touch it if it
// is going to. Meant for an AddressSanitizer build: a worker that writes its
// acknowledgement after the stop has returned is a write to freed memory.
static void case_stopfree(void) {
    for (int round = 0; round < 3; round++) {
        sink_t *k;
        audiopump_decode_stream_t *s = make(16384, 2048, false, &k, 1024, 4096);
        uint32_t ch, rate;
        push(s, NULL, data, data_len);
        audiopump_decode_input_end(s);
        check(start(s, k, &ch, &rate) == 0, "the decoder opens");
        struct timespec t0 = { 0, 5000000 };
        nanosleep(&t0, NULL);
        check(audiopump_decode_stop(s), "a stop is acknowledged");
        audiopump_decode_free(s);
        struct timespec t = { 0, 100000000 };
        nanosleep(&t, NULL);
    }
    audiopump_decode_shutdown();
}

static void case_slots(const char *fault) {
    sink_t *k[AUDIOPUMP_DECODE_MAX_STREAMS];
    audiopump_decode_stream_t *s[AUDIOPUMP_DECODE_MAX_STREAMS];
    uint32_t ch, rate;
    size_t want;
    uint32_t c2, r2;
    free(direct(1, &want, &c2, &r2));
    for (int i = 0; i < AUDIOPUMP_DECODE_MAX_STREAMS; i++) {
        s[i] = make(16384, 2048, false, &k[i], 1024, 1 << 18);
        push(s[i], NULL, data, data_len);
        audiopump_decode_input_end(s[i]);
        if (!(fault_is(fault, "skip") && i == 5)) {
            check(start(s[i], k[i], &ch, &rate) == 0, "a stream starts");
        }
    }
    sink_t *ninth;
    audiopump_decode_stream_t *n = make(16384, 2048, false, &ninth, 1024, 1 << 18);
    push(n, NULL, data, data_len);
    audiopump_decode_input_end(n);
    const int refused = start(n, ninth, &ch, &rate);
    check(refused == AUDIOPUMP_DECODE_ESLOTS, "a ninth is refused");
    if (refused == 0) {
        audiopump_decode_stop(n);
    }
    audiopump_decode_free(n);
    bool all = true;
    for (int i = 0; i < AUDIOPUMP_DECODE_MAX_STREAMS; i++) {
        got_len = 0;
        all = wait_state(s[i], k[i], AUDIOPUMP_DECODE_DONE) && all;
    }
    check(all, "eight streams share the worker and every one finishes");
    for (int i = 0; i < AUDIOPUMP_DECODE_MAX_STREAMS; i++) {
        audiopump_decode_stop(s[i]);
        audiopump_decode_free(s[i]);
    }
    audiopump_decode_shutdown();
}

static void case_stop(void) {
    // A sink nobody drains: the worker is left waiting on it, which is the
    // slowest place for a stop to find it.
    sink_t *k;
    audiopump_decode_stream_t *s = make(16384, 2048, false, &k, 1024, 4096);
    uint32_t ch, rate;
    push(s, NULL, data, data_len);
    audiopump_decode_input_end(s);
    check(start(s, k, &ch, &rate) == 0, "the decoder opens");
    struct timespec t = { 0, 50000000 };
    nanosleep(&t, NULL);
    audiopump_decode_stats_t st;
    audiopump_decode_stats(s, &st);
    check(st.pcm_full_waits >= 1, "a full sink is counted as a wait");
    const uint64_t t0 = t_now_us();
    bool acked = audiopump_decode_stop(s);
    const uint64_t took = t_now_us() - t0;
    printf("     stopped in %" PRIu64 " us\n", took);
    check(acked && took < 20000, "a stop is acknowledged inside one packet's time");
    audiopump_decode_free(s);
    audiopump_decode_shutdown();
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: decode_worker_test <case> <fixture.ogg> [--fault WHICH]\n");
        return 2;
    }
    const char *fault = argc > 4 && strcmp(argv[3], "--fault") == 0 ? argv[4] : NULL;
    FILE *f = fopen(argv[2], "rb");
    if (f == NULL) {
        perror(argv[2]);
        return 2;
    }
    data = malloc(1 << 24);
    data_len = fread(data, 1, 1 << 24, f);
    fclose(f);
    const char *c = argv[1];
    if (strcmp(c, "crc") == 0) {
        case_crc(1, fault, 16384, false);
    } else if (strcmp(c, "chain") == 0) {
        // A ring smaller than the file, so the producer wraps it and waits.
        case_crc(3, fault, 8192, false);
    } else if (strcmp(c, "loop") == 0) {
        case_loop(fault);
    } else if (strcmp(c, "race") == 0) {
        case_race();
    } else if (strcmp(c, "eofrestart") == 0) {
        case_eofrestart();
    } else if (strcmp(c, "midrestart") == 0) {
        case_midrestart();
    } else if (strcmp(c, "endlater") == 0) {
        case_endlater();
    } else if (strcmp(c, "lateend") == 0) {
        case_lateend(false);
    } else if (strcmp(c, "midpage") == 0) {
        case_lateend(true);
    } else if (strcmp(c, "chaingap") == 0) {
        case_chaingap();
    } else if (strcmp(c, "seekgap") == 0) {
        case_seekgap();
    } else if (strcmp(c, "busy") == 0) {
        case_busy();
    } else if (strcmp(c, "stopfree") == 0) {
        case_stopfree();
    } else if (strcmp(c, "shutdown") == 0) {
        case_shutdown();
    } else if (strcmp(c, "restart") == 0) {
        case_restart();
    } else if (strcmp(c, "starve") == 0) {
        case_starve(fault);
    } else if (strcmp(c, "slots") == 0) {
        case_slots(fault);
    } else if (strcmp(c, "stop") == 0) {
        case_stop();
    } else if (strcmp(c, "alloc") == 0) {
        case_crc(1, fault, 16384, true);
    } else {
        fprintf(stderr, "no case %s\n", c);
        return 2;
    }
    printf("%s\n", failures == 0 ? "PASS" : "FAILED");
    return failures == 0 ? 0 : 1;
}
