// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// Decode a compressed stream on a worker thread beside the pump.
//
// The interpreter pushes compressed bytes into a stream's input ring, which is
// all it does: a worker thread the driver supplies (shared/audiodsp_port.h,
// `worker_start`) reads them back out through the Vorbis decoder and writes
// the PCM into whatever sink the stream was given, normally an
// audiopump.Ring the pump then plays. No Python runs on the worker and it takes
// no lock. It allocates nothing of its own; the decoder's framing pool can
// refill, and a chained link builds its state, through the driver's memory
// hooks, which therefore have to be safe on the worker.
//
// Nothing in this header or in audiopump_decode.c touches an interpreter, so
// a host test builds them with a C compiler alone.
//
// Who owns what. The interpreter thread creates a stream, fills its input,
// opens the decoder and starts it; it is the input ring's only producer. The
// worker is the sink's only writer and the input ring's only consumer. A word
// either side writes, the other reads with an acquire load.
//
// The exception is a looping stream parked at its end. While `rewind` is set
// the stream belongs to the interpreter thread, which rewrites the pending
// PCM, its cursor and the counters with plain stores and hands the stream back
// with a release store clearing `rewind`. The worker therefore checks `rewind`
// (acquire) before it reads or writes any of those, flushing included.

#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// The most streams one worker serves.
#define AUDIOPUMP_DECODE_MAX_STREAMS (8)

// A stream's state word. The worker moves it RUN -> EOF -> DONE and is its only
// writer once the stream is started; the interpreter asks for a stop through a
// word of its own.
#define AUDIOPUMP_DECODE_IDLE (0)   // made, not started
#define AUDIOPUMP_DECODE_RUN  (1)   // decoding
#define AUDIOPUMP_DECODE_EOF  (2)   // the input has ended; the tail is flushing
#define AUDIOPUMP_DECODE_DONE (3)   // every PCM byte, and the padding, written

// Errors, negative.
#define AUDIOPUMP_DECODE_ENOMEM   (-1)
#define AUDIOPUMP_DECODE_ENOWORK  (-2)  // the port has no worker
#define AUDIOPUMP_DECODE_ESLOTS   (-3)  // MAX_STREAMS are running
#define AUDIOPUMP_DECODE_EOPEN    (-4)  // the decoder could not open the input
#define AUDIOPUMP_DECODE_ECHANNELS (-5) // more than two channels
#define AUDIOPUMP_DECODE_EBUSY    (-6)  // a stop of this stream failed: it is still the worker's
#define AUDIOPUMP_DECODE_ESINK    (-7)  // a restart on another sink or block

// Where a stream's PCM goes. Both calls run on the worker. `write` takes whole
// frames and as many as fit, never blocks, and returns the bytes it took;
// `space` is how many it would take now. An audiopump.Ring is the intended
// sink (audiopump_ring_sink_write, and capacity less readable for space).
typedef struct {
    void *ctx;
    uint32_t (*space)(void *ctx);
    uint32_t (*write)(void *ctx, const uint8_t *src, uint32_t len);
    // The sink hands out audio in blocks this big. The worker pads the last
    // partial block with silence, so the tail of the stream is played. The
    // worker writes only when `space` is at least one block, so the sink must
    // be able to hold at least two blocks. A stream is started again with the
    // same sink and block it was first started with: the block position
    // carries over, and it is a position in that sink.
    uint32_t block;
} audiopump_decode_sink_t;

typedef struct audiopump_decode_stream audiopump_decode_stream_t;

typedef struct {
    uint64_t decoded_bytes;     // PCM bytes written, padding not counted
    uint32_t max_decode_us;     // the slowest single packet, 0 with no clock
    uint32_t input_starved;     // times the input ran short of a packet
    uint32_t pcm_full_waits;    // times the sink had no room for a block
    uint32_t state;             // AUDIOPUMP_DECODE_*
    uint32_t input_level;       // compressed bytes queued
    int32_t error;              // 0, or the decoder's error that ended it
} audiopump_decode_stats_t;

// True when the bound driver has a worker.
bool audiopump_decode_available(void);

// --- interpreter thread ---------------------------------------------------

// Make a stream whose input ring holds `ahead` bytes, rounded up to a power of
// two and to at least 2 * `min_input`. The worker decodes a packet only once
// `min_input` bytes are queued (or the input has ended), so it never waits for
// bytes in the middle of one. Everything is allocated here, from the driver's
// memory when it has some. Returns NULL and sets *error on failure.
//
// With `loop`, the end of the input is not the end of the stream: the worker
// parks the stream when the decoder has played to the end, without padding the
// last block, and the interpreter starts it over (audiopump_decode_rewind).
audiopump_decode_stream_t *audiopump_decode_create(uint32_t ahead,
    uint32_t min_input, bool loop, int *error);

// The input ring's free room in one piece, and the producer's two ways to hand
// bytes over: write straight into the room, then commit how many.
uint8_t *audiopump_decode_input_room(audiopump_decode_stream_t *s, uint32_t *len);
void audiopump_decode_input_commit(audiopump_decode_stream_t *s, uint32_t len);
// Total free room, and the bytes queued.
uint32_t audiopump_decode_input_space(const audiopump_decode_stream_t *s);
uint32_t audiopump_decode_input_level(const audiopump_decode_stream_t *s);
// No more input will come.
void audiopump_decode_input_end(audiopump_decode_stream_t *s);

// Open the decoder on what is queued. The whole header has to be there, or the
// input ended. Gives the stream's rate and channel count. After a rewind it
// also lets the worker go on.
int audiopump_decode_open(audiopump_decode_stream_t *s, uint32_t *rate,
    uint32_t *channels);

// A looping stream has played to the end and the worker has parked it. Then
// audiopump_decode_rewind closes the finished decoder and empties the input ring;
// the caller refills it from the start of the file and calls
// audiopump_decode_open again, which hands the stream back. The decoder is
// built here, on the interpreter thread, because opening one allocates.
bool audiopump_decode_rewind_pending(const audiopump_decode_stream_t *s);
void audiopump_decode_rewind(audiopump_decode_stream_t *s);

// Hand the stream to the worker, starting the worker if it is not running.
// `sink` is copied. The decoder, rings and sink are the worker's from here
// until audiopump_decode_stop returns.
// A stream whose stop returned false is still the worker's and cannot be
// started again: this returns AUDIOPUMP_DECODE_EBUSY. A stream that stopped
// cleanly can be started again and carries on where it was, counting nothing
// twice. A restart whose sink (its `ctx`) or block differs from the first start's returns
// AUDIOPUMP_DECODE_ESINK.
int audiopump_decode_start(audiopump_decode_stream_t *s,
    const audiopump_decode_sink_t *sink);

// Take the stream back: the worker has acknowledged and will not touch it
// again. Waits, sleeping, for at most the worker's one packet and a margin.
// False when the worker did not answer; then nothing may be freed.
bool audiopump_decode_stop(audiopump_decode_stream_t *s);

// Free a stream that is stopped, or never started.
void audiopump_decode_free(audiopump_decode_stream_t *s);

void audiopump_decode_stats(const audiopump_decode_stream_t *s,
    audiopump_decode_stats_t *out);

// Just the state word, one acquire load. Safe to call from the pump on every
// pull: stats() waits for a consistent counter pair, which the pump must not.
uint32_t audiopump_decode_state(const audiopump_decode_stream_t *s);

// True from a stop request until the stream is started again. One acquire
// load, safe on the pump even while the worker acknowledges the stop.
bool audiopump_decode_stopping(const audiopump_decode_stream_t *s);

// Changes on shutdown even when there are no streams in worker slots.
uint32_t audiopump_decode_shutdown_generation(void);

// Stop every stream, then the worker, and release it: the soft-reset teardown.
// Streams stay allocated for their owners to free.
void audiopump_decode_shutdown(void);

#ifdef __cplusplus
}
#endif
