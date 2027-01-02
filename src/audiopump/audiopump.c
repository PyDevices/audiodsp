// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// audiopump - the spike's C pull loop, written against audiodsp's runtime
// neutral sample protocol.
//
// Three jobs, one loop:
//
//   1. `pull()` runs the loop on the calling thread and allocates NOTHING,
//      so `micropython.heap_lock()` around it turns "the audio pull does not
//      allocate" from a claim into a gate. `audiocore.get_buffer()` cannot
//      do this: it m_mallocs a copy of every block (audiocore/module.c), so
//      the harness fails the gate before any node gets a chance to.
//
//   2. `spawn()` runs the same loop off the interpreter thread -- a plain
//      pthread on unix, a FreeRTOS task pinned to the core the interpreter
//      is NOT on for esp32. Byte identity between the two is the whole
//      proof.
//
//   3. The loop's sink. On unix that is a file descriptor; on esp32 it is a
//      RAM ring the interpreter drains, an I2S TX channel, or both.
//
// The one thing the loop may not do is call into the MicroPython runtime.
// That rules out `audiosample_get_buffer()`, the funnel every node uses to
// pull the node behind it, because it calls `mp_proto_get_or_throw()` and
// `audiosample_check_for_deinit()` and both of those raise. So the protocol
// is resolved once, on the interpreter thread, into an
// `audiodsp_sample_source_t`, and the loop calls through that. Node-internal
// pulls still go through the funnel; see the spike notes for what that costs.

#include <stdint.h>
#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/obj.h"
#include "py/runtime.h"

#include "audiocore/__init__.h"
#include "shared/audiodsp_port.h"
#include "shared/audiodsp_pump_lock.h"
#include "shared/audiodsp_sample.h"

#include "audiopump/audiopump.h"
#include "audiopump/audiopump_events.h"
#include "audiopump/audiopump_ring.h"
#include "audiopump/audiopump_tap.h"
#include "audiopump/audiopump_drift.h"
#include "audiopump/pcm_c_sink.h"

// Decode is in the module's table only where the driver says it has a worker
// on a second core (it defines AUDIOPUMP_DECODE_WORKER; see pump-ports.md) and
// audiovorbis is built in, so hasattr(audiopump, "Decode") is the whole test.
#if defined(AUDIOPUMP_DECODE_WORKER) && !defined(AUDIODSP_WITHOUT_AUDIOVORBIS)
#define AUDIOPUMP_HAS_DECODE (1)
#include "audiopump/audiopump_decode.h"
extern const mp_obj_type_t audiopump_decode_type;
#endif
#include "cp_compat/audiodsp_build.h"

// The same acquire/release pair the push ring uses, and here for the same
// reason: `volatile` orders the compiler, not the machine, and a 64-bit store
// on RV32 or Xtensa is two 32-bit stores with a window between them.
#if defined(__GNUC__) || defined(__clang__)
#define AUDIOPUMP_LOAD_ACQ(p)     __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define AUDIOPUMP_STORE_REL(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)
#else
#define AUDIOPUMP_LOAD_ACQ(p)     (*(volatile uint32_t *)(p))
#define AUDIOPUMP_STORE_REL(p, v) (*(volatile uint32_t *)(p) = (v))
#endif

// Publish the mode and generation in one word so the pump acknowledges the
// same request it looked at. Zero means there is no active request.
enum {
    AUDIOPUMP_PARK_BOUNDARY = 1,
    AUDIOPUMP_PARK_IN_WRITE = 2,
    AUDIOPUMP_PARK_FADE = 3,
    AUDIOPUMP_PARK_MODE_MASK = 3,
    AUDIOPUMP_PARK_GENERATION_STEP = 4,
};

// There is no platform #if chain in this file, and there is not allowed to be
// one: this is the DSP repo, whose C builds as a MicroPython usermod, as a
// CPython extension and inside CircuitPython, and tools/check_portable.py
// fails the build if an ESP-IDF, FreeRTOS, pthread or Win32 header turns up
// anywhere in src/.
//
// The thread, the mutex, the clock, the pacing and the sink all arrive through
// shared/audiodsp_port.h. A driver binds itself by defining
// audiodsp_port_driver(); with none bound the table is all NULLs and this loop
// runs exactly as the WebAssembly port runs it today -- one thread, no
// hardware, driven a block at a time from audiopump.service().
//
// What used to be spelled AUDIOPUMP_ESP / _WIN / _WASM is now asked of the
// bound driver at run time, so the trap those macros existed for cannot come
// back: AUDIOPUMP_ESP32 had to be defined by micropython.cmake because the IDF
// does not hand ESP_PLATFORM to a user C module, and getting it wrong compiled
// and LINKED the POSIX branch on esp32 (newlib has pthread.h) for a silently
// unpinned pump with no sink. `audiopump.driver()` answers that question out
// loud instead.

// The pump's own clock. The driver's if it has one -- esp_timer on a board,
// QueryPerformanceCounter on Windows, CLOCK_MONOTONIC on unix -- and
// MicroPython's portable HAL otherwise, which is what WebAssembly gets. Never
// clock_gettime from this file: this file does not get to know what a clock is
// made of.
static inline uint64_t AUDIODSP_HOT audiopump_now_us(void) {
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->now_us != NULL) {
        return port->now_us();
    }
    // The HAL clock can wrap at 32 bits. Pacing compares it modulo 2^32.
    return (uint64_t)mp_hal_ticks_us();
}

// --- the runtime-neutral part ---------------------------------------------

// Layout of the caller's status bytearray: 32 x uint64_t, little endian,
// written by the loop and read by Python with struct.unpack_from. A
// bytearray rather than an array() so the width is not a typecode argument;
// MicroPython's GC blocks are 16-byte aligned, so the 64-bit stores are too.
// The width and the handful of words a C caller reads are in
// audiopump/audiopump.h; the rest are private to this file.
//
// --- 64 bits, read across threads: why that is allowed HERE ---------------
//
// audiodsp#111 asked whether the output ring's cross-thread positions are
// 64-bit, which on RV32 (the P4) and Xtensa LX7 (the S3) would be two stores
// with a window between them. They are not: `ring_w`, `ring_r`, `ring_wpos`
// and `ring_rpos` are uint32 with acquire/release, `ring_w_total` is the
// pump's alone and `ring_r_total`/`drain_digest` the interpreter's, and
// `now()` reads the 32-bit `frames` and not a status word. The ring's
// protocol has no 64-bit cross-thread word in it. The rework the issue
// remembered did land.
//
// This array is the one 64-bit surface that IS read across threads, and the
// loop writes it while the interpreter reads it -- deliberately, so a
// watching caller sees progress. A word can only show a torn value if its
// HIGH half ever changes, so the list splits in two and the split is the
// whole of the argument:
//
//   Cannot tear. The high half is always zero, so the two stores publish one
//   changing word. RUNNING, PARKED, ERROR, LAST_RESULT, TID, FAULT,
//   STACK_FREE, BLOCKS, RING_OVF, PARKS, SINK_TIMEOUTS, IN_TIMEOUTS,
//   RING_WAITS, EVENT_US_MAX, the five LOCK_* words, and FRAMES -- which is
//   widened from the uint32 `frames` and so is bounded by construction.
//   Every word a caller BRANCHES on at run time is in this half, and that is
//   not an accident: `now()` reads `frames`, and `running`/`parked`/`fault`
//   are 0, 1 or a small enum.
//
//   Can tear, and the tear is cosmetic. DIGEST and DRAIN_DIGEST are FNV-1a
//   64 and use the full range from the first block, so a concurrent read of
//   either is garbage -- but a running hash has no meaning mid-run, and the
//   probes that compare them do it after the pump has stopped. BYTES,
//   RING_W, RING_R, SINK_BYTES, DMA_BYTES and RX_BYTES cross 2^32 after
//   6.2 hours at 48 kHz stereo; PULL_US, SINK_US, WALL_US, PARK_US and
//   RING_WAIT_US after 71 minutes. All eleven are statistics, and a torn
//   read of a monotonic counter is one sample low by about 2^32 -- visible
//   in a number on a screen, not in a decision.
//
// So the 64-bit width stays, and what keeps it safe is the first list, not
// the store. If a word is ever added that a caller branches on AND whose
// high half moves, it needs a 32-bit protocol word of its own or a
// generation counter around the batch -- and not a wider store, because
// there is no wider store on these chips.
enum {
    STATUS_BLOCKS = 0,      // blocks pulled
    STATUS_BYTES = 1,       // bytes seen
    STATUS_DIGEST = 2,      // FNV-1a 64 over every byte, in order
    STATUS_LAST_RESULT = 3, // last audiodsp_buffer_result_t
    STATUS_RUNNING = 4,     // 1 while the pump thread is inside the loop
    STATUS_ERROR = 5,       // 0 none, 1 buffer error, 2 null buffer, 3 done,
                            // 4 memory re-used, 5 a node faulted, 6 the C
                            // sink closed
    STATUS_TID = 6,         // unix: pthread_self(); esp32: the pinned core
    STATUS_PARKED = 7,      // 1 while parked, including between sink writes
    STATUS_RING_W = 8,      // bytes ever written into the ring
    STATUS_RING_R = 9,      // bytes ever drained out of it
    STATUS_RING_OVF = 10,   // blocks the ring had no room for
    STATUS_DRAIN_DIGEST = 11, // FNV-1a 64 over every byte drained, in order
    STATUS_PULL_US = 12,    // time inside audiodsp_sample_get, microseconds
    STATUS_SINK_US = 13,    // time inside the sink write
    STATUS_SINK_TIMEOUTS = 14,
    STATUS_SINK_BYTES = 15,
    STATUS_WALL_US = 16,    // first block to last, microseconds
    STATUS_PARKS = 17,      // times the pump parked
    STATUS_PARK_US = 18,    // total time parked
    STATUS_STACK_FREE = 19, // uxTaskGetStackHighWaterMark at the end
    STATUS_MAX_PULL_US = 20, // worst single block
    STATUS_DMA_BYTES = 21,  // bytes the I2S TX DMA actually clocked out
    STATUS_RX_BYTES = 22,   // bytes the I2S RX DMA actually clocked in
    STATUS_IN_TIMEOUTS = 23, // Input blocks the RX channel could not fill
    // --- what audiodsp's pump lock says (shared/audiodsp_pump_lock.h) ---
    STATUS_FAULT = 24,          // audiodsp_pump_fault_get(): why a pull gave up
    STATUS_LOCK_PUMP_WAIT = 25, // worst us the PUMP waited for a control swap
    STATUS_LOCK_CTRL_WAIT = 26, // worst us a CONTROL call waited for a pull
    STATUS_LOCK_CTRL_HELD = 27, // worst us the audio stood still inside a swap
    STATUS_LOCK_PUMP_TAKES = 28,
    STATUS_LOCK_CTRL_TAKES = 29,
    STATUS_FRAMES = 30,         // frames pulled since spawn(), what now() reads
    STATUS_EVENT_US_MAX = 31,   // worst single apply pass at a block boundary
    // --- what the output ring's back-pressure cost --------------------------
    STATUS_RING_WAITS = 32,     // times the pump waited for the drain
    STATUS_RING_WAIT_US = 33,   // total time it spent waiting
    // --- a pump that can't keep up -------------------------------------------
    STATUS_CEDES = 34,          // times it gave its core away (port->cede)
};

// How long the pump may render without once waiting on its sink, the ring or
// a park before it cedes its core, and how long a write must take to count as
// a wait. A pump that keeps up waits on the sink every block, for most of a
// block, and never gets near the limit; catching up a drained DMA queue is a
// few blocks without a wait, well under it. Past the limit it is behind and
// stays behind, its audio is already breaking up, and on an ESP32 it has held
// the Bluetooth host and the IPC task off its core the whole time: one tick
// for them costs the audio little that isn't lost already.
#define AUDIOPUMP_BUSY_US (25000u)
#define AUDIOPUMP_WAITED_US (100u)

// How long the pump sleeps in one go while it waits for the ring's consumer.
// This is a CEILING and not a period: the drain wakes it (audiopump_drain
// below calls thread_wake), so in the ordinary case the sleep ends in a
// context switch and this number is never reached. It exists so that a driver
// whose wake is lost -- or one whose park_spin is still the old yield -- costs
// a bounded stall rather than a hung pump.
#define AUDIOPUMP_RING_WAIT_US (20000)
// Bound the time stop() waits for the pump to leave a precision sleep.
#define AUDIOPUMP_PACE_SLICE_US (20000)
// One wait for a starved ring in front of a sink with a lead: short, so the
// first block after the ring refills goes out soon after.
#define AUDIOPUMP_LEAD_WAIT_US (5000)

#define FNV_OFFSET (0xcbf29ce484222325ULL)
#define FNV_PRIME  (0x100000001b3ULL)

typedef struct {
    audiodsp_sample_source_t source;
    // The adapter the source's context points at. Lives here, not on a
    // stack, because the pump thread outlives the call that built it.
    const audiosample_p_t *protocol;
    mp_obj_t sample;
    // What the tail looked like when it was adopted. Checked at every block
    // boundary: if the type word behind `sample` is no longer this, the heap
    // that owned the graph has been reused under us and the only safe thing
    // left is to stop. See "teardown on soft reset" in the spike notes --
    // the finaliser below is the mechanism, this is the net under it.
    const void *sample_type;
    uint64_t *status;
    uint64_t blocks;
    // The RAM ring the interpreter drains. NULL when nobody asked for one.
    //
    // 32-BIT COUNTERS, as the push ring's are and for the reason it found:
    // these two words are the protocol between the pump thread and the
    // interpreter, and a 64-bit store is two stores on every 32-bit target we
    // ship. `ring_w - ring_r` in unsigned 32-bit arithmetic is the level even
    // across the wrap. The POSITIONS are tracked separately rather than as
    // `w % ring_len`, because a ring whose length does not divide 2^32 jumps
    // its position when the counter wraps -- at 48 kHz stereo that is once
    // every 6.2 hours, which is the kind of bug a customer finds.
    uint8_t *ring;
    uint32_t ring_len;
    uint32_t ring_w;            // pump stores, interpreter loads
    uint32_t ring_r;            // interpreter stores, pump loads
    uint32_t ring_wpos;         // pump only
    uint32_t ring_rpos;         // interpreter only
    uint64_t ring_w_total;      // pump only: the status word
    uint64_t ring_r_total;      // interpreter only
    uint64_t drain_digest;      // interpreter only
    // The clock, and what rides on it. `frames` is published with a release
    // store and read by audiopump.now(); see audiopump_events.c for why it is
    // 32 bits and what that costs.
    uint32_t frames;
    uint32_t frame_bytes;
    uint32_t block_frames;
    mp_obj_t events;            // an Events queue, or MP_OBJ_NULL
    mp_obj_t tap;               // a Tap, or MP_OBJ_NULL
    // The format conversion, when the source is not already signed 16-bit
    // stereo. NULL when it is, which is every graph audiodsp builds -- this
    // costs nothing to carry and one branch a block to skip.
    uint8_t *conv;
    uint32_t conv_len;
    uint8_t conv_bits;
    uint8_t conv_channels;
    bool conv_signed;
    volatile bool stop;
    volatile uint32_t park_req;  // mode and generation from the control thread
    uint32_t park_ack;           // request acknowledged by the pump
    uint32_t park_generation;    // control thread only, even after a timeout
    volatile bool parked;       // at a block boundary
    mp_obj_t drop_sample;       // deinit asked to drop this sample's held block
    volatile bool finished;
    // The loop decided, under the pump lock, that there will be no more pulls.
    // A retarget that takes the lock after this raises rather than return as
    // though the new tail will play.
    uint32_t ended;
    uint32_t pulls_exhausted;     // the final pull has the last slot
    // The pump is asleep waiting for room in the output ring. The DRAIN reads
    // this, on the interpreter thread, and wakes the pump when it has given
    // space back. A stale read either way costs nothing: a stale true is one
    // wake nobody needed, and a stale false is bounded by
    // AUDIOPUMP_RING_WAIT_US.
    volatile bool ring_wait;
    bool to_sink;               // write every block to the driver's sink
    uint32_t sink_timeout_ms;
    // A sink another native module published (audiopump/pcm_c_sink.h), copied
    // here by value: a USB speaker's stream, say. When `csink_on` the blocks
    // go to it and not to the driver's sink. `csink_gone` is the pump's alone:
    // the sink said it has closed, and the loop ends on it. `csink_full_us` is
    // when a service-mode write first found it full, 0 while it has room.
    pcm_c_sink_t csink;
    // The room the sink must report before a block is started on it, so the
    // pump keeps (the sink's capacity - csink_room) queued and no more,
    // however large the sink's ring is. 0: write whenever anything fits.
    uint32_t csink_room;
    // A sink that plays from a buffer of its own (a Bluetooth source) says
    // how big it is, in bytes, and how much of it it wants kept. While it
    // holds more than `csink_lead` and the tail is a ring with less than a
    // block in it, the pump waits for the ring instead of writing a block of
    // silence: the sink's lead carries the sound across the wait. 0 for
    // every other sink, which keeps the silent block.
    uint32_t csink_cap;
    uint32_t csink_lead;
    // The level the blocks go to the sink at, 32768 for as they are. The
    // interpreter stores it (sink_gain()), the pump loads it: one word.
    uint32_t csink_gain;
    bool csink_on;
    bool csink_gone;
    uint64_t csink_full_us;
    // Hold each block until its wall-clock moment, so the desktop
    // pump runs at the rate a DMA sink would run it at. Nothing on the
    // desktop paces the pump otherwise, and without a pace ANY statement
    // about a Python-timed note being late is a statement about how fast this
    // machine spins. Off by default, and never compiled on esp32, where the
    // sink is the pace.
    bool paced;
    uint32_t stream_rate;
    // Rewind the tail instead of ending when it says DONE. This is where
    // CircuitPython puts it too: `I2SOut.play(sample, loop=True)` loops in the
    // OUTPUT -- `audiosample_reset_buffer` from inside the DMA fill -- because
    // a RawSample has no idea it is being looped. Here the pump IS the output,
    // so the flag is the pump's. It is a plain bool and only the loop reads
    // it; a caller who wants to stop a loop calls stop().
    bool loop;
    uint32_t retarget_req; // re-read `sample` at the next block boundary
    // What `loop` becomes WITH that swap: -1 leave it, 0 off, 1 on. It has to
    // travel with the retarget rather than be stored straight into `loop`,
    // because the swap only happens at the next block boundary and the OLD
    // tail is pulled until then. A single-buffer RawSample says DONE on EVERY
    // pull, so lowering the flag early ends the loop on the old tail -- the
    // pump stops with "the source ran out" one block before the graph it was
    // being pointed at ever ran.
    volatile int retarget_loop;
    // --- the fade ------------------------------------------------------
    //
    // A swap that outlasts the ring fades out and back in instead of cutting
    // the speaker off mid-waveform. Two requests ask for it: park(fade=True),
    // a park with a deadline, and retarget(fade=True), which fades the old
    // tail's last block out and the new tail's first block in. `fade` is
    // the one scratch both use -- a held block, a ramp, a block of silence --
    // allocated on the interpreter thread the first time a fade is asked for
    // and never resized, so the pump never sees it move.
    uint8_t *fade;
    uint32_t fade_len;
    bool holding;               // pump only: a block is held in `fade`
    bool held_faded;            // pump only: and it has already gone out faded
    uint32_t held_len;
    bool fade_in;               // pump only: the next block out fades in
    // retarget(fade=True): the tail to swap to once the current one's last
    // block has gone out faded. Written under the lock by the interpreter,
    // adopted under the lock by the pump.
    volatile bool swap_req;
    volatile bool swap_done;
    mp_obj_t swap_sample;
    const audiosample_p_t *swap_protocol;
    int swap_loop;
    // Where the speaker is, for the deadline: bytes the sink had clocked
    // before this pump's first write, and the most it has clocked beyond what
    // we wrote -- the silence it made up while starved, which is not ours.
    uint64_t dma_start;
    uint64_t dma_lag_max;
    // What the fade did, for audiopump.fades().
    uint32_t fades;
    uint32_t clean_holds;
    uint64_t silence_bytes;
    // --- what the loop accumulates -------------------------------------
    //
    // These were locals in audiopump_run(). They live here so the SAME loop
    // can be entered a block at a time from audiopump.service() on a port with
    // no thread, and pick up exactly where it left off -- one digest, one
    // block count, one wall clock across every call. The threaded ports still
    // run the loop once, to completion, and never look at `service_mode`.
    uint64_t acc_digest;
    uint64_t acc_blocks;
    uint64_t acc_bytes;
    uint64_t acc_error;
    uint64_t acc_pull_us;
    uint64_t acc_sink_us;
    uint64_t acc_park_us;
    uint64_t acc_max_pull_us;
    uint64_t acc_sink_bytes;
    uint64_t acc_sink_timeouts;
    uint64_t acc_parks;
    uint64_t acc_ring_ovf;
    uint64_t acc_ring_waits;
    uint64_t acc_ring_wait_us;
    uint64_t acc_event_us_max;
    // When the pump last waited (0: not yet), and how often it has ceded.
    uint64_t busy_since;
    uint64_t cedes;
    uint64_t wall_start;
    audiodsp_buffer_result_t acc_result;
    bool begun;                 // run_begin() has published the first words
    // wasm: the loop is entered from Python and must never block. It stops
    // when the output ring has no room for another block instead of dropping
    // one -- which is the "make the ring block the pump" fix the desktop
    // driver asks for, in the form a single-threaded port can have it.
    bool service_mode;
    uint32_t max_block_bytes;   // what the tail said it can hand back
    uint64_t park_enter_us;     // wasm: when the park the loop returned on began
    // Service mode: the part of the last block the sink hasn't taken yet.
    // A driver with no thread can't wait for its speaker, so its write takes
    // what fits and returns; the rest goes first on the next service() call,
    // and nothing is pulled until it has. The block stays valid until the
    // next pull, and what was to happen after it (the end of a one-shot,
    // a loop's reset, a fading swap) waits for it too.
    struct {
        bool pending;
        const uint8_t *buffer;  // the block, as pulled (or converted)
        uint32_t length;
        uint32_t done;          // bytes of it behind the piece in progress
        uint32_t sunk;          // bytes of the piece in progress written
        bool up;                // the fade the block was going out with
        bool down;
        bool end;               // then: the one-shot ends
        bool reset;             // then: the loop rewinds
        bool swap;              // then: the fading swap
    } tail;
} audiopump_ctx_t;

// Why a service() call gave the thread back. Two bits, so the answer and the
// block count fit in one small int and service() need not allocate.
#define AUDIOPUMP_SERVICE_SHIFT (2)
#define AUDIOPUMP_SERVICE_MASK (3)
enum {
    AUDIOPUMP_SERVICE_MORE = 0,   // budget spent; there is more to pull
    AUDIOPUMP_SERVICE_FULL = 1,   // the ring has no room for another block
    AUDIOPUMP_SERVICE_PARKED = 2, // a park was asked for
    AUDIOPUMP_SERVICE_DONE = 3,   // the loop left; status says why
};

static audiopump_ctx_t audiopump_ctx;

// A thread (or a service loop) has adopted a tail and nothing has torn it
// down yet. One flag for every port: which of the two it is comes from
// ctx.service_mode, and that comes from whether a driver supplied a thread.
static bool audiopump_live;

// The driver's wait keeps pending Python work out of teardown and the wait
// for a held block. mp_hal_delay_ms can raise through mp_handle_pending.
// mp_hal_delay_us is safe on ports without a driver's wait.
static void audiopump_wait_us(uint64_t us) {
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->sleep_us != NULL) {
        port->sleep_us(us);
    } else {
        mp_hal_delay_us((mp_uint_t)us);
    }
}

// The protocol adapter, as a pair of functions with no MicroPython in them
// beyond the already-resolved function pointers.
static audiodsp_status_t audiopump_reset(void *context,
    bool single_channel_output, uint8_t audio_channel) {
    audiopump_ctx_t *ctx = context;
    ctx->protocol->reset_buffer(ctx->sample, single_channel_output,
        audio_channel);
    return AUDIODSP_STATUS_OK;
}

static audiodsp_status_t audiopump_get(void *context,
    bool single_channel_output, uint8_t audio_channel,
    const uint8_t **buffer, uint32_t *buffer_length,
    audiodsp_buffer_result_t *result) {
    audiopump_ctx_t *ctx = context;
    // The tail's deinit check, which nothing else does. This adapter calls
    // the protocol DIRECTLY -- that is the whole point of resolving it once
    // on the interpreter thread -- so it bypasses audiosample_get_buffer and
    // the guard that lives there. The guard covers every node INSIDE the
    // graph and not the one the pump is holding.
    //
    // Found by the storm: a class deinit()ing its own Mixer while the pump
    // held it, and mix_down_one_voice writing into word_buffer=0x0. Under
    // the lock now, deinit cannot land mid-pull; this catches the case where
    // it landed between two pulls, which is legitimate and must be silence
    // with a reason rather than a write through NULL.
    if (audiosample_deinited((audiosample_base_t *)MP_OBJ_TO_PTR(ctx->sample))) {
        audiodsp_pump_fault_set(AUDIODSP_PUMP_FAULT_DEINITED);
        *buffer = NULL;
        *buffer_length = 0;
        *result = AUDIODSP_BUFFER_ERROR;
        return AUDIODSP_STATUS_DEINITIALIZED;
    }
    uint8_t *raw = NULL;
    audioio_get_buffer_result_t got = ctx->protocol->get_buffer(ctx->sample,
        single_channel_output, audio_channel, &raw, buffer_length);
    *buffer = raw;
    *result = (audiodsp_buffer_result_t)got;
    return AUDIODSP_STATUS_OK;
}

static const audiodsp_sample_ops_t audiopump_ops = {
    .reset_buffer = audiopump_reset,
    .get_buffer = audiopump_get,
};

// One pulled block, converted into the scratch: signed 16-bit stereo,
// always, which is what CircuitPython's own output produces ("Mono samples
// will be converted to stereo by copying value to both the left channel and
// the right channel"). Returns the converted length in bytes.
//
// It is here rather than in the interpreter for the reason the header gives,
// and it obeys the middle loop's rule exactly: no mp_* call, no allocation,
// nothing that takes a lock. `audiosample_convert_*` are audiocore's own,
// the same functions CircuitPython's outputs call.
static uint32_t AUDIODSP_HOT audiopump_convert_block(audiopump_ctx_t *ctx,
    const uint8_t *in, uint32_t length) {
    const uint32_t in_frame = (uint32_t)ctx->conv_channels
        * (uint32_t)(ctx->conv_bits / 8);
    uint32_t frames = in_frame ? length / in_frame : 0;
    // Never past the end of the scratch, whatever a node claimed its block
    // size was: a short write is audible, a long one is somebody else's heap.
    if (frames > ctx->conv_len / 4) {
        frames = ctx->conv_len / 4;
    }
    int16_t *out = (int16_t *)(void *)ctx->conv;
    if (ctx->conv_bits == 16 && ctx->conv_signed) {
        // Signed 16-bit reaches here only as MONO: a stereo one needs no
        // conversion at all and a mono one on a stereo channel does.
        audiosample_convert_s16m_s16s(out,
            (const int16_t *)(const void *)in, frames);
    } else if (ctx->conv_bits == 16 && ctx->conv_channels == 2) {
        audiosample_convert_u16s_s16s(out,
            (const uint16_t *)(const void *)in, frames);
    } else if (ctx->conv_bits == 16) {
        audiosample_convert_u16m_s16s(out,
            (const uint16_t *)(const void *)in, frames);
    } else if (ctx->conv_signed && ctx->conv_channels == 2) {
        audiosample_convert_s8s_s16s(out, (const int8_t *)in, frames);
    } else if (ctx->conv_signed) {
        audiosample_convert_s8m_s16s(out, (const int8_t *)in, frames);
    } else if (ctx->conv_channels == 2) {
        audiosample_convert_u8s_s16s(out, in, frames);
    } else {
        audiosample_convert_u8m_s16s(out, in, frames);
    }
    return frames * 4;
}

// The loop, in three pieces: what it publishes before the first block, the
// blocks themselves, and what it publishes after the last one. A threaded port
// calls all three back to back (audiopump_run below) and never notices the
// seam; wasm calls the middle one once per timer tick.
//
// No mp_* call, no allocation, no libc that could take a lock the interpreter
// also takes -- in the middle piece. That rule is what makes heap_lock() a
// gate, and splitting the function does not relax it.
static void audiopump_run_begin(audiopump_ctx_t *ctx) {
    ctx->acc_digest = FNV_OFFSET;
    ctx->acc_result = AUDIODSP_BUFFER_MORE_DATA;
    ctx->status[STATUS_RUNNING] = 1;
    // The core on a board, the thread id on a desktop -- and 0 where there is
    // one thread and it is the interpreter's, which is the honest answer and
    // what the byte-identity probe asserts against on WebAssembly.
    const audiodsp_port_ops_t *port = audiodsp_port();
    ctx->status[STATUS_TID] = port->status_tid != NULL ? port->status_tid() : 0;
    ctx->wall_start = audiopump_now_us();
    ctx->dma_start = port->sink_dma_bytes != NULL ? port->sink_dma_bytes() : 0;
    ctx->begun = true;
}

static void audiopump_run_end(audiopump_ctx_t *ctx) {
    ctx->status[STATUS_WALL_US] = audiopump_now_us() - ctx->wall_start;
    ctx->status[STATUS_DIGEST] = ctx->acc_digest;
    ctx->status[STATUS_LAST_RESULT] = (uint64_t)ctx->acc_result;
    ctx->status[STATUS_ERROR] = ctx->acc_error;
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->stack_free != NULL) {
        ctx->status[STATUS_STACK_FREE] = (uint64_t)port->stack_free();
    }
    if (port->sink_dma_bytes != NULL) {
        ctx->status[STATUS_DMA_BYTES] = port->sink_dma_bytes();
    }
    ctx->status[STATUS_RUNNING] = 0;
    ctx->finished = true;
}

// Pull at most `budget` blocks. Returns one of AUDIOPUMP_SERVICE_*; a threaded
// caller passes UINT64_MAX and only ever gets DONE.
// The pump's pointers are invisible to the collector, so everything it
// touches is rooted here: the graph tail, the status bytearray, the ring and
// the guard object whose finaliser is the soft-reset teardown.
// See the spike notes, "what the pump holds".
// 4 is the event queue and 5 the tap: the pump holds a raw pointer to each,
// and a queue holding a Note nobody else references any more is exactly the
// case the collector would otherwise be right about.
// 6 is the conversion scratch: the loop holds a raw pointer into it and the
// only other reference is a field of a C object, so it is rooted here beside
// the ring for the same reason the ring is.
// 7 is the tail a fading retarget will swap to, held until the pump has
// swapped and the interpreter has moved it into 0; 8 is the fade scratch.
// 9 is the tail whose block the threaded writer is still using. A live
// retarget can replace 0 while that write is in progress or paused.
MP_REGISTER_ROOT_POINTER(mp_obj_t audiopump_held[10]);
#define AUDIOPUMP_HELD_CONVERT (6)
#define AUDIOPUMP_HELD_NEXT (7)
#define AUDIOPUMP_HELD_FADE (8)
#define AUDIOPUMP_HELD_BLOCK (9)
#define AUDIOPUMP_HELD_EVENTS (4)
#define AUDIOPUMP_HELD_TAP (5)

static inline bool audiopump_drop_requested(const audiopump_ctx_t *ctx) {
    const mp_obj_t sample = AUDIOPUMP_LOAD_ACQ(&ctx->drop_sample);
    return sample != MP_OBJ_NULL && sample == AUDIOPUMP_LOAD_ACQ(
        &MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK]);
}

// Counters shared by output, fade and park.
typedef struct {
    uint64_t ring_ovf;
    uint64_t sink_us;
    uint64_t sink_bytes;
    uint64_t sink_timeouts;
    uint64_t parks;
    uint64_t park_us;
} audiopump_out_t;

// A linear gain ramp over `frames` frames of signed 16-bit audio, in place:
// frame k of a ramp `total` frames long, starting at `first`. Up runs from
// 1/total to 1, down from (total-1)/total to 0, so a block faded out ends on
// silence and a block faded in starts just above it.
static void AUDIODSP_HOT audiopump_ramp(int16_t *samples, uint32_t frames,
    uint32_t channels, uint32_t first, uint32_t total, bool up, bool down) {
    for (uint32_t f = 0; f < frames; f++) {
        const uint64_t k = (uint64_t)first + f;
        uint32_t gain = 32768u;
        if (up) {
            gain = (uint32_t)(((k + 1u) << 15) / total);
        }
        if (down) {
            gain = (uint32_t)(((uint64_t)gain * (total - 1u - k)) / total);
        }
        int16_t *frame = samples + (size_t)f * channels;
        for (uint32_t c = 0; c < channels; c++) {
            frame[c] = (int16_t)(((int32_t)frame[c] * (int32_t)gain) >> 15);
        }
    }
}

// Is there room in the ring for `length` more bytes?
static inline bool audiopump_ring_room(audiopump_ctx_t *ctx, uint32_t length) {
    return ctx->ring_w - AUDIOPUMP_LOAD_ACQ(&ctx->ring_r) + length
           <= ctx->ring_len;
}

// Service mode: is there room in the ring for a whole block of the current
// tail?
static inline bool audiopump_service_room(const audiopump_ctx_t *ctx) {
    const uint32_t need = ctx->max_block_bytes ? ctx->max_block_bytes : 1;
    return ctx->ring_len - (ctx->ring_w - ctx->ring_r) >= need;
}

// One stretch of output: the ring, the tap, the clock and the sink, in that
// order -- the order the loop has always used, so now() is published after
// the ring and the tap and before the sink write. `clock_bytes` is how much
// graph audio this completes (0 for silence the pump made up, which is not a
// frame of the graph).
static void AUDIODSP_HOT audiopump_emit_front(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    audiopump_out_t *out, uint32_t clock_bytes);
static uint32_t AUDIODSP_HOT audiopump_emit_sink(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    audiopump_out_t *out);

static void AUDIODSP_HOT audiopump_emit(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    audiopump_out_t *out, uint32_t clock_bytes) {
    audiopump_emit_front(ctx, port, buffer, length, out, clock_bytes);
    (void)audiopump_emit_sink(ctx, port, buffer, length, out);
}

// The ring, the tap and the clock: everything but the sink.
static void AUDIODSP_HOT audiopump_emit_front(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    audiopump_out_t *out, uint32_t clock_bytes) {
    // The ring, if there is one. Single producer (here), single consumer
    // (audiopump.drain on the interpreter thread).
    //
    // The room was reserved before the pull and the pump waited for it, so on
    // a threaded port with a driver that can sleep this cannot overflow on the
    // ordinary path. A held block going out at an unpark was not reserved for,
    // so where the pump can sleep it waits here for the drain instead of
    // dropping it. Overrun otherwise drops the block rather than overwriting
    // what the consumer has not taken, so it is a counter, not a corruption.
    if (ctx->ring != NULL && length) {
        if (!ctx->service_mode && port->park_spin != NULL
            && length <= ctx->ring_len) {
            while (!ctx->stop && !audiopump_ring_room(ctx, length)
                   && !audiopump_drop_requested(ctx)) {
                ctx->ring_wait = true;
                port->park_spin(AUDIOPUMP_RING_WAIT_US);
            }
            ctx->ring_wait = false;
        }
        const uint32_t r = AUDIOPUMP_LOAD_ACQ(&ctx->ring_r);
        if (ctx->ring_w - r + length > ctx->ring_len) {
            out->ring_ovf++;
            ctx->status[STATUS_RING_OVF] = out->ring_ovf;
        } else {
            uint32_t at = ctx->ring_wpos;
            uint32_t first = ctx->ring_len - at;
            if (first > length) {
                first = length;
            }
            memcpy(ctx->ring + at, buffer, first);
            if (length > first) {
                memcpy(ctx->ring, buffer + first, length - first);
            }
            ctx->ring_wpos = (at + length) % ctx->ring_len;
            ctx->ring_w_total += length;
            // Release, and last: the bytes are in place before the
            // interpreter is told they are there.
            AUDIOPUMP_STORE_REL(&ctx->ring_w, ctx->ring_w + length);
            ctx->status[STATUS_RING_W] = ctx->ring_w_total;
        }
    }

    // The tap. One memcpy after the tail, out of the path: nothing the
    // reader does can stall the audio, and a reader that falls behind
    // loses old audio rather than new.
    if (ctx->tap != MP_OBJ_NULL && length) {
        audiopump_tap_write(ctx->tap, buffer, length);
    }

    // The clock. Published AFTER the block is in the ring and in the tap,
    // so now() never names a frame the pump has not finished producing.
    if (clock_bytes && ctx->frame_bytes) {
        const uint32_t nframes = clock_bytes / ctx->frame_bytes;
        if (nframes) {
            ctx->block_frames = nframes;
        }
        AUDIOPUMP_STORE_REL(&ctx->frames, ctx->frames + nframes);
        ctx->status[STATUS_FRAMES] = ctx->frames;
    }
}

// Up to `length` bytes to the C sink at its level, in whole frames: what the
// sink's own write returns. Below full level the samples are scaled into a
// small scratch on the pump's stack a piece at a time, so a call may take
// less than it was offered with room still left; the caller comes back.
static int AUDIODSP_HOT audiopump_csink_put(audiopump_ctx_t *ctx,
    const uint8_t *data, uint32_t length) {
    const uint32_t gain = AUDIOPUMP_LOAD_ACQ(&ctx->csink_gain);
    int16_t scaled[128];
    const uint32_t frame = ctx->csink.frame_bytes;
    if (gain >= 32768u || frame > sizeof(scaled)) {
        return ctx->csink.write(ctx->csink.ctx, data, length);
    }
    uint32_t piece = length < sizeof(scaled) ? length : sizeof(scaled);
    piece -= piece % frame;
    const int16_t *in = (const int16_t *)(const void *)data;
    for (uint32_t i = 0; i < piece / 2u; i++) {
        scaled[i] = (int16_t)(((int32_t)in[i] * (int32_t)gain) >> 15);
    }
    return ctx->csink.write(ctx->csink.ctx, (const uint8_t *)scaled, piece);
}

// A write to a published C sink. Its write never waits, so the waiting is
// here: a pump with a thread sleeps a millisecond at a time while the sink is
// full, which makes the sink the pace as a DMA write is, and gives up on the
// rest of the block once it has taken nothing for sink_timeout_ms. A pump
// with no thread takes what fits and returns, and the tail logic comes back
// with the rest; a sink that stays full that long is counted there too. A
// sink that has closed is owed nothing: the loop ends on `csink_gone`.
static uint32_t AUDIODSP_HOT audiopump_csink_write(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    audiopump_out_t *out) {
    const bool wait = !ctx->service_mode && port->sleep_us != NULL;
    const uint64_t limit_us = (uint64_t)ctx->sink_timeout_ms * 1000ULL;
    uint32_t written = 0;
    uint64_t full_since = 0;
    while (written < length && !audiopump_drop_requested(ctx)) {
        if (ctx->csink_gone) {
            return length;
        }
        int n = 0;
        bool go = true;
        if (written == 0 && ctx->csink_room) {
            // Not before the sink has drained to the level asked for. A
            // block already started goes on regardless.
            const int room = ctx->csink.space(ctx->csink.ctx);
            n = room < 0 ? -1 : 0;
            go = room >= 0 && (uint32_t)room >= ctx->csink_room;
        }
        if (go) {
            n = audiopump_csink_put(ctx, buffer + written, length - written);
        }
        if (n < 0) {
            ctx->csink_gone = true;
            return length;
        }
        if (n > 0) {
            written += (uint32_t)n < length - written
                ? (uint32_t)n : length - written;
            full_since = 0;
            ctx->csink_full_us = 0;
            continue;
        }
        const uint64_t now = audiopump_now_us();
        if (!wait) {
            if (ctx->csink_full_us == 0) {
                ctx->csink_full_us = now | 1u;
            } else if (now - ctx->csink_full_us >= limit_us) {
                out->sink_timeouts++;
                ctx->csink_full_us = now | 1u;
            }
            break;
        }
        if (ctx->stop) {
            break;
        }
        if (full_since == 0) {
            full_since = now | 1u;
        } else if (now - full_since >= limit_us) {
            out->sink_timeouts++;
            break;
        }
        port->sleep_us(1000);
    }
    return written;
}

// A pump that has stayed parked can acknowledge a new request in place.
// Inside a write, a boundary request has to wait for the block to finish.
static inline bool audiopump_ack_park(audiopump_ctx_t *ctx, bool in_write) {
    const uint32_t request = AUDIOPUMP_LOAD_ACQ(&ctx->park_req);
    if (!request || ctx->stop || (in_write
        && ((request & AUDIOPUMP_PARK_MODE_MASK) != AUDIOPUMP_PARK_IN_WRITE
            || audiopump_drop_requested(ctx)))) {
        return false;
    }
    AUDIOPUMP_STORE_REL(&ctx->park_ack, request);
    return true;
}

// A pause that arrived while a block was being written: stay here, with the
// rest of the block in hand, until unpark(), stop or deinit drops the block.
// Returns how long it waited.
static uint64_t AUDIODSP_HOT audiopump_park_in_write(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, audiopump_out_t *out) {
    AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_PARK);
    const uint64_t start = audiopump_now_us();
    ctx->status[STATUS_PARKED] = 1;
    ctx->status[STATUS_PARKS] = ++out->parks;
    while (audiopump_ack_park(ctx, true)) {
        port->park_spin(AUDIOPUMP_RING_WAIT_US);
    }
    AUDIOPUMP_STORE_REL(&ctx->park_ack, 0);
    ctx->status[STATUS_PARKED] = 0;
    const uint64_t elapsed = audiopump_now_us() - start;
    out->park_us += elapsed;
    ctx->status[STATUS_PARK_US] = out->park_us;
    AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_SINK);
    return elapsed;
}

// The sink: what it took.
static uint32_t AUDIODSP_HOT audiopump_emit_sink(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    audiopump_out_t *out) {
    uint32_t written = 0;
    if (ctx->csink_on && length) {
        AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_SINK);
        const uint64_t s0 = audiopump_now_us();
        written = audiopump_csink_write(ctx, port, buffer, length, out);
        out->sink_us += audiopump_now_us() - s0;
        if (!ctx->csink_gone) {
            out->sink_bytes += written;
        }
        ctx->status[STATUS_SINK_BYTES] = out->sink_bytes;
        ctx->status[STATUS_SINK_TIMEOUTS] = out->sink_timeouts;
        return written;
    }
    // The port owns the sink, whether it writes to a file or a speaker.
    if (ctx->to_sink && length && port->sink_write != NULL) {
        AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_SINK);
        // Just before a write is when the speaker's queue is shortest, so
        // this is where silence it made up while starved shows: bytes it
        // clocked beyond everything we had written.
        if (port->sink_dma_bytes != NULL) {
            const uint64_t clocked = port->sink_dma_bytes() - ctx->dma_start;
            if (clocked > out->sink_bytes
                && clocked - out->sink_bytes > ctx->dma_lag_max) {
                ctx->dma_lag_max = clocked - out->sink_bytes;
            }
        }
        bool timed_out = false;
        const uint64_t s0 = audiopump_now_us();
        uint64_t parked_us = 0;
        // About 10 ms of whole frames in each threaded write. Each write
        // gets its own timeout so a sink making progress can take longer
        // to accept the whole block.
        uint32_t chunk = length;
        if (!ctx->service_mode && port->park_spin != NULL) {
            const uint32_t frames = ctx->stream_rate / 100u;
            chunk = ctx->frame_bytes && frames
                ? ctx->frame_bytes * frames : 2048u;
        }
        while (written < length && !ctx->stop && !audiopump_drop_requested(ctx)) {
            const uint32_t want = length - written < chunk
                ? length - written : chunk;
            const uint32_t n = port->sink_write(buffer + written, want,
                ctx->sink_timeout_ms, &timed_out);
            written += n;
            if (timed_out || n < want || written >= length || ctx->stop) {
                break;
            }
            if (!ctx->service_mode && !ctx->parked && port->park_spin != NULL
                && (AUDIOPUMP_LOAD_ACQ(&ctx->park_req) & AUDIOPUMP_PARK_MODE_MASK)
                    == AUDIOPUMP_PARK_IN_WRITE) {
                ctx->status[STATUS_SINK_BYTES] = out->sink_bytes + written;
                parked_us += audiopump_park_in_write(ctx, port, out);
            }
        }
        out->sink_us += audiopump_now_us() - s0 - parked_us;
        if (timed_out) {
            out->sink_timeouts++;
        }
        out->sink_bytes += written;
        // Published here and not only at the end of a block, because a held
        // park writes silence for as long as it lasts and anything comparing
        // this word with the byte clock would read that silence as starved.
        ctx->status[STATUS_SINK_BYTES] = out->sink_bytes;
    } else {
        written = length;   // no sink: nothing is owed to it
    }
    return written;
}

// The same, ramped: `up` fades it in, `down` fades it out, both makes a
// block that does each. Ramped in the fade scratch a piece at a time, so a
// block of any length can be faded without a scratch its size. A stream that
// is not signed 16-bit goes out as it is -- there is no gain to ramp.
static void AUDIODSP_HOT audiopump_emit_faded(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    bool up, bool down, audiopump_out_t *out) {
    uint32_t channels = 2;
    bool s16 = true;
    if (ctx->conv == NULL) {
        const audiosample_base_t *base = MP_OBJ_TO_PTR(ctx->sample);
        channels = base->channel_count;
        s16 = base->bits_per_sample == 16 && base->samples_signed;
    }
    const uint32_t frame = channels * 2u;
    const uint32_t chunk = frame ? (ctx->fade_len / frame) * frame : 0;
    if (!(up || down) || !s16 || ctx->fade == NULL || chunk == 0
        || length < frame) {
        audiopump_emit(ctx, port, buffer, length, out, length);
        return;
    }
    const uint32_t total = length / frame;
    uint32_t done = 0;
    while (done < length && !ctx->stop && !audiopump_drop_requested(ctx)) {
        uint32_t n = length - done;
        if (n > chunk) {
            n = chunk;
        }
        if (buffer + done != ctx->fade) {
            memmove(ctx->fade, buffer + done, n);
        }
        audiopump_ramp((int16_t *)ctx->fade, n / frame, channels,
            done / frame, total, up, down);
        // The clock moves once, with the last piece, by the whole block.
        audiopump_emit(ctx, port, ctx->fade, n, out,
            done + n >= length ? length : 0);
        done += n;
    }
}

// The service-mode form of audiopump_emit_faded(): the same pieces in the
// same order, but a sink that takes less than a piece ends it there, with
// what's left kept in ctx->tail for audiopump_tail_resume(). Starts `done`
// bytes into the block with `sunk` of that piece already written, which the
// ring, the tap and the clock have had even if the sink took zero bytes.
// True when the whole block is out.
static bool AUDIODSP_HOT audiopump_emit_kept(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const uint8_t *buffer, uint32_t length,
    bool up, bool down, uint32_t done, uint32_t sunk, bool published,
    audiopump_out_t *out) {
    uint32_t channels = 2;
    bool s16 = true;
    if (ctx->conv == NULL) {
        const audiosample_base_t *base = MP_OBJ_TO_PTR(ctx->sample);
        channels = base->channel_count;
        s16 = base->bits_per_sample == 16 && base->samples_signed;
    }
    const uint32_t frame = channels * 2u;
    const uint32_t chunk = frame ? (ctx->fade_len / frame) * frame : 0;
    const bool faded = (up || down) && s16 && ctx->fade != NULL && chunk != 0
        && length >= frame;
    const uint32_t total = faded ? length / frame : 0;
    while (done < length) {
        uint32_t n = length - done;
        const uint8_t *piece = buffer + done;
        if (faded) {
            if (n > chunk) {
                n = chunk;
            }
            // Faded again from the block on a resume: the same ramp gives
            // the same samples, and the scratch may have been used since.
            memmove(ctx->fade, piece, n);
            audiopump_ramp((int16_t *)ctx->fade, n / frame, channels,
                done / frame, total, up, down);
            piece = ctx->fade;
        }
        if (!published) {
            // The clock moves once, with the last piece, by the whole block.
            audiopump_emit_front(ctx, port, piece, n, out,
                done + n >= length ? length : 0);
        }
        const uint32_t w = audiopump_emit_sink(ctx, port, piece + sunk,
            n - sunk, out);
        if (w < n - sunk) {
            ctx->tail.pending = true;
            ctx->tail.buffer = buffer;
            ctx->tail.length = length;
            ctx->tail.done = done;
            ctx->tail.sunk = sunk + w;
            ctx->tail.up = up;
            ctx->tail.down = down;
            return false;
        }
        done += n;
        sunk = 0;
        published = false;
    }
    ctx->tail.pending = false;
    return true;
}

// How much audio is queued ahead of the speaker, in bytes. False where
// nothing can say: no ring, and a sink whose driver does not count what it
// clocked.
static bool audiopump_level(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, const audiopump_out_t *out,
    uint32_t *level) {
    if (ctx->ring != NULL) {
        *level = ctx->ring_w - AUDIOPUMP_LOAD_ACQ(&ctx->ring_r);
        return true;
    }
    if (ctx->to_sink && !ctx->csink_on && port->sink_dma_bytes != NULL) {
        const uint64_t clocked = port->sink_dma_bytes() - ctx->dma_start;
        if (clocked > out->sink_bytes
            && clocked - out->sink_bytes > ctx->dma_lag_max) {
            ctx->dma_lag_max = clocked - out->sink_bytes;
        }
        const uint64_t ours = clocked - ctx->dma_lag_max;
        *level = out->sink_bytes > ours
            ? (uint32_t)(out->sink_bytes - ours) : 0;
        return true;
    }
    return false;
}

// A park with a deadline. One block of the graph is already held in the fade
// scratch; the graph is not touched again until unpark(). If unpark() comes
// while the speaker still has more than that block queued, the block goes out
// as it was and nothing was audible. If the queue gets down to it first, it
// goes out faded to silence, the pump keeps the speaker fed with silence for
// as long as the park lasts, and the first block after unpark() fades in.
// Where nothing can report the queue, the block goes out faded at once.
static void AUDIODSP_HOT audiopump_hold(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, audiopump_out_t *out) {
    AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_PARK);
    const uint64_t start = audiopump_now_us();
    out->parks++;
    ctx->parked = true;
    ctx->status[STATUS_PARKED] = 1;
    ctx->status[STATUS_PARKS] = out->parks;
    // An oversized block was already faded in pieces. The scratch still
    // bounds each stretch of silence the park can write.
    const uint32_t len = ctx->held_len < ctx->fade_len ? ctx->held_len : ctx->fade_len;
    bool faded = ctx->held_faded;
    bool silent = false;
    while (audiopump_ack_park(ctx, false)) {
        uint32_t level = 0;
        const bool known = audiopump_level(ctx, port, out, &level);
        // Three blocks, not one: the deadline is polled every millisecond, a
        // driver's byte clock moves a whole DMA descriptor at a time (2.7 ms
        // at 128 frames), and the faded block has to be in the queue before
        // the queue is dry. Two was measured on an ESP32-P4 at a 32 ms ring
        // and let the speaker run dry for 3 ms before the fade arrived.
        const bool due = !known || level <= 3u * len;
        if (!faded && due) {
            audiopump_emit_faded(ctx, port, ctx->fade, len, ctx->fade_in, true,
                out);
            ctx->fade_in = false;
            faded = true;
            ctx->fades++;
            continue;
        }
        if (faded && known && due && len) {
            if (!silent) {
                memset(ctx->fade, 0, len);
                silent = true;
            }
            audiopump_emit(ctx, port, ctx->fade, len, out, 0);
            ctx->silence_bytes += len;
            continue;
        }
        if (port->park_spin == NULL) {
            break;
        }
        // A millisecond while there is a deadline to watch; the ordinary
        // park ceiling once there is not.
        port->park_spin(faded && !known ? 100000 : 1000);
    }
    AUDIOPUMP_STORE_REL(&ctx->park_ack, 0);
    ctx->parked = false;
    ctx->status[STATUS_PARKED] = 0;
    out->park_us += audiopump_now_us() - start;
    ctx->status[STATUS_PARK_US] = out->park_us;
    if (!ctx->stop) {
        if (!faded) {
            audiopump_emit_faded(ctx, port, ctx->fade, len, ctx->fade_in, false,
                out);
            ctx->fade_in = false;
            ctx->clean_holds++;
        } else {
            ctx->fade_in = true;
        }
    }
    ctx->holding = false;
    ctx->held_faded = false;
}

// A block held for a fading park whose request went before the pump waited
// on it: unpark() or a park() that timed out, landing between the pull and
// the next turn. The block is next in line, so it goes out as it was.
// Without this it was never written, and the next fading park sent it out of
// order.
static void AUDIODSP_HOT audiopump_release_held(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, audiopump_out_t *out) {
    if (!ctx->held_faded) {
        audiopump_emit_faded(ctx, port, ctx->fade, ctx->held_len, ctx->fade_in,
            false, out);
        ctx->fade_in = false;
    } else {
        ctx->fade_in = true;
    }
    ctx->holding = false;
    ctx->held_faded = false;
}

// Reserve space in the output format, bounded by what conversion can emit.
static uint32_t audiopump_output_block(const audiopump_ctx_t *ctx,
    const audiosample_base_t *sample) {
    const uint32_t bytes = (uint32_t)sample->max_buffer_length;
    if (ctx->conv == NULL) {
        return bytes;
    }
    const uint32_t in_frame = (uint32_t)ctx->conv_channels * (ctx->conv_bits / 8u);
    const uint32_t frames = bytes / in_frame;
    const uint32_t capacity = ctx->conv_len / 4u;
    return (frames < capacity ? frames : capacity) * 4u;
}

static bool audiopump_block_exceeds_ring(const audiopump_ctx_t *ctx,
    const audiosample_base_t *sample) {
    return ctx->ring != NULL && audiopump_output_block(ctx, sample) > ctx->ring_len;
}

static MP_NORETURN void audiopump_raise_ring_capacity(void) {
    mp_raise_ValueError(MP_ERROR_TEXT("block too large for service ring"));
}

// The tail a retarget or a fading swap adopts. Inside the lock.
static void audiopump_adopt(audiopump_ctx_t *ctx, mp_obj_t sample,
    const audiosample_p_t *protocol, int loop) {
    ctx->protocol = protocol;
    ctx->sample = sample;
    if (loop >= 0) {
        ctx->loop = loop != 0;
    }
    ctx->sample_type = (const void *)((mp_obj_base_t *)MP_OBJ_TO_PTR(sample))->type;
    ctx->max_block_bytes = audiopump_output_block(ctx, MP_OBJ_TO_PTR(sample));
}

// Adopt a pending fading swap. Call with the pump lock held.
static bool audiopump_swap_locked(audiopump_ctx_t *ctx) {
    if (!ctx->swap_req) {
        return false;
    }
    audiopump_adopt(ctx, ctx->swap_sample, ctx->swap_protocol, ctx->swap_loop);
    // A plain retarget queued during the outgoing write belonged to a tail
    // this newer fade just replaced. Its loop flag must go with that tail.
    AUDIOPUMP_STORE_REL(&ctx->retarget_req, false);
    ctx->retarget_loop = -1;
    ctx->swap_req = false;
    ctx->fade_in = true;
    ctx->fades++;
    ctx->swap_done = true;
    return true;
}

// The old tail's last block is out, faded; now the swap, under the lock, and
// the new tail's first block fades in.
static void audiopump_swap_now(audiopump_ctx_t *ctx) {
    audiodsp_pump_lock_acquire_pump();
    (void)audiopump_swap_locked(ctx);
    audiodsp_pump_lock_release_pump();
}

// An unadopted replacement has no reader after the pump has decided to end.
// Drop its root inside the lock, even when the caller already stopped waiting.
static void audiopump_cancel_swap_locked(audiopump_ctx_t *ctx) {
    ctx->swap_req = false;
    ctx->swap_sample = MP_OBJ_NULL;
    ctx->swap_protocol = NULL;
    AUDIOPUMP_STORE_REL(&MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT], MP_OBJ_NULL);
}

// Decide under the same lock retarget takes. EOF can take a replacement
// while pulls remain. A fault or the pull limit ends the pump outright.
static bool audiopump_ends_locked(audiopump_ctx_t *ctx, bool can_retarget) {
    const bool ends = !can_retarget
        || (!AUDIOPUMP_LOAD_ACQ(&ctx->retarget_req)
            && !audiopump_swap_locked(ctx));
    if (ends && ctx->swap_req) {
        audiopump_cancel_swap_locked(ctx);
    }
    AUDIOPUMP_STORE_REL(&ctx->ended, ends);
    return ends;
}

static bool audiopump_one_shot_ends(audiopump_ctx_t *ctx, uint64_t blocks) {
    audiodsp_pump_lock_acquire_pump();
    const bool ends = audiopump_ends_locked(ctx, blocks < ctx->blocks);
    audiodsp_pump_lock_release_pump();
    return ends;
}

// Service mode: the rest of a block the sink didn't take, before anything
// new is pulled. True once it's all out.
// The tail points into a block the current sample handed back, so it lives
// only as long as that block can be trusted. stop(), a teardown, a plain
// retarget and a deinit() drop it whole: what was due to follow it (a loop's
// rewind, the end) belonged to the old sample too. A boundary park drops
// only the bytes, because the graph may be rewired before the next service();
// a swap, rewind or end that was waiting on them still happens.
static void audiopump_tail_drop(audiopump_ctx_t *ctx, bool keep_after) {
    ctx->tail.pending = false;
    ctx->tail.buffer = NULL;
    if (!keep_after) {
        ctx->tail.swap = false;
        ctx->tail.reset = false;
        ctx->tail.end = false;
    }
}

static bool AUDIODSP_HOT audiopump_tail_resume(audiopump_ctx_t *ctx,
    const audiodsp_port_ops_t *port, audiopump_out_t *out) {
    bool emitted = audiopump_emit_kept(ctx, port, ctx->tail.buffer, ctx->tail.length,
        ctx->tail.up, ctx->tail.down, ctx->tail.done, ctx->tail.sunk, true, out);
    ctx->status[STATUS_SINK_US] = out->sink_us;
    ctx->status[STATUS_SINK_TIMEOUTS] = out->sink_timeouts;
    return emitted;
}

static int AUDIODSP_HOT audiopump_run_blocks(audiopump_ctx_t *ctx,
    uint64_t budget) {
    uint64_t digest = ctx->acc_digest;
    uint64_t blocks = ctx->acc_blocks;
    uint64_t bytes = ctx->acc_bytes;
    uint64_t error = ctx->acc_error;
    uint64_t pull_us = ctx->acc_pull_us;
    uint64_t max_pull_us = ctx->acc_max_pull_us;
    audiopump_out_t out = {
        .ring_ovf = ctx->acc_ring_ovf,
        .sink_us = ctx->acc_sink_us,
        .sink_bytes = ctx->acc_sink_bytes,
        .sink_timeouts = ctx->acc_sink_timeouts,
        .parks = ctx->acc_parks,
        .park_us = ctx->acc_park_us,
    };
    uint64_t ring_waits = ctx->acc_ring_waits;
    uint64_t ring_wait_us = ctx->acc_ring_wait_us;
    uint64_t event_us_max = ctx->acc_event_us_max;
    audiodsp_buffer_result_t result = ctx->acc_result;
    const uint64_t wall_start = ctx->wall_start;
    uint64_t spent = 0;
    int why = AUDIOPUMP_SERVICE_DONE;
    // Resolved once per call rather than per block: this is the hot loop and
    // the binding cannot change under it.
    const audiodsp_port_ops_t *port = audiodsp_port();
    // Can this build make the pump WAIT for the ring rather than drop into it?
    // Three things have to be true and none of them changes inside the loop:
    // there is a ring, there is a thread of our own to put to sleep, and the
    // driver has a wait that a wake can end. A build missing any of them keeps
    // the old drop-and-count behaviour, which is still the honest thing on a
    // port that cannot sleep -- and STATUS_RING_OVF then means what it always
    // meant.
    const bool ring_waits_here = ctx->ring != NULL && !ctx->service_mode
        && port->park_spin != NULL;
    // Every wait the loop counts, summed, as of the end of the last block.
    uint64_t waits_seen = out.sink_us + ring_wait_us + out.park_us;

    const bool root_block = ctx->to_sink && !ctx->service_mode;
    // A short write or fading park can leave bytes due after the last pull.
    while ((blocks < ctx->blocks || ctx->tail.pending || ctx->tail.end
            || ctx->holding) && !ctx->stop) {
        AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_TOP);
        if (spent >= budget) {
            why = AUDIOPUMP_SERVICE_MORE;
            break;
        }
        // A pause can leave part of a block to write before the next pull.
        // End the park before offering those bytes to the sink.
        if (ctx->service_mode && ctx->parked && !AUDIOPUMP_LOAD_ACQ(&ctx->park_req)) {
            ctx->parked = false;
            ctx->status[STATUS_PARKED] = 0;
            out.park_us += audiopump_now_us() - ctx->park_enter_us;
            ctx->status[STATUS_PARK_US] = out.park_us;
        }
        // Service mode: what the sink didn't take last time goes first, and
        // then what was waiting for it.
        if (ctx->tail.pending && ctx->sample != MP_OBJ_NULL
            && audiosample_deinited((audiosample_base_t *)MP_OBJ_TO_PTR(ctx->sample))) {
            audiopump_tail_drop(ctx, false);    // the pull below reports it
        }
        // The unwritten bytes and anything waiting on them resume only
        // after unpark().
        if ((ctx->tail.pending || ctx->tail.swap || ctx->tail.reset || ctx->tail.end)
            && !ctx->holding && !AUDIOPUMP_LOAD_ACQ(&ctx->park_req)) {
            if (ctx->tail.pending && !audiopump_tail_resume(ctx, port, &out)) {
                why = AUDIOPUMP_SERVICE_FULL;
                break;
            }
            if (ctx->csink_gone) {
                error = 6;
                break;
            }
            if (ctx->tail.swap) {
                ctx->tail.swap = false;
                audiopump_swap_now(ctx);
            }
            if (ctx->tail.reset) {
                ctx->tail.reset = false;
                AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_RESET);
                (void)audiodsp_sample_reset(&ctx->source, false, 0);
            }
            if (ctx->tail.end) {
                ctx->tail.end = false;
                if (audiopump_one_shot_ends(ctx, blocks)) {
                    error = 3;
                    break;
                }
            }
            continue;
        }
        // The ring is the pace, on every port that has one. A block that will
        // not fit is not dropped and not overwritten: the pull simply does not
        // happen until the consumer has made room. That is what an I2S write
        // does on a board, and it is why `ovf` is 0 by construction rather
        // than by luck -- by the time a drop counter says a block was lost the
        // block is gone, so there is no policy that can be built on top of it.
        //
        // The two ports differ only in who does the waiting. With no thread
        // (wasm, and any build whose driver did not bind) the loop gives the
        // thread back and the caller comes round again after its drain. With a
        // thread the loop SLEEPS here, and a `stop` or a `park` still gets
        // through on the next turn because both of them wake it.
        // A pending service tail already has its ring space. A held fade
        // that went out oversized needs no more ring space either.
        if (ctx->service_mode && ctx->ring != NULL && blocks < ctx->blocks) {
            if (!audiopump_service_room(ctx)) {
                why = AUDIOPUMP_SERVICE_FULL;
                break;
            }
        } else if (ring_waits_here && !ctx->held_faded && !AUDIOPUMP_LOAD_ACQ(&ctx->park_req)
                   && ctx->max_block_bytes && ctx->max_block_bytes <= ctx->ring_len) {
            // `!park_req` is not belt and braces. Without it a park asked for
            // while the ring is full is a LIVE LOCK: the wait below exits at
            // once because park_req is set, `continue` goes back to the top,
            // the ring is still full so it waits again, and the park branch
            // below is never reached. Measured as park() returning False after
            // 897 ms of a spinning core.
            // The `need <= ring_len` guard is not defensive tidiness. A ring
            // shorter than ONE block of this graph can never hold one -- an
            // audiocore.RawSample hands back its whole buffer, so a half-second
            // tone is a 96 kB block -- and waiting for room that cannot arrive
            // would be a hang instead of a fault. That case falls through to
            // the drop below, exactly as before, and STATUS_RING_OVF names it.
            const uint32_t need = ctx->max_block_bytes;
            if (ctx->ring_len - (ctx->ring_w - AUDIOPUMP_LOAD_ACQ(&ctx->ring_r))
                < need) {
                const uint64_t w0 = audiopump_now_us();
                // Both published BEFORE the first sleep. The flag, because a
                // drain that runs between the check and the sleep must still
                // see a waiter and wake it. The COUNT, because a pump that is
                // still inside the wait is exactly the state anything watching
                // wants to know about -- publishing it on the way out instead
                // made a stopped pump read as a pump that had never waited,
                // and the gate for this change reported 0 waits while it was
                // sitting in one.
                AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_RING_WAIT);
                ctx->ring_wait = true;
                ring_waits++;
                ctx->status[STATUS_RING_WAITS] = ring_waits;
                while (!ctx->stop && !AUDIOPUMP_LOAD_ACQ(&ctx->park_req)) {
                    if (ctx->ring_len
                        - (ctx->ring_w - AUDIOPUMP_LOAD_ACQ(&ctx->ring_r))
                        >= need) {
                        break;
                    }
                    port->park_spin(AUDIOPUMP_RING_WAIT_US);
                }
                ctx->ring_wait = false;
                ring_wait_us += audiopump_now_us() - w0;
                ctx->status[STATUS_RING_WAIT_US] = ring_wait_us;
                // Round again rather than falling through: `stop` ends the
                // loop at the top, a park is handled below on the next turn,
                // and a retarget that landed while we slept is read inside the
                // lock as usual. Nothing here has advanced `spent`, so the
                // budget test at the top cannot loop.
                continue;
            }
        }
        // The park, at the block boundary and nowhere else. The control
        // thread asks; the pump finishes the block it is in, says it has
        // parked, and waits.
        //
        // A park that may fade pulls one block more first and holds it: the
        // pull below runs with `hold_this` set, and the next turn round comes
        // back here holding it, to wait out the park against the deadline.
        bool kept = false;
        const uint32_t park_req = AUDIOPUMP_LOAD_ACQ(&ctx->park_req);
        const bool hold_this = (park_req & AUDIOPUMP_PARK_MODE_MASK) == AUDIOPUMP_PARK_FADE
            && !ctx->service_mode && ctx->fade != NULL && port->park_spin != NULL;
        if (ctx->holding && (hold_this || !park_req)) {
            if (hold_this) {
                audiopump_hold(ctx, port, &out);
            } else {
                audiopump_release_held(ctx, port, &out);
            }
            if (ctx->csink_gone) {
                error = 6;
                break;
            }
            continue;
        }
        if (park_req && !hold_this) {
            // Nothing can clear park_req while this call holds the only
            // thread, so waiting here is a hang, not a park. Give the thread
            // back parked, count the park once however many service() calls
            // arrive while it lasts, and charge the time when it ends.
            if (ctx->service_mode) {
                if (!ctx->parked) {
                    out.parks++;
                    ctx->parked = true;
                    ctx->status[STATUS_PARKED] = 1;
                    ctx->status[STATUS_PARKS] = out.parks;
                    ctx->acc_parks = out.parks;
                    ctx->park_enter_us = audiopump_now_us();
                }
                why = AUDIOPUMP_SERVICE_PARKED;
                break;
            }
            AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_PARK);
            const uint64_t park_start = audiopump_now_us();
            out.parks++;
            ctx->parked = true;
            ctx->status[STATUS_PARKED] = 1;
            ctx->status[STATUS_PARKS] = out.parks;
            while (audiopump_ack_park(ctx, false)) {
                if (port->park_spin == NULL) {
                    // No driver, and service_mode left above -- so this is a
                    // pull() that somehow got here. Break rather than spin, so
                    // it returns instead of hanging the only thread there is.
                    break;
                }
                // The driver's wait. It BLOCKS on all three ports -- a
                // direct-to-task notify on esp32, an auto-reset event on
                // Windows, a condvar on unix -- and the wake at the other end
                // is what ends it. 100 ms is a ceiling, not a period. The two
                // desktop branches used to yield here instead of waiting,
                // which made this loop a tight spin on a whole core for as
                // long as the pump was parked; see the driver's own note.
                port->park_spin(100000);
            }
            AUDIOPUMP_STORE_REL(&ctx->park_ack, 0);
            ctx->parked = false;
            ctx->status[STATUS_PARKED] = 0;
            out.park_us += audiopump_now_us() - park_start;
            ctx->status[STATUS_PARK_US] = out.park_us;
            if (ctx->stop) {
                break;
            }
            // Round again rather than pulling. The ring may have filled while
            // this was parked -- an unpark is not a promise that there is
            // room -- and pulling here would drop exactly the block the wait
            // above exists to keep.
            continue;
        }
        // Only finish output already in hand after the last allowed pull.
        if (blocks >= ctx->blocks) {
            break;
        }
        // A starved ring in front of a sink that still has plenty queued:
        // wait for the ring rather than write silence into the middle of
        // the sound. A garbage collection on the interpreter can stop the
        // ring's producer for longer than the ring holds, and the sink's own
        // lead outlasts it. Below that lead the silent block goes as before,
        // so the sink never runs dry because of this.
        if (ctx->csink_lead && !ctx->service_mode && port->park_spin != NULL
            && !ctx->csink_gone && audiopump_ring_starved(ctx->sample)) {
            const int room = ctx->csink.space(ctx->csink.ctx);
            if (room >= 0 && (uint32_t)room < ctx->csink_cap
                && ctx->csink_cap - (uint32_t)room > ctx->csink_lead) {
                const uint64_t w0 = audiopump_now_us();
                AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_RING_WAIT);
                port->park_spin(AUDIOPUMP_LEAD_WAIT_US);
                // Charged as time waiting on the sink, which it is: the
                // sink's lead is what decides how long it can last. The
                // busy figures stay what the pump spent working.
                out.sink_us += audiopump_now_us() - w0;
                ctx->status[STATUS_SINK_US] = out.sink_us;
                // Round again: stop, park and retarget are all at the top.
                continue;
            }
        }

        const uint8_t *buffer = NULL;
        uint32_t length = 0;
        const uint64_t t0 = audiopump_now_us();
        // The lock, held for exactly one block pull and nothing else. The
        // control path takes the same lock around its final swap, so a
        // rewire can no longer land in the middle of a pull -- which is what
        // killed Phaser 5 times out of 5 on the desktop and panicked core 0
        // on the P4 at the same statement. Nobody has to call park() for
        // this; the lock is inside audiodsp, at the write.
        //
        // NOT held across the sink write below: that blocks for up to a DMA
        // block, and holding it there would make every knob wait for the
        // speaker instead of for the arithmetic.
        AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_LOCK);
        audiodsp_pump_lock_acquire_pump();
        AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_PULL);
        // A fading swap is pending: this block is the current tail's last,
        // and it goes out faded before the swap below. On the run's final
        // pull there is nothing to swap to, so the block still fades out
        // and the pump ends after it.
        const bool last_pull = blocks + 1 == ctx->blocks;
        const bool fading_out = ctx->swap_req;
        const bool swapping = fading_out && !last_pull;
        // Re-read the tail INSIDE the lock. A retarget that swapped it is
        // holding this lock while it does, so either we see the whole swap or
        // none of it -- the registry entry the handoff page designs, which is
        // one word of state and one lock rather than a park.
        if (AUDIOPUMP_LOAD_ACQ(&ctx->retarget_req)) {
            AUDIOPUMP_STORE_REL(&ctx->retarget_req, false);
            if (ctx->retarget_loop >= 0) {
                ctx->loop = ctx->retarget_loop != 0;
                ctx->retarget_loop = -1;
            }
            ctx->sample_type = (const void *)
                ((mp_obj_base_t *)MP_OBJ_TO_PTR(ctx->sample))->type;
            // And what the NEW tail can hand back in one pull, because that is
            // the number the ring reserves room for above. A retarget from a
            // 512-byte Mixer to a 96 kB RawSample used to leave the reservation
            // at 512 and the write would then drop the block it could not fit
            // -- which on the service port was a stall and is now a drop the
            // wait was supposed to have prevented. One word, read out of the
            // base struct with no runtime call, inside the lock the swap used.
            ctx->max_block_bytes = audiopump_output_block(ctx, MP_OBJ_TO_PTR(ctx->sample));
            // Service mode checked the ring's room against the old tail's
            // block. Check it again for the new tail's, and pull once the
            // ring has drained rather than drop the block.
            if (ctx->service_mode && ctx->ring != NULL
                && !audiopump_service_room(ctx)) {
                audiodsp_pump_lock_release_pump();
                why = AUDIOPUMP_SERVICE_FULL;
                break;
            }
        }
        // The net under the finaliser, and it has to be INSIDE the lock and
        // AFTER the retarget: a retarget to a different class legitimately
        // changes the type word, and checking before the swap was applied
        // called every live class swap a re-inited heap. A type word that is
        // no longer the one adopted, with no retarget pending, does mean the
        // heap holding the graph has been re-inited and re-used: stop, rather
        // than hand the DSP a pointer out of somebody else's object.
        if (ctx->sample_type != NULL
            && (const void *)((mp_obj_base_t *)MP_OBJ_TO_PTR(ctx->sample))->type
               != ctx->sample_type) {
            (void)audiopump_ends_locked(ctx, false);
            audiodsp_pump_lock_release_pump();
            error = 4;
            break;
        }
        // The timestamped events, applied at the top of the block and
        // nowhere else -- inside the lock the pump already holds, so an
        // insert from the interpreter either lands wholly before this pass or
        // wholly after it. Every event whose frame falls inside the block
        // about to be pulled goes now; one already behind goes now too and is
        // counted late. That is block-accurate and no better: the nodes
        // produce fixed-length blocks and splitting one is not a small
        // change.
        if (ctx->events != MP_OBJ_NULL) {
            const uint64_t e0 = audiopump_now_us();
            (void)audiopump_events_apply(ctx->events, ctx->frames,
                ctx->block_frames);
            const uint64_t edt = audiopump_now_us() - e0;
            if (edt > event_us_max) {
                event_us_max = edt;
                ctx->status[STATUS_EVENT_US_MAX] = event_us_max;
            }
        }
        audiodsp_status_t status = audiodsp_sample_get(&ctx->source, false, 0,
            &buffer, &length, &result);
        const uint32_t fault = audiodsp_pump_fault_get();
        const bool buffer_error = status != AUDIODSP_STATUS_OK
            || result == AUDIODSP_BUFFER_ERROR;
        const bool empty_error = buffer == NULL
            && (result != AUDIODSP_BUFFER_DONE || length != 0 || ctx->loop);
        // Retarget cannot use the last slot once the pull has filled it,
        // even while the sink still owes that block.
        if (last_pull && buffer != NULL) {
            AUDIOPUMP_STORE_REL(&ctx->pulls_exhausted, 1);
        }
        if (buffer_error || fault != AUDIODSP_PUMP_FAULT_NONE || empty_error) {
            (void)audiopump_ends_locked(ctx, false);
        }
        if (root_block && buffer != NULL) {
            AUDIOPUMP_STORE_REL(
                &MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK], ctx->sample);
        }
        audiodsp_pump_lock_release_pump();
        AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_DIGEST);
        const uint64_t dt = audiopump_now_us() - t0;
        pull_us += dt;
        if (dt > max_pull_us) {
            max_pull_us = dt;
        }
        // A pull no longer raises: audiodsp's funnel returns GET_BUFFER_ERROR
        // and leaves a code in its fault register instead of longjmping off a
        // thread that has no interpreter state to allocate the exception
        // from. So a deinited node, a missing protocol or a file-backed
        // source in the graph all arrive HERE, as a number, and the pump
        // stops pulling that source and publishes why.
        if (buffer_error) {
            error = 1;
            ctx->status[STATUS_FAULT] = fault;
            break;
        }
        if (fault != AUDIODSP_PUMP_FAULT_NONE) {
            // A node swallowed the error into silence -- every node in the
            // palette treats GET_BUFFER_ERROR from its source as "produce
            // zeros" -- so the result came back clean and the graph is quietly
            // wrong. That is the failure worth catching: stop, and say which.
            error = 5;
            ctx->status[STATUS_FAULT] = fault;
            break;
        }
        if (buffer == NULL) {
            // A one-shot source can report EOF without a final block.
            // Keep an empty looping source from spinning without output.
            const bool eof = result == AUDIODSP_BUFFER_DONE && length == 0
                && !ctx->loop;
            // A retarget that got in first, plain or fading, plays instead.
            if (eof && !ctx->stop && !audiopump_one_shot_ends(ctx, blocks)) {
                result = AUDIODSP_BUFFER_MORE_DATA;
                continue;
            }
            error = eof ? 3 : 2;
            break;
        }
        // A stop that arrived while the pull was running must not be followed
        // by a sink write: the write blocks for up to sink_timeout_ms, and a
        // teardown waiting for this task is waiting exactly that long.
        if (ctx->stop) {
            break;
        }
        // The conversion, before anything looks at the block: the digest,
        // the ring, the tap and the sink all see what will be clocked, not
        // what the source happened to store. One branch when there is
        // nothing to convert, which is every graph audiodsp builds.
        if (ctx->conv != NULL && length) {
            length = audiopump_convert_block(ctx, buffer, length);
            buffer = ctx->conv;
        }
        for (uint32_t i = 0; i < length; i++) {
            digest ^= buffer[i];
            digest *= FNV_PRIME;
        }

        if (hold_this) {
            // Held, not written: the park decides how it goes out. A block
            // too big for the scratch goes out faded now instead, and the
            // park keeps the speaker fed with silence after it.
            if (length <= ctx->fade_len) {
                memcpy(ctx->fade, buffer, length);
            } else {
                audiopump_emit_faded(ctx, port, buffer, length, ctx->fade_in,
                    true, &out);
                ctx->fade_in = false;
                ctx->held_faded = true;
                ctx->fades++;
            }
            ctx->held_len = length;
            ctx->holding = true;
        } else if (ctx->service_mode) {
            // A driver with no thread takes what fits and returns; the rest
            // is kept, not dropped, and goes out on the next service().
            kept = !audiopump_emit_kept(ctx, port, buffer, length,
                ctx->fade_in, fading_out, 0, 0, false, &out);
            ctx->fade_in = false;
        } else {
            audiopump_emit_faded(ctx, port, buffer, length, ctx->fade_in,
                fading_out, &out);
            ctx->fade_in = false;
        }
        if (root_block) {
            AUDIOPUMP_STORE_REL(
                &MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK], MP_OBJ_NULL);
        }
        // The C sink closed under this block or an earlier one: its stream
        // has stopped or its device has gone, and nothing is listening.
        if (ctx->csink_gone) {
            error = 6;
            break;
        }
        if (swapping && !ctx->stop) {
            if (kept) {
                ctx->tail.swap = true;
            } else {
                audiopump_swap_now(ctx);
            }
        }

        // The pace, if one was asked for: hold until this block's moment.
        // Absolute deadlines against the run's start, so a late block is
        // caught up rather than accumulated -- the same reason the drum
        // machine's step timer uses a deadline and not a sleep. A board never
        // asks: the sink is the pace there.
        if (ctx->paced && ctx->stream_rate && ctx->frame_bytes
            && port->sleep_us != NULL) {
            const uint64_t due = wall_start
                + (uint64_t)ctx->frames * 1000000ULL / ctx->stream_rate;
            const bool hal_clock = port->now_us == NULL;
            const uint64_t block_us = hal_clock
                ? ((uint64_t)(length / ctx->frame_bytes) * 1000000ULL
                    + ctx->stream_rate - 1) / ctx->stream_rate : 0;
            while (!ctx->stop) {
                const uint64_t at = audiopump_now_us();
                uint64_t delay = due > at ? due - at : 0;
                if (hal_clock) {
                    // A wrapped deadline can still be ahead by the rest of
                    // this block. A larger delta is stale, not a pace wait.
                    delay = (uint32_t)(due - at);
                    if (delay > block_us || delay > INT32_MAX) {
                        break;
                    }
                }
                if (!delay) {
                    break;
                }
                AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_PACE);
                // park_spin may round to a scheduler tick. Keep the precise
                // sleep and check stop() between slices on the pump thread.
                if (!ctx->service_mode && delay > AUDIOPUMP_PACE_SLICE_US) {
                    delay = AUDIOPUMP_PACE_SLICE_US;
                }
                port->sleep_us(delay);
            }
        }

        // Behind for too long: let the rest of the core run (AUDIOPUMP_BUSY_US).
        if (port->cede != NULL && !ctx->service_mode) {
            const uint64_t waits = out.sink_us + ring_wait_us + out.park_us;
            const uint64_t now = audiopump_now_us();
            if (ctx->busy_since == 0 || waits - waits_seen >= AUDIOPUMP_WAITED_US) {
                ctx->busy_since = now;
            } else if (now - ctx->busy_since >= AUDIOPUMP_BUSY_US) {
                AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_PACE);
                port->cede();
                ctx->cedes++;
                ctx->status[STATUS_CEDES] = ctx->cedes;
                ctx->busy_since = audiopump_now_us();
            }
            waits_seen = waits;
        }

        bytes += length;
        blocks++;
        spent++;
        // Publish as we go so a watching interpreter sees progress.
        ctx->status[STATUS_BLOCKS] = blocks;
        ctx->status[STATUS_BYTES] = bytes;
        ctx->status[STATUS_PULL_US] = pull_us;
        ctx->status[STATUS_SINK_US] = out.sink_us;
        ctx->status[STATUS_SINK_BYTES] = out.sink_bytes;
        ctx->status[STATUS_SINK_TIMEOUTS] = out.sink_timeouts;
        ctx->status[STATUS_MAX_PULL_US] = max_pull_us;
        const audiodsp_pump_lock_stats_t *lock = audiodsp_pump_lock_stats();
        ctx->status[STATUS_LOCK_PUMP_WAIT] = lock->pump_wait_us_max;
        ctx->status[STATUS_LOCK_CTRL_WAIT] = lock->ctrl_wait_us_max;
        ctx->status[STATUS_LOCK_CTRL_HELD] = lock->ctrl_held_us_max;
        ctx->status[STATUS_LOCK_PUMP_TAKES] = lock->pump_takes;
        ctx->status[STATUS_LOCK_CTRL_TAKES] = lock->ctrl_takes;
        if (port->sink_dma_bytes != NULL) {
            ctx->status[STATUS_DMA_BYTES] = port->sink_dma_bytes();
        }
        if (port->sink_rx_bytes != NULL) {
            ctx->status[STATUS_RX_BYTES] = port->sink_rx_bytes();
        }
        // The fading swap takes over after this block, including any part
        // kept for the next service call. EOF belongs to the outgoing tail.
        if (swapping && !ctx->stop) {
            result = AUDIODSP_BUFFER_MORE_DATA;
        }
        if (result == AUDIODSP_BUFFER_DONE) {
            if (!ctx->loop) {
                // A retarget during the write supersedes this sample's EOF.
                if (AUDIOPUMP_LOAD_ACQ(&ctx->retarget_req)) {
                    audiopump_tail_drop(ctx, false);
                    result = AUDIODSP_BUFFER_MORE_DATA;
                    continue;
                }
                if (ctx->holding) {
                    ctx->tail.end = true;
                    continue;
                }
                if (kept) {
                    // The one-shot ends once its last block is all out.
                    ctx->tail.end = true;
                    why = AUDIOPUMP_SERVICE_FULL;
                    break;
                }
                if (!ctx->stop && !audiopump_one_shot_ends(ctx, blocks)) {
                    result = AUDIODSP_BUFFER_MORE_DATA;
                    continue;
                }
                error = 3;
                break;
            }
            // The block that came back WITH the DONE has already been
            // digested, ringed, tapped and written above -- so the last block
            // of the sample is played, and only then is the tail rewound.
            // CircuitPython's i2s_fill_buffer does exactly this and in this
            // order; getting it the other way round clips the final block of
            // every lap.
            //
            // reset goes through the same resolved ops table the pull does,
            // so it never enters the runtime. A RawSample with one buffer
            // says DONE on every pull, which is why a looped RawSample is
            // this branch every single block and has to be this cheap.
            if (kept) {
                ctx->tail.reset = true;     // after the block it rewinds under
            } else if (!ctx->stop) {
                AUDIODSP_PUMP_PHASE(AUDIODSP_PUMP_PHASE_RESET);
                (void)audiodsp_sample_reset(&ctx->source, false, 0);
            }
            result = AUDIODSP_BUFFER_MORE_DATA;
        }
        if (kept) {
            why = AUDIOPUMP_SERVICE_FULL;
            break;
        }
    }

    if (why == AUDIOPUMP_SERVICE_DONE && !AUDIOPUMP_LOAD_ACQ(&ctx->ended)) {
        audiodsp_pump_lock_acquire_pump();
        (void)audiopump_ends_locked(ctx, false);
        audiodsp_pump_lock_release_pump();
    }
    if (root_block) {
        AUDIOPUMP_STORE_REL(
            &MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK], MP_OBJ_NULL);
    }
    ctx->acc_digest = digest;
    ctx->acc_blocks = blocks;
    ctx->acc_bytes = bytes;
    ctx->acc_error = error;
    ctx->acc_pull_us = pull_us;
    ctx->acc_sink_us = out.sink_us;
    ctx->acc_park_us = out.park_us;
    ctx->acc_max_pull_us = max_pull_us;
    ctx->acc_sink_bytes = out.sink_bytes;
    ctx->acc_sink_timeouts = out.sink_timeouts;
    ctx->acc_parks = out.parks;
    ctx->acc_ring_ovf = out.ring_ovf;
    ctx->acc_ring_waits = ring_waits;
    ctx->acc_ring_wait_us = ring_wait_us;
    ctx->acc_event_us_max = event_us_max;
    ctx->acc_result = result;
    return why;
}

// What every threaded port runs: one call, start to finish.
static void audiopump_run(audiopump_ctx_t *ctx) {
    audiopump_run_begin(ctx);
    (void)audiopump_run_blocks(ctx, UINT64_MAX);
    audiopump_run_end(ctx);
}

// --- the MicroPython side, all of it on the interpreter thread ------------

static void audiopump_drop_held_block(void *sample_ptr);

static void audiopump_prepare(mp_obj_t sample, mp_obj_t blocks_in,
    mp_obj_t status_in, mp_obj_t ring_in, audiopump_ctx_t *ctx,
    bool service_spawn) {
    audiodsp_pump_set_drop_held(audiopump_drop_held_block);
    mp_buffer_info_t info;
    mp_get_buffer_raise(status_in, &info, MP_BUFFER_WRITE);
    if (info.len < AUDIOPUMP_STATUS_BYTES) {
        mp_raise_ValueError(MP_ERROR_TEXT("status too small"));
    }
    memset(info.buf, 0, AUDIOPUMP_STATUS_BYTES);

    memset(ctx, 0, sizeof(*ctx));

    if (ring_in != MP_OBJ_NULL && ring_in != mp_const_none) {
        mp_buffer_info_t ring;
        mp_get_buffer_raise(ring_in, &ring, MP_BUFFER_WRITE);
        if (ring.len < 64) {
            mp_raise_ValueError(MP_ERROR_TEXT("ring too small"));
        }
        ctx->ring = ring.buf;
        ctx->ring_len = (uint32_t)ring.len;
    }

    // This is the call that would longjmp on a thread with no interpreter,
    // so it happens here and its result is what the loop carries.
    const audiosample_p_t *protocol = mp_proto_get_or_throw(
        MP_QSTR_protocol_audiosample, sample);
    audiosample_check_for_deinit(MP_OBJ_TO_PTR(sample));
    audiodsp_pump_fault_clear();

    ctx->protocol = protocol;
    ctx->sample = sample;
    ctx->sample_type = (const void *)((mp_obj_base_t *)MP_OBJ_TO_PTR(sample))->type;
    // The clock's units, off the graph rather than guessed. `block_frames` is
    // only a seed: the loop replaces it with the length of the block it
    // actually got, every block, so a graph whose tail produces something
    // other than its declared maximum corrects itself on the first pull.
    audiosample_base_t *base = MP_OBJ_TO_PTR(sample);
    if (service_spawn && audiopump_block_exceeds_ring(ctx, base)) {
        audiopump_raise_ring_capacity();
    }
    // What one pull can hand back. The service loop needs it to know whether
    // the ring has room for another block BEFORE it pulls one, because after
    // the pull there is nowhere to put what it got.
    ctx->stream_rate = base->sample_rate;
    ctx->max_block_bytes = (uint32_t)base->max_buffer_length;
    ctx->frame_bytes = (uint32_t)base->channel_count
        * (uint32_t)(base->bits_per_sample / 8);
    ctx->block_frames = ctx->frame_bytes
        ? base->max_buffer_length / ctx->frame_bytes : 0;
    if (ctx->block_frames == 0) {
        ctx->block_frames = 1;
    }
    // Whatever was attached stays attached across a respawn: the roots are
    // the authority, not the context, which prepare() has just memset.
    ctx->events = MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_EVENTS];
    ctx->tap = MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_TAP];
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_FADE] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK] = MP_OBJ_NULL;
    ctx->status = info.buf;
    // Read the clock once here, on the interpreter thread, before any pump
    // thread exists. On Windows that is what latches QueryPerformanceFrequency
    // -- lazily, from whichever thread asks first -- and doing it here means
    // the pump never races the interpreter for it.
    (void)audiopump_now_us();
    ctx->blocks = (uint64_t)mp_obj_get_int(blocks_in);
    ctx->sink_timeout_ms = 200;
    ctx->source.ops = &audiopump_ops;
    ctx->source.context = ctx;
    ctx->source.info = NULL;

    MP_STATE_VM(audiopump_held)[0] = sample;
    MP_STATE_VM(audiopump_held)[1] = status_in;
    MP_STATE_VM(audiopump_held)[2] = ring_in;
}

// The `sink=` argument, and it is one argument with two meanings because the
// call sites have always used it that way: a PATH on a desktop, where the
// driver opens a file and the loop only ever writes to it, and TRUE on a
// board, where the sink is the I2S channel the driver's own Python surface
// already opened. Neither of them is a thing this file knows how to make.
static void audiopump_open_sink(mp_obj_t sink) {
    if (sink == MP_OBJ_NULL || sink == mp_const_none) {
        return;
    }
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (mp_obj_is_str(sink)) {
        if (port->sink_open == NULL) {
            mp_raise_ValueError(MP_ERROR_TEXT(
                "this build's driver has no file sink"));
        }
        if (!port->sink_open(mp_obj_str_get_str(sink))) {
            mp_raise_OSError(MP_ENOENT);
        }
        audiopump_ctx.to_sink = true;
        return;
    }
    // A published C sink, by value: what a USB speaker's c_sink() returns.
    // Checked against what the pump will write, because the sink's contract
    // is whole frames of its own format and nothing here converts to it.
    mp_buffer_info_t blob;
    if (mp_get_buffer(sink, &blob, MP_BUFFER_READ)) {
        audiopump_ctx_t *ctx = &audiopump_ctx;
        int why = 0;
        if (!pcm_c_sink_copy(&ctx->csink, blob.buf, blob.len)) {
            why = 1;
        } else {
            const audiosample_base_t *base = MP_OBJ_TO_PTR(ctx->sample);
            const bool conv = ctx->conv != NULL;
            const uint32_t channels = conv ? 2u : base->channel_count;
            if (!conv && (base->bits_per_sample != 16 || !base->samples_signed)) {
                why = 2;
            } else if (ctx->csink.bits != 16
                       || ctx->csink.rate != base->sample_rate
                       || ctx->csink.channels != channels
                       || ctx->csink.frame_bytes != channels * 2u) {
                why = 3;
            }
        }
        if (why) {
            // Undo what spawn() set before it got here, so a refusal leaves
            // no pump behind it.
            audiodsp_pump_set_active(false);
            if (why == 1) {
                mp_raise_ValueError(MP_ERROR_TEXT(
                    "sink is not a C sink this build understands"));
            }
            if (why == 2) {
                mp_raise_ValueError(MP_ERROR_TEXT(
                    "a C sink takes signed 16-bit audio"));
            }
            mp_raise_ValueError(MP_ERROR_TEXT(
                "the sink's format is not the graph's"));
        }
        AUDIOPUMP_STORE_REL(&ctx->csink_gain, 32768u);
        ctx->csink_on = true;
        ctx->to_sink = true;
        return;
    }
    if (mp_obj_is_true(sink)) {
        if (port->sink_ready == NULL || !port->sink_ready()) {
            mp_raise_ValueError(MP_ERROR_TEXT("no i2s sink open"));
        }
        audiopump_ctx.to_sink = true;
    }
}

static void audiopump_close_sink(void) {
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->sink_close != NULL) {
        port->sink_close();
    }
    audiopump_ctx.to_sink = false;
    audiopump_ctx.csink_on = false;
}

static mp_obj_t audiopump_pull(size_t n_args, const mp_obj_t *args) {
    // The one global context, so drain() and park() mean the same thing
    // whether the loop is on this thread or the pump's.
    audiopump_ctx_t *ctx = &audiopump_ctx;
    audiopump_prepare(args[0], args[1], args[2],
        n_args > 4 ? args[4] : MP_OBJ_NULL, ctx, false);
    if (n_args > 3) {
        audiopump_open_sink(args[3]);
    }
    audiopump_run(ctx);
    audiopump_close_sink();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audiopump_pull_obj, 3, 5,
    audiopump_pull);

static mp_obj_t audiopump_reset_graph(mp_obj_t sample) {
    const audiosample_p_t *protocol = mp_proto_get_or_throw(
        MP_QSTR_protocol_audiosample, sample);
    protocol->reset_buffer(sample, false, 0);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_reset_graph_obj,
    audiopump_reset_graph);

// What the graph says it is, so the caller can open a sink that matches it
// without guessing. Every field is read straight out of audiosample_base_t.
static mp_obj_t audiopump_info(mp_obj_t sample) {
    (void)mp_proto_get_or_throw(MP_QSTR_protocol_audiosample, sample);
    audiosample_base_t *base = MP_OBJ_TO_PTR(sample);
    mp_obj_t items[6] = {
        mp_obj_new_int_from_uint(base->sample_rate),
        mp_obj_new_int_from_uint(base->channel_count),
        mp_obj_new_int_from_uint(base->bits_per_sample),
        mp_obj_new_int_from_uint(base->max_buffer_length),
        mp_obj_new_bool(base->samples_signed),
        mp_obj_new_bool(base->single_buffer),
    };
    return mp_obj_new_tuple(6, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_info_obj, audiopump_info);

// --- the pump thread ------------------------------------------------------
//
// There is no thread in this file. The driver makes one and calls this on it;
// what it is -- a FreeRTOS task pinned to the core the interpreter is not on,
// a _beginthreadex CRT thread, a pthread -- is the driver's business and the
// reasons it chose that are written down beside its own code.

static void audiopump_entry(void *arg) {
    audiopump_run((audiopump_ctx_t *)arg);
}

// --- teardown, and the thing that makes it happen on a soft reset ---------
//
// The board half found that a soft reset frees the graph out from under a
// running pump and nothing notices: MicroPython re-inits the GC over the same
// region, the FreeRTOS task is a C task and keeps pulling, and the audio goes
// on until something reuses the memory. A pump that survives the heap that
// owns its graph is worse than one that crashes.
//
// The esp32 port has no hook a user C module can register in its soft-reset
// path -- main.c's soft_reset_exit calls a fixed list of `_deinit()`s and
// there is no MICROPY_BOARD_END_SOFT_RESET on this port. But two lines above
// that list it calls `gc_sweep_all()`, which runs `__del__` on EVERY object
// that has one, reachable or not (py/gc.c:604, gc_sweep_run_finalisers).
// So the cheapest robust mechanism is an object with a finaliser: it is
// rooted here so an ordinary collection never touches it, and a soft reset
// finalises it anyway. No port patch.
//
// Finalisers run before gc_sweep_free_blocks, so the graph is still intact
// while this runs. The finalisers audiodsp has besides this one are
// audiomp3's and audiopump.Decode's. Decode's marks its own object deinitialised
// under the pump lock and stops its worker, which the graph's guard answers by
// no longer pulling from it; neither one frees another node.

// `release_guard` is true only when the finaliser itself is calling: the guard
// object is being swept, so the root must be dropped or it dangles into a heap
// that is about to be re-inited -- and `arm_guard` would then see a non-NULL
// slot and never make a live one, leaving the NEXT soft reset with nothing to
// finalise. An explicit shutdown() keeps it: the object is still alive and
// still rooted, and unrooting it there would leave it unreachable but not yet
// swept, so the next gc.collect() would finalise it and tear down whatever
// pump had been spawned in between. Two opposite failures, one flag.
static void audiopump_teardown(bool release_guard) {
    #if defined(AUDIOPUMP_HAS_DECODE)
    // First: the worker writes into Rings that live on the heap this
    // teardown is about to give up.
    audiopump_decode_shutdown();
    #endif
    audiopump_ctx.stop = true;
    AUDIOPUMP_STORE_REL(&audiopump_ctx.park_req, 0);
    if (audiopump_ctx.service_mode) {
        audiodsp_pump_lock_acquire();
        audiopump_tail_drop(&audiopump_ctx, false);
        audiodsp_pump_lock_release();
    }
    audiodsp_pump_set_active(false);
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (audiopump_live && !audiopump_ctx.service_mode) {
        if (port->thread_wake != NULL) {
            port->thread_wake();
        }
        if (port->thread_unblock_sink != NULL) {
            port->thread_unblock_sink();
        }
        // The loop checks `stop` at the block boundary and again between the
        // pull and the sink write, so the longest it can be away is one pull.
        // The driver's sleep, not mp_hal_delay_ms: this runs inside a
        // finaliser under the GC mutex, and mp_hal_delay_ms ends in
        // mp_handle_pending, which can raise.
        uint32_t waited_ms = 0;
        while (!audiopump_ctx.finished && waited_ms < 2000) {
            audiopump_wait_us(10000);
            waited_ms += 10;
        }
        if (port->thread_release != NULL) {
            port->thread_release();
        }
    }
    // Nothing to join in service mode: the loop only ever runs inside a
    // service() call, and this is not one. `stop` above means the next
    // service() leaves at once.
    audiopump_live = false;
    if (port->sink_close != NULL) {
        port->sink_close();
    }
    // Whatever the driver holds that the VM cannot free for it: the I2S
    // channel on a board, the pace timer on Windows.
    if (port->teardown != NULL) {
        port->teardown();
    }
    // Everything in here points into a heap that is about to be re-inited.
    memset(&audiopump_ctx, 0, sizeof(audiopump_ctx));
    MP_STATE_VM(audiopump_held)[0] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[1] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[2] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_CONVERT] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_FADE] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK] = MP_OBJ_NULL;
    // The queue and the tap go with everything else. A queue holds Notes and
    // samples out of a heap that is about to be re-inited, and holding it
    // past a soft reset would be the same bug as holding the graph.
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_EVENTS] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_TAP] = MP_OBJ_NULL;
    if (release_guard) {
        MP_STATE_VM(audiopump_held)[3] = MP_OBJ_NULL;
    }
}

typedef struct {
    mp_obj_base_t base;
} audiopump_guard_obj_t;

static mp_obj_t audiopump_guard_del(mp_obj_t self_in) {
    (void)self_in;
    audiopump_teardown(true);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_guard_del_obj, audiopump_guard_del);

static const mp_rom_map_elem_t audiopump_guard_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&audiopump_guard_del_obj) },
};
static MP_DEFINE_CONST_DICT(audiopump_guard_locals,
    audiopump_guard_locals_table);

MP_DEFINE_CONST_OBJ_TYPE(
    audiopump_guard_type,
    MP_QSTR_Guard,
    MP_TYPE_FLAG_NONE,
    locals_dict, &audiopump_guard_locals
    );

// Called by anything that takes ownership of hardware or a graph. Rooted, so
// a normal gc.collect() never finalises it; unrooted objects are finalised by
// gc_sweep_all() regardless, which is the whole point.
void audiopump_arm_guard(void) {
    if (MP_STATE_VM(audiopump_held)[3] == MP_OBJ_NULL) {
        MP_STATE_VM(audiopump_held)[3] = MP_OBJ_FROM_PTR(
            mp_obj_malloc_with_finaliser(audiopump_guard_obj_t,
                &audiopump_guard_type));
    }
}

static uint32_t audiopump_generation;

uint32_t audiopump_c_generation(void) {
    return audiopump_generation;
}

bool audiopump_c_spawned(void) {
    return audiopump_live;
}

bool audiopump_is_running(void) {
    return audiopump_live && !audiopump_ctx.finished && !AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.ended);
}

static mp_obj_t audiopump_running(void) {
    return mp_obj_new_bool(audiopump_is_running());
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_running_obj, audiopump_running);

// The explicit form of what the finaliser does. Safe to call twice.
static mp_obj_t audiopump_shutdown(void) {
    audiopump_teardown(false);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_shutdown_obj, audiopump_shutdown);

// A file-backed source cannot be pulled by a pump: it reads through the VFS
// from inside get_buffer, which re-enters the interpreter, and it raises
// there. audiodsp's WaveFile, MP3Decoder and VorbisDecoder refuse it from the inside --
// they publish AUDIODSP_PUMP_FAULT_UNPUMPABLE and go silent rather than
// crash -- but a graph that is nothing BUT a file is worth refusing at the
// door, with a sentence, instead of playing silence and leaving a number to
// be looked up.
//
// It used to catch the tail only, because a file source sits at the HEAD of a
// graph and the protocol had no "what is behind you" accessor to walk -- so a
// WaveFile behind a Mixer was found by the pump, as a fault and silence,
// rather than at the door. The protocol has `sources` now (audiodsp#112), so
// the whole graph is walked here instead.
//
// The walk stops at any node that does not implement `sources`, and reports
// clean for what it could not see. That is the honest direction: a node from
// outside this repository is not assumed to be hiding a file, and the file
// sources' own in-pull refusal is still underneath as the backstop it always
// was. What changes is that every graph audiodsp itself can build is now
// refused at the door with a sentence.
static const qstr audiopump_unpumpable_names[] = {
    MP_QSTR_WaveFile, MP_QSTR_MP3Decoder, MP_QSTR_VorbisDecoder,
};

static void audiopump_refuse_unpumpable(mp_obj_t sample) {
    mp_obj_t found = audiosample_find_type(sample,
        audiopump_unpumpable_names,
        MP_ARRAY_SIZE(audiopump_unpumpable_names));
    if (found != MP_OBJ_NULL) {
        mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT(
            "a file-backed source cannot be pumped; it reads through the VFS "
            "inside the pull. Fill a ring from the interpreter instead. "
            "(found a %q in the graph)"), mp_obj_get_type(found)->name);
    }
}

static int audiopump_launch(int core, int prio, int stack, bool psram);

// A level, 0.0 to 1.0 (None is 1.0), as the Q15 word the sink write uses.
static uint32_t audiopump_csink_gain_from(mp_obj_t level) {
    if (level == mp_const_none || level == MP_OBJ_NULL) {
        return 32768u;
    }
    const mp_float_t v = mp_obj_get_float(level);
    if (v >= (mp_float_t)1.0) {
        return 32768u;
    }
    return v <= (mp_float_t)0.0 ? 0u : (uint32_t)(v * (mp_float_t)32768.0);
}

// sink_gain(level): the level a C sink's audio goes out at, from the next
// piece written. It steps; a caller that wants a fade moves it in steps.
static mp_obj_t audiopump_sink_gain(mp_obj_t level) {
    AUDIOPUMP_STORE_REL(&audiopump_ctx.csink_gain,
        audiopump_csink_gain_from(level));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_sink_gain_obj, audiopump_sink_gain);

// The pump's FreeRTOS priority on ESP32 (other ports ignore it). It shares
// its core with the Bluetooth host, whose tasks run at 19 and 20; below them,
// an A2DP stream decoding beside a busy display left the pump short of the
// I2S rate (42.5k of 44.1k frames a second on an ESP32 with PSRAM), and the
// DMA ran dry. Each pull is short and then waits on the DMA, so ranking it
// above the host costs the host nothing it notices -- while it keeps up. A
// graph it can't render in time never waits, so the loop cedes the core
// after AUDIOPUMP_BUSY_US without a wait, and the host and the IPC task run.
#define AUDIOPUMP_TASK_PRIO 21

static mp_obj_t audiopump_spawn(size_t n_args, const mp_obj_t *pos_args,
    mp_map_t *kw_args) {
    enum { ARG_sample, ARG_blocks, ARG_status, ARG_sink, ARG_ring, ARG_core,
           ARG_prio, ARG_stack, ARG_psram, ARG_timeout_ms, ARG_pace, ARG_loop,
           ARG_sink_room, ARG_sink_gain, ARG_sink_capacity, ARG_sink_lead };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_sample,     MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_blocks,     MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_status,     MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_sink,       MP_ARG_OBJ,  { .u_obj = mp_const_none } },
        { MP_QSTR_ring,       MP_ARG_OBJ,  { .u_obj = mp_const_none } },
        { MP_QSTR_core,       MP_ARG_INT,  { .u_int = -1 } },
        { MP_QSTR_prio,       MP_ARG_INT,  { .u_int = AUDIOPUMP_TASK_PRIO } },
        { MP_QSTR_stack,      MP_ARG_INT,  { .u_int = 16384 } },
        { MP_QSTR_psram,      MP_ARG_BOOL, { .u_bool = false } },
        { MP_QSTR_timeout_ms, MP_ARG_INT,  { .u_int = 200 } },
        // unix only; see `paced` in the context struct.
        { MP_QSTR_pace,       MP_ARG_BOOL, { .u_bool = false } },
        // Rewind the tail rather than end when it says DONE -- what
        // audiobusio.I2SOut(...).play(sample, loop=True) means.
        { MP_QSTR_loop,       MP_ARG_BOOL, { .u_bool = false } },
        // For a C sink: the room it must have before a block is written.
        { MP_QSTR_sink_room,  MP_ARG_INT,  { .u_int = 0 } },
        // For a C sink: the level the audio goes to it at, 0.0 to 1.0.
        { MP_QSTR_sink_gain,  MP_ARG_OBJ,  { .u_obj = mp_const_none } },
        // For a C sink with a buffer of its own: its size in bytes, and the
        // bytes it must still hold for the pump to wait on a starved ring.
        { MP_QSTR_sink_capacity, MP_ARG_INT, { .u_int = 0 } },
        { MP_QSTR_sink_lead,  MP_ARG_INT,  { .u_int = 0 } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args, pos_args, kw_args, MP_ARRAY_SIZE(allowed),
        allowed, args);

    // One global pump, so a second spawn would silently orphan the first --
    // the task that is already pulling, and the graph behind it. Refuse, and
    // say what to call. shutdown() is the door out; it is also what the soft
    // reset finaliser calls.
    if (audiopump_live) {
        mp_raise_ValueError(MP_ERROR_TEXT(
            "a pump is already spawned; call audiopump.shutdown() first"));
    }

    audiopump_refuse_unpumpable(args[ARG_sample].u_obj);
    audiopump_arm_guard();
    audiopump_prepare(args[ARG_sample].u_obj, args[ARG_blocks].u_obj,
        args[ARG_status].u_obj, args[ARG_ring].u_obj, &audiopump_ctx,
        audiodsp_port()->thread_start == NULL);
    audiopump_ctx.sink_timeout_ms = (uint32_t)args[ARG_timeout_ms].u_int;
    // From here on audiodsp knows a pump exists, so the file-backed sources
    // refuse to be pulled and the funnel reports rather than raises. Set
    // BEFORE the thread is created, cleared after it has gone, both from this
    // thread -- so there is a happens-before at each end and no flag race.
    audiodsp_pump_lock_stats_reset();
    audiodsp_pump_set_active(true);

    audiopump_ctx.loop = args[ARG_loop].u_bool;
    audiopump_ctx.retarget_loop = -1;
    audiopump_open_sink(args[ARG_sink].u_obj);
    audiopump_ctx.csink_room = args[ARG_sink_room].u_int > 0
        ? (uint32_t)args[ARG_sink_room].u_int : 0;
    AUDIOPUMP_STORE_REL(&audiopump_ctx.csink_gain,
        audiopump_csink_gain_from(args[ARG_sink_gain].u_obj));
    if (audiopump_ctx.csink_on && args[ARG_sink_capacity].u_int > 0
        && args[ARG_sink_lead].u_int > 0) {
        audiopump_ctx.csink_cap = (uint32_t)args[ARG_sink_capacity].u_int;
        audiopump_ctx.csink_lead = (uint32_t)args[ARG_sink_lead].u_int;
    }
    audiopump_ctx.paced = args[ARG_pace].u_bool;

    return mp_obj_new_int(audiopump_launch(args[ARG_core].u_int,
        args[ARG_prio].u_int, args[ARG_stack].u_int, args[ARG_psram].u_bool));
}
static MP_DEFINE_CONST_FUN_OBJ_KW(audiopump_spawn_obj, 3, audiopump_spawn);

// Everything after the context is filled in: the one place the thread is
// started and the one place service mode is decided. Both spawn() and
// audiopump_c_spawn() end here, so a device binding cannot drift from the
// Python surface.
static int audiopump_launch(int core, int prio, int stack, bool psram) {
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->thread_start == NULL) {
        // The shape a port with no thread gets -- and, just as usefully, the
        // shape a build gets when its driver did NOT bind. spawn() adopts the
        // tail, publishes the first status words and returns. Not one block
        // has been pulled. The loop advances only when audiopump.service() is
        // called -- from the audiodev driver's timer in a browser, from a
        // probe's while loop here.
        //
        // -2, not -1: a caller that prints what spawn() returned should be
        // able to tell "no core affinity" from "no thread at all", and on a
        // build that should have had one that number is the symptom.
        // Under the lock, for a driver that renders from an interrupt: the
        // first render must find the loop begun.
        audiodsp_pump_lock_acquire();
        audiopump_ctx.service_mode = true;
        ++audiopump_generation;
        audiopump_live = true;
        audiopump_run_begin(&audiopump_ctx);
        audiodsp_pump_lock_release();
        return -2;
    }

    const audiodsp_port_thread_cfg_t cfg = {
        .core = core,
        .prio = prio,
        .stack = stack,
        .psram = psram,
    };
    int where = -1;
    if (!port->thread_start(audiopump_entry, &audiopump_ctx, &cfg, &where)) {
        audiodsp_pump_set_active(false);
        mp_raise_OSError(MP_ENOMEM);
    }
    ++audiopump_generation;
    audiopump_live = true;
    return where;
}

int audiopump_c_spawn(mp_obj_t sample, mp_obj_t status, uint64_t blocks,
    mp_obj_t sink, bool loop, bool pace, int core, uint32_t timeout_ms,
    const audiopump_convert_t *convert) {
    if (audiopump_live) {
        mp_raise_ValueError(MP_ERROR_TEXT(
            "a pump is already spawned; call audiopump.shutdown() first"));
    }
    audiopump_refuse_unpumpable(sample);
    audiopump_arm_guard();
    // Clamped, not promoted: audiopump_prepare reads this with
    // mp_obj_get_int, which is 31 bits on every 32-bit target we ship, and a
    // "play for ever" caller passing UINT64_MAX would get OverflowError
    // instead of audio. 2^30 blocks is 68 years at a 5.3 ms block.
    if (blocks > 0x3FFFFFFFULL) {
        blocks = 0x3FFFFFFFULL;
    }
    audiopump_prepare(sample, mp_obj_new_int((mp_int_t)blocks), status,
        MP_OBJ_NULL, &audiopump_ctx, false);
    audiopump_ctx.sink_timeout_ms = timeout_ms;
    // The conversion, if the caller asked for one. AFTER prepare(), which
    // memsets the context, and before the thread exists -- sizing the
    // scratch and taking its pointer are both interpreter-thread work.
    if (convert != NULL && convert->scratch != MP_OBJ_NULL
        && convert->scratch != mp_const_none) {
        mp_buffer_info_t scratch;
        mp_get_buffer_raise(convert->scratch, &scratch, MP_BUFFER_WRITE);
        const uint32_t in_frame = (uint32_t)convert->channels
            * (uint32_t)(convert->bits / 8);
        const uint32_t frames = in_frame
            ? audiopump_ctx.max_block_bytes / in_frame : 0;
        if (in_frame == 0 || frames == 0 || scratch.len < (size_t)frames * 4) {
            mp_raise_ValueError(MP_ERROR_TEXT(
                "convert scratch too small for one block"));
        }
        audiopump_ctx.conv = scratch.buf;
        audiopump_ctx.conv_len = (uint32_t)scratch.len;
        audiopump_ctx.conv_bits = convert->bits;
        audiopump_ctx.conv_channels = convert->channels;
        audiopump_ctx.conv_signed = convert->is_signed;
        // The clock counts what LEAVES, not what arrived: an 8-bit mono
        // frame is one byte on the way in and four on the way out, and
        // audiopump.now() names output frames. Same for the service loop's
        // idea of how much room one block needs.
        audiopump_ctx.frame_bytes = 4;
        audiopump_ctx.max_block_bytes = audiopump_output_block(&audiopump_ctx, MP_OBJ_TO_PTR(sample));
        MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_CONVERT] = convert->scratch;
    }
    audiodsp_pump_lock_stats_reset();
    audiodsp_pump_set_active(true);
    audiopump_ctx.loop = loop;
    audiopump_ctx.retarget_loop = -1;
    audiopump_open_sink(sink);
    audiopump_ctx.paced = pace;
    return audiopump_launch(core, AUDIOPUMP_TASK_PRIO, 16384, false);
}

bool audiopump_c_join_generation(uint32_t generation, uint32_t timeout_ms) {
    if (!audiopump_live || generation != audiopump_generation) {
        return true;
    }
    if (audiopump_ctx.service_mode) {
        // There is no thread to wait for and join() must not quietly become
        // the driver: a join that pulled the rest of the graph itself would
        // make every "the timer was late" measurement on this port a
        // measurement of join(). So it reports, and the caller keeps calling
        // service().
        if (!audiopump_ctx.finished) {
            return false;
        }
    } else {
        // Against the CLOCK, not against a count of how many sleeps were
        // asked for. mp_hal_delay_ms(2) is Sleep(2) on Windows and the
        // scheduler's tick there is 15.6 ms, so a hundred of them is a second
        // and a half: join(200) measured 1 166 547 us on that port and 200 156
        // on unix, off the same line of code. A caller who asked for 200 ms
        // and waited for 1.2 s has been given the wrong answer to the only
        // question join() answers.
        const uint64_t deadline = audiopump_now_us()
            + (uint64_t)timeout_ms * 1000ULL;
        while (!audiopump_ctx.finished && audiopump_now_us() < deadline) {
            mp_hal_delay_ms(2);
            // The wait can run callbacks or let another interpreter thread
            // join this pump and spawn its replacement.
            if (!audiopump_live || generation != audiopump_generation) {
                return true;
            }
        }
        if (!audiopump_ctx.finished) {
            return false;
        }
        // On a board the task is parked in vTaskSuspend by now and deleting
        // it from here is the supported direction; on a desktop this is the
        // pthread_join or the WaitForSingleObject. Either way it is the
        // driver's call and it happens after the loop has been seen to end.
        const audiodsp_port_ops_t *port = audiodsp_port();
        if (port->thread_release != NULL) {
            port->thread_release();
        }
    }
    audiopump_live = false;
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->sink_close != NULL) {
        port->sink_close();
    }
    audiopump_ctx.to_sink = false;
    audiopump_ctx.csink_on = false;
    audiodsp_pump_set_active(false);
    MP_STATE_VM(audiopump_held)[0] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[1] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[2] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_CONVERT] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_FADE] = MP_OBJ_NULL;
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK] = MP_OBJ_NULL;
    return true;
}

bool audiopump_c_join(uint32_t timeout_ms) {
    return audiopump_c_join_generation(audiopump_generation, timeout_ms);
}

static mp_obj_t audiopump_join(size_t n_args, const mp_obj_t *args) {
    const uint32_t timeout_ms = n_args > 0
        ? (uint32_t)mp_obj_get_int(args[0]) : 30000;
    return mp_obj_new_bool(audiopump_c_join(timeout_ms));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audiopump_join_obj, 0, 1,
    audiopump_join);

// Drop a held write before its source detaches the buffer. Reached through
// audiodsp_pump_drop_held(), which audiocore can call without linking this.
static void audiopump_drop_held_block(void *sample_ptr) {
    const mp_obj_t sample = MP_OBJ_FROM_PTR(sample_ptr);
    mp_obj_t *held = &MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_BLOCK];
    if (AUDIOPUMP_LOAD_ACQ(held) != sample) {
        return;
    }
    // A live retarget may already have replaced ctx.sample. Drop only this
    // block, leaving any pause in effect for the block boundary.
    AUDIOPUMP_STORE_REL(&audiopump_ctx.drop_sample, sample);
    audiodsp_pump_lock_release();
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->thread_wake != NULL) {
        port->thread_wake();
    }
    while (AUDIOPUMP_LOAD_ACQ(held) == sample) {
        audiopump_wait_us(1000);
    }
    audiodsp_pump_lock_acquire();
    if (AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.drop_sample) == sample) {
        AUDIOPUMP_STORE_REL(&audiopump_ctx.drop_sample, MP_OBJ_NULL);
    }
}

void audiopump_c_stop(void) {
    audiopump_ctx.stop = true;
    // The request word includes the fade mode; withdraw it as well.
    AUDIOPUMP_STORE_REL(&audiopump_ctx.park_req, 0);
    if (audiopump_ctx.service_mode) {
        audiodsp_pump_lock_acquire();
        audiopump_tail_drop(&audiopump_ctx, false);
        audiodsp_pump_lock_release();
    }
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->thread_wake != NULL) {
        port->thread_wake();
    }
}

static mp_obj_t audiopump_stop(void) {
    audiopump_c_stop();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_stop_obj, audiopump_stop);

uint64_t audiopump_c_status(unsigned index) {
    if (audiopump_ctx.status == NULL || index >= AUDIOPUMP_STATUS_WORDS) {
        return 0;
    }
    return audiopump_ctx.status[index];
}

bool audiopump_c_parked(void) {
    return audiopump_ctx.parked
        && !(audiopump_ctx.service_mode && audiopump_ctx.tail.pending);
}

#ifdef AUDIOPUMP_TEST
uint32_t audiopump_test_max_block(void);
uint32_t audiopump_test_max_block(void) {
    return audiopump_ctx.max_block_bytes;
}
#endif

bool audiopump_c_service_mode(void) {
    return audiopump_ctx.service_mode;
}

void audiopump_c_service(uint64_t budget) {
    if (!audiopump_ctx.service_mode || !audiopump_live
        || audiopump_ctx.finished) {
        return;
    }
    // A driver that renders from an interrupt calls this from it, where the
    // lock is nothing; a call from the interpreter (an output's stop()
    // finishing the loop) holds the interrupt off while it runs, so the two
    // never pull at once. Without render_kick the lock isn't taken, as before.
    const bool hold = audiodsp_port()->render_kick != NULL;
    if (hold) {
        audiodsp_pump_lock_acquire();
    }
    if (audiopump_run_blocks(&audiopump_ctx, budget ? budget : UINT64_MAX)
        == AUDIOPUMP_SERVICE_DONE) {
        audiopump_run_end(&audiopump_ctx);
    }
    if (hold) {
        audiodsp_pump_lock_release();
    }
}

// --- the park protocol ----------------------------------------------------
//
// park() returns True when the pump is sitting at a block boundary and will
// not touch the graph again until unpark(). Everything the handoff page
// calls a rewire goes between the two.

// The fade scratch, made the first time a fade is asked for: four kilobytes,
// or room for the largest block either tail can hand back once converted, up
// to sixteen. Never resized afterwards, so the pump never sees it move; a
// block bigger than it is still faded, a piece at a time, and a park holding
// one simply fades at once.
static void audiopump_fade_scratch(mp_obj_t next) {
    if (audiopump_ctx.fade != NULL) {
        return;
    }
    uint32_t want = audiopump_ctx.max_block_bytes;
    if (next != MP_OBJ_NULL) {
        const uint32_t more = (uint32_t)
            ((audiosample_base_t *)MP_OBJ_TO_PTR(next))->max_buffer_length;
        if (more > want) {
            want = more;
        }
    }
    if (audiopump_ctx.conv != NULL && audiopump_ctx.conv_len > want) {
        want = audiopump_ctx.conv_len;
    }
    if (want < 4096u) {
        want = 4096u;
    }
    if (want > 16384u) {
        want = 16384u;
    }
    uint8_t *scratch = m_new(uint8_t, want);
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_FADE] = MP_OBJ_FROM_PTR(scratch);
    audiodsp_pump_lock_acquire();
    audiopump_ctx.fade = scratch;
    audiopump_ctx.fade_len = want;
    audiodsp_pump_lock_release();
}

// A fading swap the pump has finished: its tail moves into the root the pump
// is pulling, and the old tail is let go. Run on the interpreter thread,
// from retarget() when it saw the swap happen and from every control call
// after one that did not wait long enough to.
static void audiopump_settle_swap(void) {
    if (audiopump_ctx.swap_done
        && MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT] != MP_OBJ_NULL) {
        MP_STATE_VM(audiopump_held)[0] =
            MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT];
        MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT] = MP_OBJ_NULL;
    }
}

static bool audiopump_c_park_fade(uint32_t timeout_us, bool fade, bool mid) {
    audiopump_settle_swap();
    if (!audiopump_live || audiopump_ctx.finished) {
        return true;
    }
    const uint32_t previous = AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.park_req);
    if (fade && (previous & AUDIOPUMP_PARK_MODE_MASK) == AUDIOPUMP_PARK_BOUNDARY
        && AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.park_ack) == previous) {
        // Keep the pause the caller owns. The next pull belongs to unpark(),
        // even if there is room for it in the ring and fade scratch.
        return true;
    }
    if (fade && !audiopump_ctx.service_mode) {
        audiopump_fade_scratch(MP_OBJ_NULL);
    }
    const uint32_t mode = fade ? AUDIOPUMP_PARK_FADE
        : mid ? AUDIOPUMP_PARK_IN_WRITE : AUDIOPUMP_PARK_BOUNDARY;
    audiopump_ctx.park_generation += AUDIOPUMP_PARK_GENERATION_STEP;
    const uint32_t request = audiopump_ctx.park_generation | mode;
    AUDIOPUMP_STORE_REL(&audiopump_ctx.park_req, request);
    // Wake it, because it may be asleep on a full output ring and nothing else
    // is going to drain that ring while this call is waiting for it to park.
    // Without this, park() on a back-pressured pump waits its whole timeout
    // and then reports failure -- which is every retarget and every teardown.
    {
        const audiodsp_port_ops_t *port = audiodsp_port();
        if (port->thread_wake != NULL) {
            port->thread_wake();
        }
    }
    if (audiopump_ctx.service_mode) {
        audiodsp_pump_lock_acquire();
        if (!mid) {
            audiopump_tail_drop(&audiopump_ctx, true);
        }
        audiodsp_pump_lock_release();
        // The next service() observes the request before writing the tail or
        // pulling. A pause can keep the tail because the graph stays as is.
        return true;
    }
    while (AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.park_ack) != request
           && !audiopump_ctx.finished && timeout_us != 0) {
        const uint32_t delay = timeout_us < 20 ? timeout_us : 20;
        mp_hal_delay_us(delay);
        timeout_us -= delay;
    }
    if (AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.park_ack) == request
        || audiopump_ctx.finished) {
        return true;
    }
    // Withdraw this request. A caller that already paused the pump still
    // owns that pause if it cannot reach the block boundary in time.
    AUDIOPUMP_STORE_REL(&audiopump_ctx.park_req, previous);
    {
        const audiodsp_port_ops_t *port = audiodsp_port();
        if (port->thread_wake != NULL) {
            port->thread_wake();
        }
    }
    return false;
}

bool audiopump_c_park(uint32_t timeout_us) {
    return audiopump_c_park_fade(timeout_us, false, false);
}

// A park that may land inside a block being written, for a caller that leaves
// the graph alone until unpark(): a pause. The rest of the block goes out
// after unpark(), so a resume carries on from where it stopped.
bool audiopump_c_park_in_write(uint32_t timeout_us) {
    return audiopump_c_park_fade(timeout_us, false, true);
}

// park(timeout_us=100000, *, fade=False). With fade=True it is a park with a
// deadline: see audiopump_hold(). It returns once the pump is parked, which
// with a fade is one block later, because the pump pulls the block it holds
// first. An acknowledged boundary park stays in place until unpark().
static mp_obj_t audiopump_park(size_t n_args, const mp_obj_t *pos_args,
    mp_map_t *kw_args) {
    enum { ARG_timeout_us, ARG_fade };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_timeout_us, MP_ARG_INT, { .u_int = 100000 } },
        { MP_QSTR_fade, MP_ARG_BOOL | MP_ARG_KW_ONLY, { .u_bool = false } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args, pos_args, kw_args, MP_ARRAY_SIZE(allowed),
        allowed, args);
    return mp_obj_new_bool(audiopump_c_park_fade(
        (uint32_t)args[ARG_timeout_us].u_int, args[ARG_fade].u_bool, false));
}
static MP_DEFINE_CONST_FUN_OBJ_KW(audiopump_park_obj, 0, audiopump_park);

// --- the port with no thread ----------------------------------------------
//
// The same loop, entered from the interpreter. `max_blocks` caps how many
// blocks one call produces; 0 means "as many as the output ring has room
// for", which is the natural budget because the ring is what paces the pump
// here.
//
// Returns ONE small int, `blocks << 2 | why`, and the packing is not
// premature cleverness: on this port service() IS the pull's entry point, so
// micropython.heap_lock() around it has to hold, and a two-element tuple is
// an allocation per call. A small int is not. Unpack it with
// `why = r & 3; blocks = r >> 2`.
//
// On a threaded port it is a no-op that returns MORE with no blocks: the
// thread is already doing this, and a driver written against the wasm shape
// should not have to know which port it is on.
static mp_obj_t audiopump_service(size_t n_args, const mp_obj_t *args) {
    uint64_t budget = n_args > 0 ? (uint64_t)mp_obj_get_int(args[0]) : 0;
    if (budget == 0) {
        budget = UINT64_MAX;
    }
    int why = AUDIOPUMP_SERVICE_MORE;
    uint64_t before = audiopump_ctx.acc_blocks;
    void (*kick)(void) = audiodsp_port()->render_kick;
    if (kick != NULL) {
        // The driver renders from an interrupt: running the pump here as
        // well would be two pumps at once. Ask it to render, and report no
        // blocks, as a threaded port does.
        if (audiopump_live && !audiopump_ctx.finished) {
            kick();
        } else {
            why = AUDIOPUMP_SERVICE_DONE;
        }
    } else if (audiopump_ctx.service_mode) {
        if (audiopump_live && !audiopump_ctx.finished) {
            why = audiopump_run_blocks(&audiopump_ctx, budget);
            if (why == AUDIOPUMP_SERVICE_DONE) {
                audiopump_run_end(&audiopump_ctx);
            }
        } else {
            why = AUDIOPUMP_SERVICE_DONE;
            before = audiopump_ctx.acc_blocks;
        }
    }
    const mp_uint_t done = (mp_uint_t)(audiopump_ctx.acc_blocks - before);
    return MP_OBJ_NEW_SMALL_INT((done << AUDIOPUMP_SERVICE_SHIFT) | why);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audiopump_service_obj, 0, 1,
    audiopump_service);

// True where spawn() puts the loop on a thread of its own. False on wasm,
// where audiopump.service() is the driver -- and false on any build whose
// driver did not bind, which is the point: one question, asked once, rather
// than every caller sniffing for i2s_start or sys.platform.
static mp_obj_t audiopump_threaded(void) {
    return mp_obj_new_bool(audiodsp_port_threaded());
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_threaded_obj, audiopump_threaded);

// True where a full output ring makes the pump WAIT rather than drop the
// block. The question a desktop driver has to ask before it decides whether to
// park the pump between ticks: with back-pressure the ring is the pace and
// parking is pure cost, and without it a free-running pump loses audio.
//
// True on a threaded port whose driver has a wait a wake can end, and true in
// service mode, where the loop hands the thread back on a full ring and the
// caller's next service() is the wake. False only on a threaded build with no
// park_spin -- which is a driver that is not finished, and now says so.
static mp_obj_t audiopump_backpressure(void) {
    const audiodsp_port_ops_t *port = audiodsp_port();
    return mp_obj_new_bool(port->thread_start == NULL
        || port->park_spin != NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_backpressure_obj,
    audiopump_backpressure);

// WHICH driver bound: "esp32", "pthread", "win32" or "none". The one line that
// makes the split checkable from Python -- a build that should have a thread
// and says "none" has a link-order problem, not a mystery.
static mp_obj_t audiopump_driver(void) {
    return mp_obj_new_str_from_cstr(audiodsp_port_name());
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_driver_obj, audiopump_driver);

// A spawned pump that has reached its pull limit or decided to stop
// cannot play a replacement.
static bool audiopump_pump_over(void) {
    return audiopump_live && (AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.ended)
        || AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.pulls_exhausted) || audiopump_ctx.finished);
}

static MP_NORETURN void audiopump_raise_over(void) {
    mp_raise_msg(&mp_type_RuntimeError,
        MP_ERROR_TEXT("the pump has stopped; spawn it again"));
}

// Point the pump at a different tail. The handoff page's registry entry, cut
// down to the one thing the spike needs: a helper that swaps the effect class
// parks, builds the new graph, retargets, unparks. The protocol lookup and
// the deinit check happen here, on the interpreter thread, exactly as they do
// in spawn() -- both of them raise, and the pump thread has nothing to raise
// from.
void audiopump_c_retarget(mp_obj_t sample, int loop) {
    // No park. Everything that can raise or allocate happens first, on this
    // thread: the protocol lookup, the deinit check, the refusal. Then the
    // lock, then three stores, then the unlock -- and the pump either sees
    // the whole new tail or the whole old one.
    //
    // This is the handoff page's registry entry. The pump holds the entry,
    // not the tail object, so a Component that replaces its own `.output`
    // (Phaser._install_cascade does, on every macro-5 move) can say so
    // without the pump ever pulling the orphan it left behind.
    audiopump_refuse_unpumpable(sample);
    const audiosample_p_t *protocol = mp_proto_get_or_throw(
        MP_QSTR_protocol_audiosample, sample);
    audiosample_check_for_deinit(MP_OBJ_TO_PTR(sample));
    audiopump_settle_swap();
    audiodsp_pump_lock_acquire();
    if (audiopump_pump_over()) {
        audiodsp_pump_lock_release();
        audiopump_raise_over();
    }
    if (audiopump_ctx.service_mode
        && audiopump_block_exceeds_ring(&audiopump_ctx, MP_OBJ_TO_PTR(sample))) {
        audiodsp_pump_lock_release();
        audiopump_raise_ring_capacity();
    }
    MP_STATE_VM(audiopump_held)[0] = sample;
    // A plain retarget overrides a fading one still waiting for its block:
    // the latest call is the tail that plays.
    audiopump_cancel_swap_locked(&audiopump_ctx);
    if (audiopump_ctx.service_mode) {
        audiopump_tail_drop(&audiopump_ctx, false);
    }
    audiopump_ctx.protocol = protocol;
    audiopump_ctx.sample = sample;
    // The loop flag belongs to the tail, not to the pump's whole lifetime.
    // It is set at spawn and it used to STAY set, which is wrong the moment
    // the tail is swapped: a root Mixer replaced by the one client still
    // sounding is a tail whose loop is that client's, and a looping client
    // left alone on a live pump was stopping at the end of its first lap
    // because the flag was still the one the FIRST tail was spawned with.
    // -1 leaves it alone, for a caller that is only swapping the graph.
    audiopump_ctx.retarget_loop = loop;
    // The type word is re-read by the loop, inside the same lock, so the
    // soft-reset guard cannot see a half-updated pair.
    AUDIOPUMP_STORE_REL(&audiopump_ctx.retarget_req, true);
    audiodsp_pump_lock_release();
}

// retarget(tail, fade=True): the current tail's next block goes out faded
// to silence, the swap follows it, and the new tail's first block fades in.
// Two different graphs cannot be joined without a seam, and a new graph's
// first block is often its slowest -- a freshly built rack's is -- so the seam
// is a dip of one block each way rather than a cut that clicks. Returns True
// once the pump has stopped pulling the old tail, so it can be released;
// False if it gave up waiting (the pump is parked, or did not get there in
// `timeout_us`). The swap waits for the next block and is cancelled if
// the pump ends first. Once the last pull has used the limit, raise.
static bool audiopump_c_retarget_fade(mp_obj_t sample, int loop,
    uint32_t timeout_us) {
    audiopump_settle_swap();
    if (!audiopump_live || audiopump_ctx.finished) {
        audiopump_c_retarget(sample, loop);
        return true;
    }
    audiopump_refuse_unpumpable(sample);
    const audiosample_p_t *protocol = mp_proto_get_or_throw(
        MP_QSTR_protocol_audiosample, sample);
    audiosample_check_for_deinit(MP_OBJ_TO_PTR(sample));
    if (audiopump_pump_over()) {
        audiopump_raise_over();
    }
    audiopump_fade_scratch(sample);
    audiodsp_pump_lock_acquire();
    if (audiopump_pump_over()) {
        audiodsp_pump_lock_release();
        audiopump_raise_over();
    }
    if (audiopump_ctx.service_mode
        && audiopump_block_exceeds_ring(&audiopump_ctx, MP_OBJ_TO_PTR(sample))) {
        audiodsp_pump_lock_release();
        audiopump_raise_ring_capacity();
    }
    MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_NEXT] = sample;
    audiopump_ctx.swap_sample = sample;
    audiopump_ctx.swap_protocol = protocol;
    audiopump_ctx.swap_loop = loop;
    audiopump_ctx.swap_done = false;
    audiopump_ctx.swap_req = true;
    audiodsp_pump_lock_release();
    if (audiopump_ctx.service_mode) {
        // The swap happens inside the next service() call; there is nothing
        // to wait for on the only thread there is.
        return false;
    }
    // Not while the pump is asleep on a full ring, either: the interpreter
    // is the one that drains it, so waiting here would only wait out the
    // timeout. The swap happens on the first block after the next drain.
    uint32_t waited = 0;
    while (!audiopump_ctx.swap_done && !AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.ended)
           && !audiopump_ctx.finished
           && !AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.park_req) && !audiopump_ctx.ring_wait
           && waited < timeout_us) {
        mp_hal_delay_us(20);
        waited += 20;
    }
    audiopump_settle_swap();
    // A replacement that was adopted may itself have played out by now.
    if (AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.ended) && !audiopump_ctx.swap_done) {
        audiopump_raise_over();
    }
    return audiopump_ctx.swap_done;
}

static mp_obj_t audiopump_retarget(size_t n_args, const mp_obj_t *pos_args,
    mp_map_t *kw_args) {
    enum { ARG_sample, ARG_loop, ARG_fade, ARG_timeout_us };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_sample, MP_ARG_REQUIRED | MP_ARG_OBJ,
          { .u_obj = MP_OBJ_NULL } },
        // None -- the default -- leaves the flag as spawn() set it, which is
        // what every caller before this argument existed wanted.
        { MP_QSTR_loop,   MP_ARG_OBJ | MP_ARG_KW_ONLY,
          { .u_obj = mp_const_none } },
        { MP_QSTR_fade,   MP_ARG_BOOL | MP_ARG_KW_ONLY, { .u_bool = false } },
        { MP_QSTR_timeout_us, MP_ARG_INT | MP_ARG_KW_ONLY,
          { .u_int = 100000 } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args, pos_args, kw_args, MP_ARRAY_SIZE(allowed),
        allowed, args);
    const int loop = args[ARG_loop].u_obj == mp_const_none
        ? -1 : (mp_obj_is_true(args[ARG_loop].u_obj) ? 1 : 0);
    if (args[ARG_fade].u_bool) {
        return mp_obj_new_bool(audiopump_c_retarget_fade(
            args[ARG_sample].u_obj, loop,
            (uint32_t)args[ARG_timeout_us].u_int));
    }
    audiopump_c_retarget(args[ARG_sample].u_obj, loop);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(audiopump_retarget_obj, 1,
    audiopump_retarget);

void audiopump_c_unpark(void) {
    AUDIOPUMP_STORE_REL(&audiopump_ctx.park_req, 0);
    const audiodsp_port_ops_t *port = audiodsp_port();
    if (port->thread_wake != NULL) {
        port->thread_wake();
    }
}

static mp_obj_t audiopump_unpark(void) {
    audiopump_c_unpark();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_unpark_obj, audiopump_unpark);

// --- the ring's consumer --------------------------------------------------

static mp_obj_t audiopump_drain(mp_obj_t out_in) {
    mp_buffer_info_t out;
    mp_get_buffer_raise(out_in, &out, MP_BUFFER_WRITE);
    audiopump_ctx_t *ctx = &audiopump_ctx;
    if (ctx->ring == NULL) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    uint32_t available = AUDIOPUMP_LOAD_ACQ(&ctx->ring_w) - ctx->ring_r;
    uint32_t take = (uint32_t)(available > out.len ? out.len : available);
    if (take == 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    uint32_t at = ctx->ring_rpos;
    uint32_t first = ctx->ring_len - at;
    if (first > take) {
        first = take;
    }
    memcpy(out.buf, ctx->ring + at, first);
    if (take > first) {
        memcpy((uint8_t *)out.buf + first, ctx->ring, take - first);
    }
    uint64_t digest = ctx->drain_digest ? ctx->drain_digest : FNV_OFFSET;
    const uint8_t *bytes = out.buf;
    for (uint32_t i = 0; i < take; i++) {
        digest ^= bytes[i];
        digest *= FNV_PRIME;
    }
    ctx->drain_digest = digest;
    ctx->ring_rpos = (at + take) % ctx->ring_len;
    ctx->ring_r_total += take;
    // Release: the bytes are out before the space is given back, so the pump
    // cannot land on top of them.
    AUDIOPUMP_STORE_REL(&ctx->ring_r, ctx->ring_r + take);
    ctx->status[STATUS_RING_R] = ctx->ring_r_total;
    ctx->status[STATUS_DRAIN_DIGEST] = digest;
    // And this is the other half of the back-pressure: the pump is asleep
    // because this ring was full, and the space has just been given back.
    // AFTER the release store, so the pump cannot wake, look, and find the
    // room still missing. Guarded on the flag rather than done unconditionally
    // because a drain runs every tick and a wake is a syscall.
    if (ctx->ring_wait) {
        const audiodsp_port_ops_t *port = audiodsp_port();
        if (port->thread_wake != NULL) {
            port->thread_wake();
        }
    }
    return mp_obj_new_int_from_uint(take);
}
static MP_DEFINE_CONST_FUN_OBJ_1(audiopump_drain_obj, audiopump_drain);

// --- the clock, the queue and the tap -------------------------------------

// Frames the pump has PULLED since spawn(). Not frames heard: what is
// audible is this minus whatever the sink is holding -- the ring depth on a
// board, which the board half measured at 0.85-3.5 ms. Schedule against this
// one, because it is the number the pump compares your event's frame against;
// subtract the depth only when you are asking what a listener has heard.
//
// Wraps at 2^32 frames, 24.9 hours at 48 kHz. Nothing has to be done about
// that in Python: `now() + n` is an ordinary int and `at()` masks it.
static mp_obj_t audiopump_now(void) {
    return mp_obj_new_int_from_uint(
        AUDIOPUMP_LOAD_ACQ(&audiopump_ctx.frames));
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_now_obj, audiopump_now);

// Attach or detach, and report. One pointer either way, so the lock is held
// for a store -- but it IS held, because a pump reading the pointer half-way
// through is the whole class of bug this spike is about.
static mp_obj_t audiopump_set_events(size_t n_args, const mp_obj_t *args) {
    if (n_args > 0) {
        mp_obj_t q = args[0];
        if (q != mp_const_none && !mp_obj_is_type(q, &audiopump_events_type)) {
            mp_raise_TypeError(MP_ERROR_TEXT("expected an Events queue"));
        }
        if (q == mp_const_none) {
            // Detach: the pump lets go first, then the root does.
            audiodsp_pump_lock_acquire();
            audiopump_ctx.events = MP_OBJ_NULL;
            audiodsp_pump_lock_release();
            MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_EVENTS] = MP_OBJ_NULL;
        } else {
            // Attach: the root takes hold first, so the queue is reachable
            // before the pump can reach it.
            audiopump_arm_guard();
            MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_EVENTS] = q;
            audiodsp_pump_lock_acquire();
            audiopump_ctx.events = q;
            audiodsp_pump_lock_release();
        }
    }
    mp_obj_t held = MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_EVENTS];
    return held == MP_OBJ_NULL ? mp_const_none : held;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audiopump_set_events_obj, 0, 1,
    audiopump_set_events);

static mp_obj_t audiopump_set_tap(size_t n_args, const mp_obj_t *args) {
    if (n_args > 0) {
        mp_obj_t t = args[0];
        if (t != mp_const_none && !mp_obj_is_type(t, &audiopump_tap_type)) {
            mp_raise_TypeError(MP_ERROR_TEXT("expected a Tap"));
        }
        if (t == mp_const_none) {
            audiodsp_pump_lock_acquire();
            audiopump_ctx.tap = MP_OBJ_NULL;
            audiodsp_pump_lock_release();
            MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_TAP] = MP_OBJ_NULL;
        } else {
            audiopump_arm_guard();
            MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_TAP] = t;
            audiodsp_pump_lock_acquire();
            audiopump_ctx.tap = t;
            audiodsp_pump_lock_release();
        }
    }
    mp_obj_t held = MP_STATE_VM(audiopump_held)[AUDIOPUMP_HELD_TAP];
    return held == MP_OBJ_NULL ? mp_const_none : held;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(audiopump_set_tap_obj, 0, 1,
    audiopump_set_tap);


// --- what the lock cost, and why a pull gave up ---------------------------
//
// The status block carries these too, but a storm wants them without a pump
// running and wants to zero them between rounds.

static mp_obj_t audiopump_lock_stats(void) {
    const audiodsp_pump_lock_stats_t *s = audiodsp_pump_lock_stats();
    mp_obj_t items[7] = {
        mp_obj_new_int_from_ull(s->pump_takes),
        mp_obj_new_int_from_ull(s->pump_wait_us),
        mp_obj_new_int_from_ull(s->pump_wait_us_max),
        mp_obj_new_int_from_ull(s->ctrl_takes),
        mp_obj_new_int_from_ull(s->ctrl_wait_us),
        mp_obj_new_int_from_ull(s->ctrl_wait_us_max),
        mp_obj_new_int_from_ull(s->ctrl_held_us_max),
    };
    return mp_obj_new_tuple(7, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_lock_stats_obj,
    audiopump_lock_stats);

static mp_obj_t audiopump_lock_reset(void) {
    audiodsp_pump_lock_stats_reset();
    audiodsp_pump_fault_clear();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_lock_reset_obj,
    audiopump_lock_reset);

// What the fade has done since spawn(): (fades, clean holds, silence bytes).
// A fade is a block that went out faded -- a fading swap, or a park that ran
// past its deadline; a clean hold is a park(fade=True) that ended in time and
// was never heard; silence is what a held park fed the speaker while it
// lasted.
static mp_obj_t audiopump_fades(void) {
    audiopump_settle_swap();
    mp_obj_t items[3] = {
        mp_obj_new_int_from_uint(audiopump_ctx.fades),
        mp_obj_new_int_from_uint(audiopump_ctx.clean_holds),
        mp_obj_new_int_from_ull(audiopump_ctx.silence_bytes),
    };
    return mp_obj_new_tuple(3, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_fades_obj, audiopump_fades);

static mp_obj_t audiopump_fault(void) {
    return mp_obj_new_int_from_uint(audiodsp_pump_fault_get());
}
static MP_DEFINE_CONST_FUN_OBJ_0(audiopump_fault_obj, audiopump_fault);

static const mp_rom_map_elem_t audiopump_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_lock_stats), MP_ROM_PTR(&audiopump_lock_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_lock_reset), MP_ROM_PTR(&audiopump_lock_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_fault), MP_ROM_PTR(&audiopump_fault_obj) },
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_audiopump) },
    AUDIODSP_BUILD_GLOBALS,
    { MP_ROM_QSTR(MP_QSTR_pull), MP_ROM_PTR(&audiopump_pull_obj) },
    { MP_ROM_QSTR(MP_QSTR_spawn), MP_ROM_PTR(&audiopump_spawn_obj) },
    { MP_ROM_QSTR(MP_QSTR_join), MP_ROM_PTR(&audiopump_join_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&audiopump_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_park), MP_ROM_PTR(&audiopump_park_obj) },
    { MP_ROM_QSTR(MP_QSTR_unpark), MP_ROM_PTR(&audiopump_unpark_obj) },
    { MP_ROM_QSTR(MP_QSTR_retarget), MP_ROM_PTR(&audiopump_retarget_obj) },
    { MP_ROM_QSTR(MP_QSTR_drain), MP_ROM_PTR(&audiopump_drain_obj) },
    { MP_ROM_QSTR(MP_QSTR_reset), MP_ROM_PTR(&audiopump_reset_graph_obj) },
    { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&audiopump_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_running), MP_ROM_PTR(&audiopump_running_obj) },
    { MP_ROM_QSTR(MP_QSTR_shutdown), MP_ROM_PTR(&audiopump_shutdown_obj) },
    // The port with no thread, and the one question that tells a driver
    // whether it has to call service() itself. Both exist on every port.
    { MP_ROM_QSTR(MP_QSTR_service), MP_ROM_PTR(&audiopump_service_obj) },
    { MP_ROM_QSTR(MP_QSTR_threaded), MP_ROM_PTR(&audiopump_threaded_obj) },
    { MP_ROM_QSTR(MP_QSTR_backpressure),
      MP_ROM_PTR(&audiopump_backpressure_obj) },
    { MP_ROM_QSTR(MP_QSTR_SERVICE_MORE), MP_ROM_INT(AUDIOPUMP_SERVICE_MORE) },
    { MP_ROM_QSTR(MP_QSTR_SERVICE_FULL), MP_ROM_INT(AUDIOPUMP_SERVICE_FULL) },
    { MP_ROM_QSTR(MP_QSTR_SERVICE_PARKED),
      MP_ROM_INT(AUDIOPUMP_SERVICE_PARKED) },
    { MP_ROM_QSTR(MP_QSTR_SERVICE_DONE), MP_ROM_INT(AUDIOPUMP_SERVICE_DONE) },
    { MP_ROM_QSTR(MP_QSTR_SERVICE_MASK), MP_ROM_INT(AUDIOPUMP_SERVICE_MASK) },
    { MP_ROM_QSTR(MP_QSTR_SERVICE_SHIFT),
      MP_ROM_INT(AUDIOPUMP_SERVICE_SHIFT) },
    // Which driver bound, and whether it gave us a thread. The hardware that
    // answers to it -- i2s_start, i2s_stop, i2s_dma_bytes, Input, rt_probe --
    // is NOT here any more: it belongs to the driver and it ships in the
    // driver's own module, `_audioif`.
    { MP_ROM_QSTR(MP_QSTR_driver), MP_ROM_PTR(&audiopump_driver_obj) },
    // The push side. Every port, not just esp32: the ring is RAM and a
    // memcpy, so the unix build is where its correctness is settled.
    { MP_ROM_QSTR(MP_QSTR_Ring), MP_ROM_PTR(&audiopump_ring_type) },
    #if defined(AUDIOPUMP_HAS_DECODE)
    { MP_ROM_QSTR(MP_QSTR_Decode), MP_ROM_PTR(&audiopump_decode_type) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_DriftResampler), MP_ROM_PTR(&audiopump_drift_type) },
    // Sequenced music, and the way out to a meter. Same reasoning: RAM,
    // arithmetic and a memcpy, so the unix build settles both.
    { MP_ROM_QSTR(MP_QSTR_Events), MP_ROM_PTR(&audiopump_events_type) },
    { MP_ROM_QSTR(MP_QSTR_Tap), MP_ROM_PTR(&audiopump_tap_type) },
    { MP_ROM_QSTR(MP_QSTR_now), MP_ROM_PTR(&audiopump_now_obj) },
    { MP_ROM_QSTR(MP_QSTR_events), MP_ROM_PTR(&audiopump_set_events_obj) },
    { MP_ROM_QSTR(MP_QSTR_tap), MP_ROM_PTR(&audiopump_set_tap_obj) },
    // The closed set, as module constants rather than strings: an op is
    // compared on the pump thread and a qstr lookup there is a runtime call.
    { MP_ROM_QSTR(MP_QSTR_PRESS), MP_ROM_INT(AUDIOPUMP_OP_PRESS) },
    { MP_ROM_QSTR(MP_QSTR_RELEASE), MP_ROM_INT(AUDIOPUMP_OP_RELEASE) },
    { MP_ROM_QSTR(MP_QSTR_RELEASE_ALL), MP_ROM_INT(AUDIOPUMP_OP_RELEASE_ALL) },
    { MP_ROM_QSTR(MP_QSTR_PLAY), MP_ROM_INT(AUDIOPUMP_OP_PLAY) },
    { MP_ROM_QSTR(MP_QSTR_STOP), MP_ROM_INT(AUDIOPUMP_OP_STOP) },
    { MP_ROM_QSTR(MP_QSTR_LEVEL), MP_ROM_INT(AUDIOPUMP_OP_LEVEL) },
    { MP_ROM_QSTR(MP_QSTR_STRIKE), MP_ROM_INT(AUDIOPUMP_OP_STRIKE) },
    { MP_ROM_QSTR(MP_QSTR_CHOKE), MP_ROM_INT(AUDIOPUMP_OP_CHOKE) },
    { MP_ROM_QSTR(MP_QSTR_fades), MP_ROM_PTR(&audiopump_fades_obj) },
    { MP_ROM_QSTR(MP_QSTR_STATUS_BYTES),
      MP_ROM_INT(AUDIOPUMP_STATUS_BYTES) },
    { MP_ROM_QSTR(MP_QSTR_STATUS_WORDS),
      MP_ROM_INT(AUDIOPUMP_STATUS_WORDS) },
    // spawn(sink=<bytes>) takes a published C sink in this build.
    { MP_ROM_QSTR(MP_QSTR_C_SINK), MP_ROM_TRUE },
    // spawn(sink_capacity=, sink_lead=): the pump waits on a starved ring
    // while such a sink still holds its lead.
    { MP_ROM_QSTR(MP_QSTR_SINK_LEAD), MP_ROM_TRUE },
    { MP_ROM_QSTR(MP_QSTR_sink_gain), MP_ROM_PTR(&audiopump_sink_gain_obj) },
};
static MP_DEFINE_CONST_DICT(audiopump_globals, audiopump_globals_table);

const mp_obj_module_t audiopump_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&audiopump_globals,
};
MP_REGISTER_MODULE(MP_QSTR_audiopump, audiopump_module);
