// The pull funnel: the two functions every node in the palette fetches its
// source through, with the deinit guard, the loop guard and the pump lock.
// Ported from CircuitPython's shared-module/audiocore/__init__.c (upstream
// repo: https://github.com/adafruit/circuitpython, MIT), with the guards
// added here.
//
// It is apart from __init__.c because it keeps state. The depth counter has to
// be the only one in a program, so a native module that renders audio calls
// these through the table in audiodsp_core_api.h and compiles __init__.c,
// which keeps none, for itself.
//
// SPDX-FileCopyrightText: Copyright (c) 2018 Scott Shawcroft for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#include "audiocore/__init__.h"
#include "shared/audiodsp_pump_lock.h"
#include "shared/audiodsp_sample.h"

#include "py/obj.h"
#include "py/runtime.h"

typedef struct {
    mp_obj_t object;
    const audiosample_p_t *protocol;
} micropython_sample_adapter_t;

static audiodsp_status_t micropython_sample_reset(void *context,
    bool single_channel_output, uint8_t audio_channel) {
    micropython_sample_adapter_t *adapter = context;
    adapter->protocol->reset_buffer(MP_OBJ_TO_PTR(adapter->object),
        single_channel_output, audio_channel);
    return AUDIODSP_STATUS_OK;
}

static audiodsp_status_t micropython_sample_get(void *context,
    bool single_channel_output, uint8_t audio_channel,
    const uint8_t **buffer, uint32_t *buffer_length,
    audiodsp_buffer_result_t *result) {
    micropython_sample_adapter_t *adapter = context;
    uint8_t *runtime_buffer = NULL;
    audioio_get_buffer_result_t runtime_result = adapter->protocol->get_buffer(
        MP_OBJ_TO_PTR(adapter->object), single_channel_output, audio_channel,
        &runtime_buffer, buffer_length);
    *buffer = runtime_buffer;
    *result = (audiodsp_buffer_result_t)runtime_result;
    return AUDIODSP_STATUS_OK;
}

static const audiodsp_sample_ops_t micropython_sample_ops = {
    .reset_buffer = micropython_sample_reset,
    .get_buffer = micropython_sample_get,
};

// Non-raising. This is the half of the funnel that used to call
// mp_proto_get_or_throw, and the reason it may not is that the raise dies one
// frame EARLIER than the longjmp -- inside gc_alloc, building the exception
// object, on a thread with no interpreter state to allocate from. A stack
// from the pump thread shows exactly that: the raise dies allocating the
// exception. So it returns false and leaves a
// code in the fault register; the pull stops and the next control call
// reports it, and the Python-facing entry points below raise from the fault
// exactly as they always did.
static bool micropython_sample_source(mp_obj_t sample_obj,
    micropython_sample_adapter_t *adapter, audiodsp_sample_source_t *source) {
    const audiosample_p_t *protocol = mp_proto_get(
        MP_QSTR_protocol_audiosample, sample_obj);
    if (protocol == NULL) {
        // Pump thread only: the fault register is what the pump stops on, and
        // a control-path pull must not stop the audio. See the deinit guards
        // below.
        if (audiodsp_pump_on_pump_thread()) {
            audiodsp_pump_fault_set(AUDIODSP_PUMP_FAULT_NO_PROTOCOL);
        }
        return false;
    }
    adapter->object = sample_obj;
    adapter->protocol = protocol;
    source->ops = &micropython_sample_ops;
    source->context = adapter;
    source->info = NULL;
    return true;
}

// The deinitialised guard sits on these two functions and not only on each
// node's Python methods, because these two are the funnel: every pull and
// every rewind in the whole palette arrives here, whether it came from
// `audiocore.get_buffer()`, from an audio output's pump, or from one node
// fetching from the node behind it. Guarding the Python methods alone left
// the C protocol entry point open, which is why a released `audiomixer.Mixer`
// segfaulted on a board while raising cleanly on the CPython shim
// (audiodsp#59): `Mixer.deinit()` frees its voice buffers and
// `audiomixer_mixer_get_buffer` read them.
//
// `micropython_sample_source` has already thrown unless the object
// implements the audiosample protocol, and every type that does begins with
// an `audiosample_base_t` -- synthio's two through `synthio_synth_t` -- so
// the cast below is sound and needs no second protocol lookup.
//
// Neither of these raises any more. Both used to, on every pull of every node
// in the palette -- the protocol lookup and the deinit check were the two
// funnel sites the exception audit found, and "cannot fire on a stable graph"
// is a property, not a guarantee. A torn graph fired both. Now a failure here
// is a fault code and a GET_BUFFER_ERROR, which every node in the palette
// already handles by producing silence, so a bug in the handoff is a quiet
// block instead of a core dump.
//
// The promise to Python is kept where it was made: `audiocore.get_buffer()`
// and `audiocore.reset_buffer()` in module.c raise from the fault register.
// --- the loop guard -------------------------------------------------------
//
// `audioutility.Port` has carried a re-entrancy flag since it was written, and
// a ring entered AT the Port faults in 17 us. A ring entered anywhere else
// did not: pulling the Mixer of a Mixer -> Port -> Mixer ring recursed until
// the C stack ran out -- a core dump on a desktop, a board that never came
// back. A Component that wraps its own output builds exactly that ring, and
// the Python-side guard in audiocomponents cannot see native nodes.
// audiodsp#110.
//
// One counter here rather than a flag in each of thirty node types, because
// this is the funnel: every node in the palette pulls its own source through
// these two functions, which is what makes them the place the deinit guard
// and the fault register already live. A node that reaches its source some
// other way is outside this guard, and outside the other two as well.
//
// It is touched only while the pump lock is held, and the lock is recursive,
// so the whole nest -- however deep -- belongs to one thread. That is why a
// plain int is enough and no atomic is needed.
//
// The cap is a DEPTH, not a node count: a Mixer with sixteen voices five
// nodes deep is a depth of six. It has to sit above any graph anyone builds
// and BELOW the depth at which the C stack runs out, and the second half is
// the one that was measured rather than assumed: a chain of 80 Ports pulled
// on the unix build segfaulted with the cap at 64, because each nest costs a
// funnel frame (an adapter and a source struct) plus the node's own. So the
// cap is 32, which is deeper than anything in the palette or in
// audiocomponents' racks and shallow enough that the guard fires with stack
// to spare.
//
// A graph legitimately deeper than this is a real thing to want and not one
// anyone has wanted yet; raising the number means measuring the stack again
// on the smallest port, not editing this line.
#define AUDIOSAMPLE_MAX_PULL_DEPTH (32)

static int audiosample_pull_depth;

// True when the caller may proceed. False means the nest is too deep to be
// anything but a ring, and the fault is already published.
static bool audiosample_enter_pull(void) {
    if (audiosample_pull_depth >= AUDIOSAMPLE_MAX_PULL_DEPTH) {
        // Unconditionally, unlike the deinit fault below, and for the reason
        // Port gives: the control path legitimately pulls a released node,
        // and it never legitimately closes a loop.
        audiodsp_pump_fault_set(AUDIODSP_PUMP_FAULT_LOOP);
        return false;
    }
    audiosample_pull_depth++;
    return true;
}

static void audiosample_exit_pull(void) {
    audiosample_pull_depth--;
}

// --- file sources pull without the lock ------------------------------------
//
// WaveFile, MP3Decoder and VorbisDecoder read through the VFS inside their
// pull. The pump refuses them (audiopump_refuse_unpumpable) and they fault
// UNPUMPABLE on the pump's thread, so only the interpreter ever pulls one,
// and nothing sits upstream of one to close a loop. Taking the pump lock for
// that pull held it through a whole MP3 frame's decode and its file read,
// and the pump waited behind it: on a classic ESP32 playing an MP3 into a
// ring, a quarter of the pump's busy time was that wait, and the ring ran
// dry (audiodsp#491). So their pulls skip the lock and the loop guard.
//
// The pump's own pull of one (a file behind a node that hides its sources)
// still holds the lock, because the pump takes it before it pulls the graph,
// and the source's deinit still takes it, so the pump never finds one half
// torn down. What the lock no longer orders is the interpreter's pull of a
// file source against a deinit of the same source from another Python
// thread; like closing a file another thread is reading, that is the
// caller's to avoid.
static bool audiosample_is_file_source(mp_obj_t sample_obj) {
    qstr name = mp_obj_get_type(sample_obj)->name;
    return name == MP_QSTR_WaveFile || name == MP_QSTR_MP3Decoder
           || name == MP_QSTR_VorbisDecoder;
}

void audiosample_reset_buffer(mp_obj_t sample_obj, bool single_channel_output, uint8_t audio_channel) {
    micropython_sample_adapter_t adapter;
    audiodsp_sample_source_t source;
    if (!micropython_sample_source(sample_obj, &adapter, &source)) {
        return;
    }
    if (audiosample_deinited(MP_OBJ_TO_PTR(sample_obj))) {
        // ONLY from the pump's own thread. The fault register is the pump's
        // "why did I stop", and the pump stops on it -- so a control-thread
        // pull of a released node would take the audio down with it, and the
        // control path does pull released nodes legitimately: a Rack's
        // deinit() stops each child in turn, and a stop() resets its source's
        // buffer. On the board that killed the audio on the first patch
        // change in rack_gui, err=5 fault=deinited, with nothing at all wrong
        // with the graph the pump was playing. The caller still gets its
        // GET_BUFFER_ERROR here, and audiocore.get_buffer() still raises,
        // because module.c does its own check.
        if (audiodsp_pump_on_pump_thread()) {
            audiodsp_pump_fault_set(AUDIODSP_PUMP_FAULT_DEINITED);
        }
        return;
    }
    if (audiosample_is_file_source(sample_obj)) {
        (void)audiodsp_sample_reset(&source, single_channel_output,
            audio_channel);
        return;
    }
    audiodsp_pump_lock_acquire_nested();
    if (audiosample_enter_pull()) {
        (void)audiodsp_sample_reset(&source, single_channel_output,
            audio_channel);
        audiosample_exit_pull();
    }
    audiodsp_pump_lock_release_nested();
}

audioio_get_buffer_result_t audiosample_get_buffer(mp_obj_t sample_obj,
    bool single_channel_output,
    uint8_t channel,
    uint8_t **buffer, uint32_t *buffer_length) {
    micropython_sample_adapter_t adapter;
    audiodsp_sample_source_t source;
    *buffer = NULL;
    *buffer_length = 0;
    if (!micropython_sample_source(sample_obj, &adapter, &source)) {
        return GET_BUFFER_ERROR;
    }
    if (audiosample_deinited(MP_OBJ_TO_PTR(sample_obj))) {
        // This is audiodsp#59's case: a released Mixer whose voice buffers are
        // freed, read by audiomixer_mixer_get_buffer. The guard still stops
        // the read; what changes is that it now stops it without allocating.
        // Published to the pump's fault register only from the pump's own
        // thread -- see reset_buffer above for what a control-thread deinit
        // did to the audio before that distinction existed.
        if (audiodsp_pump_on_pump_thread()) {
            audiodsp_pump_fault_set(AUDIODSP_PUMP_FAULT_DEINITED);
        }
        return GET_BUFFER_ERROR;
    }
    const uint8_t *shared_buffer = NULL;
    audiodsp_buffer_result_t result = AUDIODSP_BUFFER_ERROR;
    audiodsp_status_t status;
    if (audiosample_is_file_source(sample_obj)) {
        status = audiodsp_sample_get(&source, single_channel_output,
            channel, &shared_buffer, buffer_length, &result);
    } else {
        audiodsp_pump_lock_acquire_nested();
        if (!audiosample_enter_pull()) {
            audiodsp_pump_lock_release_nested();
            return GET_BUFFER_ERROR;
        }
        status = audiodsp_sample_get(&source, single_channel_output,
            channel, &shared_buffer, buffer_length, &result);
        audiosample_exit_pull();
        audiodsp_pump_lock_release_nested();
    }
    if (status != AUDIODSP_STATUS_OK) {
        *buffer = NULL;
        *buffer_length = 0;
        return GET_BUFFER_ERROR;
    }
    *buffer = (uint8_t *)shared_buffer;
    return (audioio_get_buffer_result_t)result;
}
