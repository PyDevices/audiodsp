// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// The port configuration of a native build: py/mpconfig.h reads it first.
#include <stdint.h>

typedef uintptr_t mp_off_t;

extern const uint16_t mp_native_qstr_table[];
extern const uintptr_t mp_native_obj_table[];
