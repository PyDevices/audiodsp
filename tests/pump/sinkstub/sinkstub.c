// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// `_pumpsink`: a driver whose sink takes at most `step` bytes a write, the
// way a board whose pump runs in service mode takes what fits in its DMA ring
// and returns. A probe arms it with a buffer, opens it with
// audiopump.spawn(..., sink="stub"), and reads back exactly what the sink was
// given, in order. With `lie`, the sink says it took the whole block while
// keeping only `step` bytes of it: a tail lost the way an engine that drops
// short writes loses it, so a probe can show that it notices.
//
// c_sink() hands out the same capture as a published C sink
// (audiopump/pcm_c_sink.h), the way a USB speaker's stream is handed to
// audiopump.spawn(sink=<bytes>): `step` bytes a write, nothing at all for the
// first `refuse` writes or for ever, and closed once it has kept `close_at`
// bytes.
//
// Ending(sample) wraps a sample so that it ends with no final block, as
// audiopump.Decode does at the end of a file.
//
// By default the probe drives the pump with audiopump.service(). The
// threaded probe opts into a blocking sink clocked at 24 kHz, mono, 16-bit.
// hold_end(True) then keeps the pump thread on its way out, after its loop
// has ended and before it reports finished, so a probe can call retarget()
// in that window.
//
// It also fills the hot-memory pair, with the C library's calloc and free and
// a count of each, so the MP3 decoder's buffers come through here on this
// binary and a probe can see them all come back (pump_probe.py, `hotmem`).

#include <pthread.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "py/obj.h"
#include "py/runtime.h"

#include "audiocore/__init__.h"
#include "shared/audiodsp_port.h"
#include "shared/audiodsp_pump_lock.h"
#include "audiopump/audiopump.h"
#include "audiopump/pcm_c_sink.h"

#ifdef AUDIODSP_VORBIS_FRAMING_TEST
#include "shared/audiodsp_tremor_names.h"
#include "../../../third_party/tremor/ogg.h"

static _Thread_local bool on_worker;
static int fail_site;
static unsigned fail_skip;
static bool fail_worker;
static unsigned fail_hits;
static unsigned live_blocks;

bool audiodsp_test_framing_fail(int site);
bool audiodsp_test_framing_fail(int site) {
    if (__atomic_load_n(&fail_site, __ATOMIC_ACQUIRE) != site || fail_worker != on_worker) {
        return false;
    }
    if (fail_skip != 0) {
        fail_skip--;
        return false;
    }
    __atomic_add_fetch(&fail_hits, 1, __ATOMIC_RELAXED);
    __atomic_store_n(&fail_site, 0, __ATOMIC_RELEASE);
    return true;
}

static void *pumpsink_mem_alloc(size_t size) {
    void *ptr = malloc(size);
    if (ptr != NULL) {
        __atomic_add_fetch(&live_blocks, 1, __ATOMIC_RELAXED);
    }
    return ptr;
}

static void *pumpsink_mem_realloc(void *ptr, size_t size) {
    return ptr != NULL ? realloc(ptr, size) : pumpsink_mem_alloc(size);
}

static void pumpsink_mem_free(void *ptr) {
    if (ptr != NULL) {
        __atomic_sub_fetch(&live_blocks, 1, __ATOMIC_RELAXED);
    }
    free(ptr);
}

// Arm before opening or reading a decoder, then fail one call at the site.
static mp_obj_t pumpsink_framing_fail(mp_obj_t site, mp_obj_t skip, mp_obj_t worker) {
    fail_worker = mp_obj_is_true(worker);
    fail_skip = (unsigned)mp_obj_get_int(skip);
    __atomic_store_n(&fail_hits, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&fail_site, mp_obj_get_int(site), __ATOMIC_RELEASE);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(pumpsink_framing_fail_obj, pumpsink_framing_fail);

static mp_obj_t pumpsink_framing_stats(void) {
    mp_obj_t items[2] = {
        mp_obj_new_int_from_uint(__atomic_load_n(&fail_hits, __ATOMIC_RELAXED)),
        mp_obj_new_int_from_uint(__atomic_load_n(&live_blocks, __ATOMIC_RELAXED)),
    };
    return mp_obj_new_tuple(2, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_framing_stats_obj, pumpsink_framing_stats);

// Vorbisfile always requests the same chunk size. Request two sizes here
// to exercise both growing a current buffer and growing a recycled one.
static mp_obj_t pumpsink_framing_growth(mp_obj_t recycle) {
    ogg_sync_state *sync = ogg_sync_create();
    if (sync == NULL) {
        return mp_const_false;
    }
    bool ok = false;
    unsigned char *small = ogg_sync_bufferin(sync, 16);
    if (small != NULL) {
        small[0] = 0x5a;
        if (mp_obj_is_true(recycle)) {
            ogg_sync_reset(sync);
        }
        const bool refused = ogg_sync_bufferin(sync, 32) == NULL;
        unsigned char *retained = ogg_sync_bufferin(sync, 16);
        ok = refused && retained != NULL && retained[0] == 0x5a &&
            ogg_sync_bufferin(sync, 32) != NULL;
    }
    ogg_sync_destroy(sync);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_framing_growth_obj, pumpsink_framing_growth);
#endif

MP_REGISTER_ROOT_POINTER(mp_obj_t pumpsink_buffer);
MP_REGISTER_ROOT_POINTER(mp_obj_t pumpsink_retarget_sample);

static uint8_t *pumpsink_buf;
static size_t pumpsink_cap;
static atomic_size_t pumpsink_len;
static uint32_t pumpsink_step;
static atomic_uint pumpsink_writes;
static bool pumpsink_lie;
static bool pumpsink_open;
static bool pumpsink_threaded;
static atomic_bool pumpsink_woken;
static atomic_bool pumpsink_hold_wait;
static atomic_bool pumpsink_wait_held;
static atomic_bool pumpsink_hold_end;
static atomic_bool pumpsink_end_held;
static unsigned pumpsink_delayed_write;
static uint64_t pumpsink_delay_us;
static atomic_uint pumpsink_delayed_timeout;

static void pumpsink_sleep_us(uint64_t us);
static uint64_t pumpsink_now_us(void);

static void pumpsink_park_spin(uint32_t max_us) {
    // Let the probe leave the pump inside its old park wait across unpark().
    if (atomic_load(&pumpsink_hold_wait)) {
        atomic_store(&pumpsink_wait_held, true);
        while (atomic_load(&pumpsink_hold_wait)) {
            pumpsink_sleep_us(250);
        }
        atomic_store(&pumpsink_wait_held, false);
    }
    const uint64_t deadline = pumpsink_now_us() + max_us;
    while (!atomic_exchange(&pumpsink_woken, false) && pumpsink_now_us() < deadline) {
        pumpsink_sleep_us(250);
    }
}

// The pump calls this once, on its way out, just before it says finished.
static uint32_t pumpsink_stack_free(void) {
    if (atomic_load(&pumpsink_hold_end)) {
        atomic_store(&pumpsink_end_held, true);
        const uint64_t deadline = pumpsink_now_us() + 2000000;
        while (atomic_load(&pumpsink_hold_end) && pumpsink_now_us() < deadline) {
            pumpsink_sleep_us(250);
        }
        atomic_store(&pumpsink_end_held, false);
    }
    return 0;
}

static bool pumpsink_sink_open(const char *path) {
    (void)path;
    if (pumpsink_buf == NULL) {
        return false;
    }
    pumpsink_open = true;
    return true;
}

static void pumpsink_sink_close(void) {
    pumpsink_open = false;
}

static bool pumpsink_sink_ready(void) {
    return pumpsink_open;
}

static uint32_t pumpsink_sink_write(const uint8_t *buffer, uint32_t length,
    uint32_t timeout_ms, bool *timed_out) {
    const unsigned call = ++pumpsink_writes;
    if (call == 1 && pumpsink_threaded) {
        // Let the probe request its park with this write already in flight.
        // The control call's wake releases it, with a bound for cleanup.
        pumpsink_park_spin(1000000);
    }
    const bool delayed = call == pumpsink_delayed_write;
    if (pumpsink_threaded || delayed) {
        uint64_t us = pumpsink_threaded ? (uint64_t)length * 1000000 / 48000 : 0;
        if (delayed) {
            pumpsink_delayed_timeout = timeout_ms;
            us += pumpsink_delay_us;
        }
        if (timeout_ms && us > (uint64_t)timeout_ms * 1000) {
            pumpsink_sleep_us((uint64_t)timeout_ms * 1000);
            *timed_out = true;
            return 0;
        }
        pumpsink_sleep_us(us);
    }
    uint32_t n = length < pumpsink_step ? length : pumpsink_step;
    if (n > pumpsink_cap - pumpsink_len) {
        n = (uint32_t)(pumpsink_cap - pumpsink_len);
    }
    memcpy(pumpsink_buf + pumpsink_len, buffer, n);
    pumpsink_len += n;
    // In service mode the interpreter owns the sink write. Retarget here
    // while the pump still has the old block's result.
    if (!pumpsink_threaded) {
        mp_obj_t sample = MP_STATE_VM(pumpsink_retarget_sample);
        if (sample != MP_OBJ_NULL) {
            audiopump_c_retarget(sample, 0);
            MP_STATE_VM(pumpsink_retarget_sample) = MP_OBJ_NULL;
        }
    }
    return pumpsink_lie ? length : n;
}

static uint32_t pumpsink_hot_allocs;
static uint32_t pumpsink_hot_frees;

static void *pumpsink_mem_alloc_hot(size_t size) {
    void *ptr = calloc(1, size);
    if (ptr != NULL) {
        __atomic_add_fetch(&pumpsink_hot_allocs, 1, __ATOMIC_RELAXED);
    }
    return ptr;
}

static void pumpsink_mem_free_hot(void *ptr) {
    if (ptr != NULL) {
        __atomic_add_fetch(&pumpsink_hot_frees, 1, __ATOMIC_RELAXED);
    }
    free(ptr);
}

// A worker thread, the way a second core would run one: the decode worker
// (audiopump.Decode) starts its loop here, and a probe reads worker() to see
// that it ran and that it was released. The clock and the sleep are what that
// loop waits with.
static pthread_t pumpsink_worker_thread;
static bool pumpsink_worker_up;
static uint32_t pumpsink_worker_starts;
static uint32_t pumpsink_worker_releases;

static uint64_t pumpsink_now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u;
}

static void pumpsink_sleep_us(uint64_t us) {
    struct timespec ts = { (time_t)(us / 1000000u), (long)(us % 1000000u) * 1000L };
    nanosleep(&ts, NULL);
}

typedef struct {
    void (*entry)(void *);
    void *arg;
} pumpsink_worker_boot_t;

static pumpsink_worker_boot_t pumpsink_worker_boot;

static void *pumpsink_worker_main(void *unused) {
    (void)unused;
    #ifdef AUDIODSP_VORBIS_FRAMING_TEST
    on_worker = true;
    #endif
    pumpsink_worker_boot.entry(pumpsink_worker_boot.arg);
    return NULL;
}

static bool pumpsink_worker_start(void (*entry)(void *), void *arg,
    const audiodsp_port_thread_cfg_t *cfg, int *where) {
    (void)cfg;
    if (pumpsink_worker_up) {
        return false;
    }
    pumpsink_worker_boot.entry = entry;
    pumpsink_worker_boot.arg = arg;
    if (pthread_create(&pumpsink_worker_thread, NULL, pumpsink_worker_main, NULL) != 0) {
        return false;
    }
    pumpsink_worker_up = true;
    pumpsink_worker_starts++;
    *where = -1;
    return true;
}

static void pumpsink_worker_wake(void) {
    // The worker's idle wait is a short sleep: nothing to cut short.
}

static void pumpsink_worker_release(void) {
    if (pumpsink_worker_up) {
        pthread_join(pumpsink_worker_thread, NULL);
        pumpsink_worker_up = false;
        pumpsink_worker_releases++;
    }
}

static audiodsp_port_ops_t pumpsink_ops = {
    .name = "sinkstub",
    .sink_open = pumpsink_sink_open,
    .sink_close = pumpsink_sink_close,
    .sink_ready = pumpsink_sink_ready,
    .sink_write = pumpsink_sink_write,
    #ifdef AUDIODSP_VORBIS_FRAMING_TEST
    .mem_alloc = pumpsink_mem_alloc,
    .mem_realloc = pumpsink_mem_realloc,
    .mem_free = pumpsink_mem_free,
    #endif
    .mem_alloc_hot = pumpsink_mem_alloc_hot,
    .mem_free_hot = pumpsink_mem_free_hot,
    // A graph's memory through the same counted pair: hot() counts both.
    .mem_alloc_graph = pumpsink_mem_alloc_hot,
    .mem_free_graph = pumpsink_mem_free_hot,
    .now_us = pumpsink_now_us,
    .sleep_us = pumpsink_sleep_us,
    .worker_start = pumpsink_worker_start,
    .worker_wake = pumpsink_worker_wake,
    .worker_release = pumpsink_worker_release,
};

static pthread_t pumpsink_pump_thread;
static pumpsink_worker_boot_t pumpsink_pump_boot;
static bool pumpsink_pump_up;
static atomic_uint pumpsink_pull_delay_ms;
static pthread_mutex_t pumpsink_lock;
static pthread_once_t pumpsink_lock_init_once = PTHREAD_ONCE_INIT;

static _Thread_local bool pumpsink_on_pump;
static _Thread_local unsigned pumpsink_lock_depth;
static atomic_int pumpsink_pull_count;
static atomic_uint pumpsink_pull_epoch = 1;
static atomic_uint pumpsink_pull_held;
static atomic_int pumpsink_pull_on_wake = -1;
static bool pumpsink_release_on_fade;

// audiopump_held[7] is the pending fade's root.
static mp_obj_t pumpsink_next_root(void) {
    return mp_obj_new_bool(MP_STATE_VM(audiopump_held)[7] != MP_OBJ_NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_next_root_obj, pumpsink_next_root);

// Hold after the numbered unlock, before the first pull (-1), or release (0).
static mp_obj_t pumpsink_hold_pull(size_t n_args, const mp_obj_t *args) {
    atomic_store(&pumpsink_pull_count, mp_obj_get_int(args[0]));
    pumpsink_release_on_fade = n_args == 2 && mp_obj_is_true(args[1]);
    atomic_fetch_add(&pumpsink_pull_epoch, 1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(pumpsink_hold_pull_obj, 1, 2, pumpsink_hold_pull);

static mp_obj_t pumpsink_at_pull(void) {
    return mp_obj_new_bool(atomic_load(&pumpsink_pull_held) == atomic_load(&pumpsink_pull_epoch));
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_at_pull_obj, pumpsink_at_pull);

// Release the entry gate on the next wake, optionally holding after a pull.
static mp_obj_t pumpsink_release_pull_on_wake(mp_obj_t count) {
    atomic_store(&pumpsink_pull_on_wake, mp_obj_get_int(count));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_release_pull_on_wake_obj,
    pumpsink_release_pull_on_wake);

static void pumpsink_lock_init(void) {
    pthread_mutexattr_t attr;
    pthread_mutexattr_init(&attr);
    pthread_mutexattr_settype(&attr, PTHREAD_MUTEX_RECURSIVE);
    pthread_mutex_init(&pumpsink_lock, &attr);
    pthread_mutexattr_destroy(&attr);
}

static void pumpsink_lock_take(void) {
    if (pumpsink_on_pump) {
        const uint32_t delay = atomic_exchange(&pumpsink_pull_delay_ms, 0);
        if (delay) {
            pumpsink_sleep_us((uint64_t)delay * 1000u);
        }
    }
    pthread_mutex_lock(&pumpsink_lock);
    pumpsink_lock_depth++;
}

static void pumpsink_hold_at_pull(unsigned epoch) {
    atomic_store(&pumpsink_pull_held, epoch);
    const uint64_t deadline = pumpsink_now_us() + 2000000;
    while (atomic_load(&pumpsink_pull_epoch) == epoch && pumpsink_now_us() < deadline) {
        pumpsink_sleep_us(250);
    }
    atomic_store(&pumpsink_pull_held, 0);
}

static void pumpsink_lock_give(void) {
    pthread_mutex_unlock(&pumpsink_lock);
    if (--pumpsink_lock_depth != 0) {
        return;
    }
    const unsigned epoch = atomic_load(&pumpsink_pull_epoch);
    if (pumpsink_on_pump) {
        if (atomic_load(&pumpsink_pull_count) > 0
            && atomic_fetch_sub(&pumpsink_pull_count, 1) == 1) {
            pumpsink_hold_at_pull(epoch);
        }
    } else if (pumpsink_release_on_fade && atomic_load(&pumpsink_pull_held) == epoch
               && MP_STATE_VM(audiopump_held)[7] != MP_OBJ_NULL) {
        atomic_fetch_add(&pumpsink_pull_epoch, 1);
    }
}

static uintptr_t pumpsink_self_id(void) {
    static _Thread_local char marker;
    return (uintptr_t)&marker;
}

static void *pumpsink_pump_main(void *unused) {
    (void)unused;
    pumpsink_on_pump = true;
    if (atomic_load(&pumpsink_pull_count) == -1) {
        pumpsink_hold_at_pull(atomic_load(&pumpsink_pull_epoch));
    }
    pumpsink_pump_boot.entry(pumpsink_pump_boot.arg);
    return NULL;
}

static bool pumpsink_pump_start(void (*entry)(void *), void *arg,
    const audiodsp_port_thread_cfg_t *cfg, int *where) {
    (void)cfg;
    atomic_store(&pumpsink_woken, false);
    pumpsink_pump_boot = (pumpsink_worker_boot_t){entry, arg};
    pumpsink_pump_up = pthread_create(&pumpsink_pump_thread, NULL, pumpsink_pump_main, NULL) == 0;
    *where = -1;
    return pumpsink_pump_up;
}

static void pumpsink_pump_wake(void) {
    const int count = atomic_exchange(&pumpsink_pull_on_wake, -1);
    if (count >= 0) {
        atomic_store(&pumpsink_pull_count, count);
        atomic_fetch_add(&pumpsink_pull_epoch, 1);
    }
    atomic_store(&pumpsink_woken, true);
}

static void pumpsink_pump_release(void) {
    if (pumpsink_pump_up) {
        pthread_join(pumpsink_pump_thread, NULL);
        pumpsink_pump_up = false;
    }
}

// Opt in for the threaded probe process. The service-mode gates still see
// a port with no pump thread, even though they can test the decoder worker.
static mp_obj_t pumpsink_enable_thread(void) {
    pthread_once(&pumpsink_lock_init_once, pumpsink_lock_init);
    MP_STATE_VM(pumpsink_retarget_sample) = MP_OBJ_NULL;
    pumpsink_threaded = true;
    pumpsink_ops.lock_take = pumpsink_lock_take;
    pumpsink_ops.lock_give = pumpsink_lock_give;
    pumpsink_ops.self_id = pumpsink_self_id;
    pumpsink_ops.thread_start = pumpsink_pump_start;
    pumpsink_ops.thread_wake = pumpsink_pump_wake;
    pumpsink_ops.thread_release = pumpsink_pump_release;
    pumpsink_ops.park_spin = pumpsink_park_spin;
    pumpsink_ops.stack_free = pumpsink_stack_free;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_enable_thread_obj, pumpsink_enable_thread);

// Arm after a boundary park: delay the pump's next acquisition for a pull.
static mp_obj_t pumpsink_delay_pull(mp_obj_t ms) {
    atomic_store(&pumpsink_pull_delay_ms, mp_obj_get_int(ms));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_delay_pull_obj, pumpsink_delay_pull);

static mp_obj_t pumpsink_park_in_write(mp_obj_t timeout) {
    return mp_obj_new_bool(audiopump_c_park_in_write(mp_obj_get_int(timeout)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_park_in_write_obj, pumpsink_park_in_write);

static mp_obj_t pumpsink_at_boundary(void) {
    return mp_obj_new_bool(audiopump_c_parked());
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_at_boundary_obj, pumpsink_at_boundary);

static mp_obj_t pumpsink_hold_park_wait(mp_obj_t hold) {
    atomic_store(&pumpsink_hold_wait, mp_obj_is_true(hold));
    pumpsink_pump_wake();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_hold_park_wait_obj, pumpsink_hold_park_wait);

static mp_obj_t pumpsink_park_wait_held(void) {
    return mp_obj_new_bool(atomic_load(&pumpsink_wait_held));
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_park_wait_held_obj, pumpsink_park_wait_held);

static mp_obj_t pumpsink_hold_end_fn(mp_obj_t hold) {
    atomic_store(&pumpsink_hold_end, mp_obj_is_true(hold));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_hold_end_obj, pumpsink_hold_end_fn);

static mp_obj_t pumpsink_end_held_fn(void) {
    return mp_obj_new_bool(atomic_load(&pumpsink_end_held));
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_end_held_obj, pumpsink_end_held_fn);

const audiodsp_port_ops_t *audiodsp_port_driver(void) {
    return &pumpsink_ops;
}

// arm(buffer, step, lie=False, preopen=False): capture up to step bytes a write.
static mp_obj_t pumpsink_arm(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t info;
    mp_get_buffer_raise(args[0], &info, MP_BUFFER_WRITE);
    MP_STATE_VM(pumpsink_buffer) = args[0];
    MP_STATE_VM(pumpsink_retarget_sample) = MP_OBJ_NULL;
    pumpsink_buf = info.buf;
    pumpsink_cap = info.len;
    pumpsink_len = 0;
    pumpsink_writes = 0;
    pumpsink_delayed_write = 0;
    pumpsink_delayed_timeout = 0;
    pumpsink_step = (uint32_t)mp_obj_get_int(args[1]);
    pumpsink_lie = n_args > 2 && mp_obj_is_true(args[2]);
    // A pre-opened sink, as when a board has already opened I2S.
    if (n_args > 3 && mp_obj_is_true(args[3])) {
        pumpsink_sink_open(NULL);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(pumpsink_arm_obj, 2, 4, pumpsink_arm);

// delay_write(call, ms): stall one numbered write after arm().
static mp_obj_t pumpsink_delay_write(mp_obj_t call, mp_obj_t ms) {
    pumpsink_delayed_write = mp_obj_get_int(call);
    pumpsink_delay_us = (uint64_t)mp_obj_get_int(ms) * 1000u;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(pumpsink_delay_write_obj, pumpsink_delay_write);

static mp_obj_t pumpsink_delayed_timeout_ms(void) {
    return mp_obj_new_int_from_uint(pumpsink_delayed_timeout);
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_delayed_timeout_obj, pumpsink_delayed_timeout_ms);

static mp_obj_t pumpsink_retarget_on_write(mp_obj_t sample) {
    if (pumpsink_threaded) {
        mp_raise_ValueError(MP_ERROR_TEXT("retarget_on_write requires service mode"));
    }
    MP_STATE_VM(pumpsink_retarget_sample) = sample;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_retarget_on_write_obj, pumpsink_retarget_on_write);

// taken(): (bytes kept, writes made).
static mp_obj_t pumpsink_taken(void) {
    mp_obj_t items[2] = {
        mp_obj_new_int_from_uint(pumpsink_len),
        mp_obj_new_int_from_uint(pumpsink_writes),
    };
    return mp_obj_new_tuple(2, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_taken_obj, pumpsink_taken);

// hot(): (hot blocks handed out, hot blocks given back).
static mp_obj_t pumpsink_hot(void) {
    mp_obj_t items[2] = {
        mp_obj_new_int_from_uint(__atomic_load_n(&pumpsink_hot_allocs, __ATOMIC_RELAXED)),
        mp_obj_new_int_from_uint(__atomic_load_n(&pumpsink_hot_frees, __ATOMIC_RELAXED)),
    };
    return mp_obj_new_tuple(2, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_hot_obj, pumpsink_hot);

static uint32_t pumpsink_c_refuse;
static bool pumpsink_c_never;
static bool pumpsink_c_closed;
static size_t pumpsink_c_close_at;

static mp_obj_t pumpsink_close_c_sink(void) {
    pumpsink_c_closed = true;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_close_c_sink_obj, pumpsink_close_c_sink);

static int pumpsink_c_write(void *ctx, const uint8_t *data, size_t len) {
    (void)ctx;
    pumpsink_writes++;
    if (pumpsink_c_closed) {
        return -1;
    }
    if (pumpsink_len >= pumpsink_c_close_at) {
        pumpsink_c_closed = true;
        return -1;
    }
    if (pumpsink_c_never) {
        return 0;
    }
    if (pumpsink_c_refuse) {
        pumpsink_c_refuse--;
        return 0;
    }
    size_t n = len < pumpsink_step ? len : pumpsink_step;
    if (n > pumpsink_cap - pumpsink_len) {
        n = pumpsink_cap - pumpsink_len;
    }
    memcpy(pumpsink_buf + pumpsink_len, data, n);
    pumpsink_len += n;
    return pumpsink_lie ? (int)len : (int)n;
}

static size_t pumpsink_c_space_cut;

// space_cut(n): report n bytes less room than there is.
static mp_obj_t pumpsink_space_cut(mp_obj_t n) {
    pumpsink_c_space_cut = (size_t)mp_obj_get_int(n);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_space_cut_obj, pumpsink_space_cut);

static int pumpsink_c_space(void *ctx) {
    (void)ctx;
    if (pumpsink_c_closed) {
        return -1;
    }
    // A probe may shrink what it reports, to stand for a ring partly full.
    const size_t left = pumpsink_cap - pumpsink_len;
    return pumpsink_c_never ? 0 : (int)(left > pumpsink_c_space_cut
        ? left - pumpsink_c_space_cut : 0);
}

// c_sink(rate, channels, refuse=0, close_at=-1, never=False): the armed
// capture as a pcm_c_sink_t, in bytes.
static mp_obj_t pumpsink_c_sink(size_t n_args, const mp_obj_t *args) {
    if (pumpsink_buf == NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("arm() first"));
    }
    const uint32_t channels = (uint32_t)mp_obj_get_int(args[1]);
    pumpsink_c_refuse = n_args > 2 ? (uint32_t)mp_obj_get_int(args[2]) : 0;
    const mp_int_t close_at = n_args > 3 ? mp_obj_get_int(args[3]) : -1;
    pumpsink_c_close_at = close_at < 0 ? (size_t)-1 : (size_t)close_at;
    pumpsink_c_never = n_args > 4 && mp_obj_is_true(args[4]);
    pumpsink_c_closed = false;
    pumpsink_c_space_cut = 0;
    const pcm_c_sink_t sink = {
        .magic = PCM_C_SINK_MAGIC,
        .version = PCM_C_SINK_VERSION,
        .ctx = NULL,
        .write = pumpsink_c_write,
        .space = pumpsink_c_space,
        .rate = (uint32_t)mp_obj_get_int(args[0]),
        .channels = channels,
        .bits = 16,
        .frame_bytes = channels * 2u,
    };
    return mp_obj_new_bytes((const byte *)&sink, sizeof(sink));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(pumpsink_c_sink_obj, 2, 5, pumpsink_c_sink);

// worker(): (times the worker was started, times it was released, running).
static mp_obj_t pumpsink_worker(void) {
    mp_obj_t t[3] = {
        mp_obj_new_int_from_uint(pumpsink_worker_starts),
        mp_obj_new_int_from_uint(pumpsink_worker_releases),
        mp_obj_new_bool(pumpsink_worker_up),
    };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_worker_obj, pumpsink_worker);

// hooks(on): fill in the worker hooks, or empty them, to show what a driver
// that defines AUDIOPUMP_DECODE_WORKER with a hook missing gets.
static mp_obj_t pumpsink_hooks(mp_obj_t on_in) {
    const bool on = mp_obj_is_true(on_in);
    pumpsink_ops.worker_start = on ? pumpsink_worker_start : NULL;
    pumpsink_ops.worker_wake = on ? pumpsink_worker_wake : NULL;
    pumpsink_ops.worker_release = on ? pumpsink_worker_release : NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(pumpsink_hooks_obj, pumpsink_hooks);

// Ending(sample): plays `sample` once, then says DONE with no block, the way
// audiopump.Decode reports the end of a file. The block `sample` comes back
// DONE with goes out as MORE_DATA, so the end arrives on the pull after it.
typedef struct {
    audiosample_base_t base;
    mp_obj_t source;
    bool ended;
    unsigned error;
} pumpsink_ending_obj_t;

static mp_obj_t pumpsink_ending_make_new(const mp_obj_type_t *type,
    size_t n_args, size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 1, 2, false);
    (void)mp_proto_get_or_throw(MP_QSTR_protocol_audiosample, args[0]);
    const audiosample_base_t *source = MP_OBJ_TO_PTR(args[0]);
    pumpsink_ending_obj_t *self = mp_obj_malloc(pumpsink_ending_obj_t, type);
    self->base.sample_rate = source->sample_rate;
    self->base.max_buffer_length = source->max_buffer_length;
    self->base.bits_per_sample = source->bits_per_sample;
    self->base.channel_count = source->channel_count;
    self->base.samples_signed = source->samples_signed;
    self->base.single_buffer = source->single_buffer;
    self->source = args[0];
    self->ended = false;
    self->error = n_args == 2 ? mp_obj_get_int(args[1]) : 0;
    return MP_OBJ_FROM_PTR(self);
}

static void pumpsink_ending_reset(mp_obj_t self_in, bool single_channel_output,
    uint8_t channel) {
    pumpsink_ending_obj_t *self = MP_OBJ_TO_PTR(self_in);
    self->ended = false;
    audiosample_reset_buffer(self->source, single_channel_output, channel);
}

static audioio_get_buffer_result_t pumpsink_ending_get(mp_obj_t self_in,
    bool single_channel_output, uint8_t channel, uint8_t **buffer,
    uint32_t *buffer_length) {
    pumpsink_ending_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->ended) {
        *buffer = NULL;
        *buffer_length = 0;
        if (self->error == 5) {
            audiodsp_pump_fault_set(AUDIODSP_PUMP_FAULT_IO);
        }
        return self->error == 1 ? GET_BUFFER_ERROR : GET_BUFFER_DONE;
    }
    audioio_get_buffer_result_t result = audiosample_get_buffer(self->source,
        single_channel_output, channel, buffer, buffer_length);
    if (result == GET_BUFFER_DONE) {
        self->ended = true;
        result = GET_BUFFER_MORE_DATA;
    }
    return result;
}

static mp_obj_t pumpsink_ending_sources(mp_obj_t self_in, uint8_t index) {
    pumpsink_ending_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return index == 0 ? self->source : MP_OBJ_NULL;
}

static const audiosample_p_t pumpsink_ending_proto = {
    MP_PROTO_IMPLEMENT(MP_QSTR_protocol_audiosample)
    .reset_buffer = pumpsink_ending_reset,
    .get_buffer = pumpsink_ending_get,
    .sources = pumpsink_ending_sources,
};

static MP_DEFINE_CONST_OBJ_TYPE(
    pumpsink_ending_type,
    MP_QSTR_Ending,
    MP_TYPE_FLAG_NONE,
    make_new, pumpsink_ending_make_new,
    protocol, &pumpsink_ending_proto
    );

uint32_t audiopump_test_max_block(void);

static mp_obj_t pumpsink_max_block(void) {
    return mp_obj_new_int_from_uint(audiopump_test_max_block());
}
static MP_DEFINE_CONST_FUN_OBJ_0(pumpsink_max_block_obj, pumpsink_max_block);

static mp_obj_t pumpsink_spawn_u8_mono(size_t n_args, const mp_obj_t *args) {
    const audiopump_convert_t conv = {
        .scratch = args[2], .bits = 8, .channels = 1, .is_signed = false,
    };
    const bool pace = n_args > 3 && mp_obj_is_true(args[3]);
    return mp_obj_new_int(audiopump_c_spawn(args[0], args[1], 8,
        mp_const_none, true, pace, -1, 200, &conv));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(pumpsink_spawn_u8_mono_obj, 3, 4, pumpsink_spawn_u8_mono);

static const mp_rom_map_elem_t pumpsink_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_max_block), MP_ROM_PTR(&pumpsink_max_block_obj) },
    { MP_ROM_QSTR(MP_QSTR_spawn_u8_mono), MP_ROM_PTR(&pumpsink_spawn_u8_mono_obj) },
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__pumpsink) },
    { MP_ROM_QSTR(MP_QSTR_arm), MP_ROM_PTR(&pumpsink_arm_obj) },
    { MP_ROM_QSTR(MP_QSTR_Ending), MP_ROM_PTR(&pumpsink_ending_type) },
    { MP_ROM_QSTR(MP_QSTR_delayed_timeout_ms), MP_ROM_PTR(&pumpsink_delayed_timeout_obj) },
    { MP_ROM_QSTR(MP_QSTR_delay_pull), MP_ROM_PTR(&pumpsink_delay_pull_obj) },
    { MP_ROM_QSTR(MP_QSTR_delay_write), MP_ROM_PTR(&pumpsink_delay_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_retarget_on_write), MP_ROM_PTR(&pumpsink_retarget_on_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_taken), MP_ROM_PTR(&pumpsink_taken_obj) },
    { MP_ROM_QSTR(MP_QSTR_enable_thread), MP_ROM_PTR(&pumpsink_enable_thread_obj) },
    { MP_ROM_QSTR(MP_QSTR_park_in_write), MP_ROM_PTR(&pumpsink_park_in_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_at_boundary), MP_ROM_PTR(&pumpsink_at_boundary_obj) },
    { MP_ROM_QSTR(MP_QSTR_hold_park_wait), MP_ROM_PTR(&pumpsink_hold_park_wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_park_wait_held), MP_ROM_PTR(&pumpsink_park_wait_held_obj) },
    { MP_ROM_QSTR(MP_QSTR_release_pull_on_wake), MP_ROM_PTR(&pumpsink_release_pull_on_wake_obj) },
    { MP_ROM_QSTR(MP_QSTR_hold_pull), MP_ROM_PTR(&pumpsink_hold_pull_obj) },
    { MP_ROM_QSTR(MP_QSTR_at_pull), MP_ROM_PTR(&pumpsink_at_pull_obj) },
    { MP_ROM_QSTR(MP_QSTR_next_root), MP_ROM_PTR(&pumpsink_next_root_obj) },
    { MP_ROM_QSTR(MP_QSTR_hold_end), MP_ROM_PTR(&pumpsink_hold_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_end_held), MP_ROM_PTR(&pumpsink_end_held_obj) },
    { MP_ROM_QSTR(MP_QSTR_hot), MP_ROM_PTR(&pumpsink_hot_obj) },
    #ifdef AUDIODSP_VORBIS_FRAMING_TEST
    { MP_ROM_QSTR(MP_QSTR_framing_fail), MP_ROM_PTR(&pumpsink_framing_fail_obj) },
    { MP_ROM_QSTR(MP_QSTR_framing_stats), MP_ROM_PTR(&pumpsink_framing_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_framing_growth), MP_ROM_PTR(&pumpsink_framing_growth_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_worker), MP_ROM_PTR(&pumpsink_worker_obj) },
    { MP_ROM_QSTR(MP_QSTR_hooks), MP_ROM_PTR(&pumpsink_hooks_obj) },
    { MP_ROM_QSTR(MP_QSTR_c_sink), MP_ROM_PTR(&pumpsink_c_sink_obj) },
    { MP_ROM_QSTR(MP_QSTR_close_c_sink), MP_ROM_PTR(&pumpsink_close_c_sink_obj) },
    { MP_ROM_QSTR(MP_QSTR_space_cut), MP_ROM_PTR(&pumpsink_space_cut_obj) },
};
static MP_DEFINE_CONST_DICT(pumpsink_globals, pumpsink_globals_table);

const mp_obj_module_t pumpsink_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&pumpsink_globals,
};

MP_REGISTER_MODULE(MP_QSTR__pumpsink, pumpsink_module);
