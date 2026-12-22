// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT

#include <string.h>

#include "py/runtime.h"
#include "shared-bindings/audiocore/__init__.h"
#include "shared-bindings/audiopump/__init__.h"
#include "shared-module/audiocore/__init__.h"

//| class _OfflineRenderer:
//|     """Pull one block at a time into a writable buffer."""
//|
//|     def __init__(self, ring_bytes: int) -> None:
//|         """Allow up to ring_bytes per block, with a minimum of 64 bytes."""
//|         ...
typedef struct {
    mp_obj_base_t base;
    size_t ring_bytes;
} audiopump_offlinerenderer_obj_t;

static mp_obj_t audiopump_offlinerenderer_make_new(const mp_obj_type_t *type,
    size_t n_args, size_t n_kw, const mp_obj_t *all_args) {
    static const mp_arg_t allowed[] = {
        { MP_QSTR_ring_bytes, MP_ARG_REQUIRED | MP_ARG_INT, { .u_int = 0 } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed),
        allowed, args);

    // The sample's block is valid until the next pull. Copy directly from
    // it and keep only the size limit of the MicroPython pump's scratch ring.
    audiopump_offlinerenderer_obj_t *self = mp_obj_malloc(audiopump_offlinerenderer_obj_t, type);
    self->ring_bytes = MAX(64, args[0].u_int);
    return MP_OBJ_FROM_PTR(self);
}

//|     def pull_into(self, sample: circuitpython_typing.AudioSample, into: circuitpython_typing.WriteableBuffer, /) -> int:
//|         """Return the bytes copied. A short destination discards the rest of the block."""
//|         ...
static mp_obj_t audiopump_offlinerenderer_pull_into(mp_obj_t self_in,
    mp_obj_t sample, mp_obj_t into) {
    audiopump_offlinerenderer_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_buffer_info_t out;
    mp_get_buffer_raise(into, &out, MP_BUFFER_WRITE);
    uint8_t *buffer = NULL;
    uint32_t length = 0;
    audioio_get_buffer_result_t result = audiosample_get_buffer(sample, false, 0, &buffer, &length);
    if (result == GET_BUFFER_ERROR) {
        audiosample_check_for_deinit(audiosample_cast_obj(sample));
        mp_raise_RuntimeError(MP_ERROR_TEXT("a node in the graph returned no buffer"));
    }
    if (buffer == NULL) {
        if (result == GET_BUFFER_DONE && length == 0) {
            return MP_OBJ_NEW_SMALL_INT(0);
        }
        mp_raise_RuntimeError(MP_ERROR_TEXT("a node in the graph returned a null buffer"));
    }
    if (length > self->ring_bytes) {
        mp_raise_ValueError(MP_ERROR_TEXT("the offline ring is smaller than one block"));
    }
    size_t count = MIN(length, out.len);
    if (count) {
        memmove(out.buf, buffer, count);
    }
    return mp_obj_new_int_from_uint(count);
}
static MP_DEFINE_CONST_FUN_OBJ_3(audiopump_offlinerenderer_pull_into_obj,
    audiopump_offlinerenderer_pull_into);

static const mp_rom_map_elem_t audiopump_offlinerenderer_locals_dict_table[] = {
    { MP_ROM_QSTR(MP_QSTR_pull_into), MP_ROM_PTR(&audiopump_offlinerenderer_pull_into_obj) },
};
static MP_DEFINE_CONST_DICT(audiopump_offlinerenderer_locals_dict,
    audiopump_offlinerenderer_locals_dict_table);

MP_DEFINE_CONST_OBJ_TYPE(
    audiopump_offlinerenderer_type,
    MP_QSTR__OfflineRenderer,
    MP_TYPE_FLAG_NONE,
    make_new, audiopump_offlinerenderer_make_new,
    locals_dict, &audiopump_offlinerenderer_locals_dict
    );
