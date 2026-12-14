// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// The port configuration of a native build: py/mpconfig.h reads it first.
#include <stdint.h>

typedef intptr_t mp_off_t;

#ifdef __XTENSA_WINDOWED_ABI__
#define MICROPY_NLR_SETJMP (1)
#endif
#define MICROPY_STREAMS_NON_BLOCK (1)

extern const uint16_t mp_native_qstr_table[];
extern const uintptr_t mp_native_obj_table[];
