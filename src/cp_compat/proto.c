// Compat shim for audiodsp. See proto.h.
//
// Ported from CircuitPython's py/proto.c (upstream repo:
// https://github.com/adafruit/circuitpython, MIT), with the error path
// using `mp_obj_get_type(obj)->name` in place of CP's mp_obj_get_type_qstr
// (mainline doesn't have that helper; it's a one-line inline).
//
// SPDX-FileCopyrightText: Copyright (c) 2019 Jeff Epler for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#include "cp_compat/argcheck.h"
#include "cp_compat/proto.h"
#include "py/runtime.h"

const void *mp_proto_get(uint16_t name, mp_const_obj_t obj) {
    const mp_obj_type_t *type = mp_obj_get_type(obj);
    const void *protocol = MP_OBJ_TYPE_GET_SLOT_OR_NULL(type, protocol);
    if (!protocol) {
        return NULL;
    }
    uint16_t proto_name = *(const uint16_t *)protocol;
    if (proto_name == name) {
        return protocol;
    }
    return NULL;
}

const void *mp_proto_get_exact(uint16_t name, mp_const_obj_t obj) {
    // A class made in Python inherits its base's protocol and always names a
    // parent. No type here that carries a protocol has one.
    if (MP_OBJ_TYPE_HAS_SLOT(mp_obj_get_type(obj), parent)) {
        return NULL;
    }
    return mp_proto_get(name, obj);
}

const void *mp_proto_get_or_throw(uint16_t name, mp_const_obj_t obj) {
    const void *proto = mp_proto_get(name, obj);
    if (proto) {
        return proto;
    }
    mp_raise_TypeError_varg(MP_ERROR_TEXT("'%q' object does not support '%q'"),
        mp_obj_get_type(obj)->name, name);
}

const mp_stream_p_t *audiodsp_get_stream_raise(mp_obj_t obj, int flags) {
    if (mp_proto_get(MP_QSTR_protocol_audiosample, obj) != NULL
        || mp_proto_get(MP_QSTR_synthio_block, obj) != NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("stream operation not supported"));
    }
    return mp_get_stream_raise(obj, flags);
}
